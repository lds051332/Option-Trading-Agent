from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from functools import partial
from time import monotonic
from urllib.parse import urlsplit

from option_desk.events import cache
from option_desk.events.general_topics import general_topic


@dataclass
class SearchHit:
    title: str
    url: str
    snippet: str
    query: str

    def as_dict(self) -> dict[str, str]:
        return {
            "title": self.title,
            "url": self.url,
            "snippet": self.snippet,
            "query": self.query,
        }


def _tavily_search(query: str, api_key: str, limit: int) -> list[SearchHit]:
    from tavily import TavilyClient

    client = TavilyClient(api_key=api_key)
    payload = client.search(query, max_results=limit)
    hits: list[SearchHit] = []
    for item in payload.get("results", []):
        hits.append(
            SearchHit(
                title=item.get("title") or "",
                url=item.get("url") or "",
                snippet=(item.get("content") or "")[:500],
                query=query,
            )
        )
    return hits


def _valid_source(title, url) -> bool:
    if not isinstance(title, str) or not title.strip() or not isinstance(url, str):
        return False
    try:
        link = urlsplit(url)
        host = (link.hostname or "").rstrip(".")
        if (link.scheme not in ("http", "https") or not host or ".." in host or host.startswith(".")
                or link.username is not None or link.port == 0 or "\\" in url
                or any(c.isspace() or not c.isprintable() for c in url)):
            return False
        # Yahoo sometimes wraps paid Bing clicks inside a second redirect.
        # Validate the resolved destination, not just the outer result card.
        if (host == "bing.com" or host.endswith(".bing.com")) and link.path.lower() == "/aclick":
            return False
        return host not in {"r.search.yahoo.com", "rd.search.yahoo.com", "www.googleadservices.com"}
    except ValueError:
        return False


def _cached_hits(key: str, query: str, limit: int) -> list[SearchHit] | None:
    """A damaged or misrouted entry must never qualify a news topic."""
    try:
        rows = cache.get(key)
        if not isinstance(rows, list) or not 0 < len(rows) <= limit:
            return None
        hits = [SearchHit(**row) for row in rows]
        topic = general_topic(query)
        if all(hit.query == query and isinstance(hit.snippet, str)
               and _valid_source(hit.title, hit.url)
               and (not topic or topic.matches(hit.title, hit.snippet)) for hit in hits):
            return hits
    except (ValueError, TypeError):
        pass
    return None


def _alternate_dates(query: str) -> str:
    # Preserve the whole topic and both endpoints, including the macro query's as-of date.
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()

    def expand(match):
        try:
            day = date.fromisoformat(match[0])
        except ValueError:
            return match[0]
        return f"{months[day.month - 1]} {day.day} {day.year}"

    return re.sub(r"\b[0-9]{4}-[0-9]{2}-[0-9]{2}\b", expand, query)


@dataclass
class _YahooNotice:
    empty: bool = False
    temporary: bool = False
    unavailable: bool = False


def _enable_yahoo_mobile_results(client, notice: _YahooNotice | None = None) -> None:
    """DDGS 9.x only matches desktop results. Extend this client's Yahoo parser."""
    # DDGS caches its engines per client. Do not patch classes shared with
    # Wheel or other workers. On a different DDGS API retain normal routing.
    try:
        engines = client._get_engines("text", "yahoo")
        if len(engines) != 1 or engines[0].name != "yahoo":
            return
        engine = engines[0]
        if "relsrch" not in engine.items_xpath or "s-algo" in engine.items_xpath:
            return
        fields = engine.elements_xpath
        # Some mobile responses nest the next cards inside the first one.
        # Only the direct groups belong to this result. Include the title
        # anchor alone, excluding publisher links and the breadcrumb span.
        link = "./div/div[contains(@class,'compTitle')]/h3/a[@href][1]"
        mobile = ("//section[@id='algo-bd']//section[contains(concat(' ',normalize-space(@class),' '),"
                  "' s-algo ')][" + link + "]")
        paths = {
            "title": link + "//text()[not(ancestor::span[contains(@class,'p-abs')])]",
            "href": link + "/@href",
            "body": "./div/div[contains(@class,'compText')]//text()",
        }
        updated = {
            **fields,
            **{key: f"self::div/{fields[key]} | self::section/{path}" for key, path in paths.items()},
        }
        engine.items_xpath = engine.items_xpath + " | " + mobile
        engine.elements_xpath = updated
        if notice is not None:
            # DDGS discards HTTP status on its way to "no results". Record
            # transient server errors on this client only. Never retry a
            # challenge, denial or throttle, or enable the later exact retry.
            request = engine.http_client.request

            def observe(*args, **kwargs):
                response = request(*args, **kwargs)
                notice.unavailable = response.status_code in {500, 502, 503, 504}
                return response

            engine.http_client.request = observe
            # Require visible provider text on a parsed page. Ignore scripts and
            # challenge pages, and never count a notice as a source.
            extract = engine.extract_results

            def capture(page):
                results = extract(page)
                if not results or not any(_valid_source(r.title, r.href) for r in results):
                    root = engine.extract_tree(page)
                    text = root.xpath("//body//text()[not(ancestor::script or ancestor::style or ancestor::template)]")
                    body = " ".join(" ".join(text).lower().split())
                    if not any(phrase in body for phrase in (
                        "verify you are human", "captcha", "too many requests", "unusual traffic",
                    )):
                        # The normal results column may contain only video
                        # widgets or ads. Neither qualifies as news coverage.
                        column = root.xpath(
                            "//div[@id='web']/ol[contains(concat(' ',normalize-space(@class),' '),"
                            "' searchCenterMiddle ')]/li"
                        )
                        notice.empty = bool(column or results) or "we did not find results for" in body
                        notice.temporary = "we had temporary problems searching for web pages" in body
                return results

            engine.extract_results = capture
    except (AttributeError, KeyError, TypeError):
        return


def _enable_brave_title_links(client) -> None:
    """Keep the title and URL on the same link, even with a nested title."""
    try:
        engines = client._get_engines("text", "brave")
        if len(engines) != 1 or engines[0].name != "brave":
            return
        engine = engines[0]
        fields = engine.elements_xpath
        if not fields["href"].startswith(".//a[div["):
            return
        title = ".//div[contains(concat(' ',normalize-space(@class),' '),' title ')]"
        link = f"(.//a[@href][{title}])[1]"
        engine.elements_xpath = {
            **fields,
            "href": link + "/@href",
            "title": f"({link}/{title})[1]//text()",
        }
    except (AttributeError, KeyError, TypeError):
        return


def _general_routes(query: str, phrase: str, primary: _YahooNotice, alternate: _YahooNotice, started: float):
    """Observe the primary page before ordering the remaining providers."""
    yield "text", "yahoo", phrase
    other_dates = _alternate_dates(phrase)
    retry = other_dates != phrase and (primary.empty or primary.temporary or primary.unavailable)
    # A healthy page with no usable cards is not an outage. Try the
    # equivalent date spelling first. On service errors keep the backoff.
    early = primary.empty and not (primary.temporary or primary.unavailable)
    if retry and early:
        yield "text", "yahoo", other_dates
    yield "news", None, query
    if retry and not early:
        yield "text", "yahoo", other_dates
    yield "text", "brave", query
    # The final provider group can take several seconds. If news and Brave
    # already supplied the backoff, allow the one recovery before that group.
    # A failed recovery must still fall through to every remaining provider.
    twice = primary.temporary and alternate.temporary
    elapsed = monotonic() - started if twice else None
    if elapsed is not None and 3 <= elapsed < 14:
        yield "text", "yahoo", phrase
    yield "text", "duckduckgo,google,startpage,mojeek,wikipedia,grokipedia", query
    if elapsed is not None and elapsed < 3 and 3 <= monotonic() - started < 14:
        yield "text", "yahoo", phrase


def _ddgs_search(query: str, limit: int, *, general: bool = False) -> list[SearchHit]:
    from ddgs import DDGS

    with DDGS() as ddgs:
        topic = general_topic(query) if general else None
        primary_query = topic.phrase if topic else query
        if general:
            started = monotonic()
            primary, alternate = _YahooNotice(), _YahooNotice()
            _enable_yahoo_mobile_results(ddgs, primary)
        # DDGS truncates merged results before we can reject missing links.
        # Isolate the primary source so a slow or malformed batch cannot
        # displace its hits. Keep the same topic and window on every route.
        routes = (_general_routes(query, primary_query, primary, alternate, started)
                  if general else (("text", None, query),))
        for index, (method, backend, phrase) in enumerate(routes):
            retry = index > 0 and backend == "yahoo"
            recovery = retry and phrase == primary_query
            hits = []
            try:
                kwargs = {"backend": backend} if backend else {}
                # DDGS ranks then slices the first page. Retain that page for
                # qualification, without paginating or growing the model input.
                batch = max(limit, 10) if topic and backend == "yahoo" else limit
                if retry:
                    with DDGS(timeout=3 if recovery else 5) as fresh:
                        _enable_yahoo_mobile_results(fresh, None if recovery else alternate)
                        items = fresh.text(phrase, max_results=batch, **kwargs)
                else:
                    if backend == "brave":
                        _enable_brave_title_links(ddgs)
                    items = getattr(ddgs, method)(phrase, max_results=batch, **kwargs)
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    url = item.get("href") or item.get("url") or ""
                    snippet = item.get("body") or item.get("snippet") or ""
                    if general and (not _valid_source(item.get("title"), url)
                                    or not isinstance(snippet, str) or any(h.url == url for h in hits)):
                        if topic and index == 0 and item.get("title") and url:
                            primary.empty = True
                        continue
                    if topic and not topic.matches(item["title"], snippet[:500]):
                        if index == 0:
                            primary.empty = True
                        continue
                    hits.append(SearchHit(title=item.get("title") or "", url=url,
                                          snippet=snippet[:500], query=query))
                    if general and len(hits) >= limit:
                        break
            except Exception:
                continue
            if hits:
                return hits
    return []


def _search_live(query: str, tavily_api_key: str | None, limit: int, *, general: bool = False) -> list[SearchHit]:
    if tavily_api_key:
        try:
            hits = _tavily_search(query, tavily_api_key, limit)
            if not general:
                return hits
            topic = general_topic(query)
            if usable := [hit for hit in hits if _valid_source(hit.title, hit.url)
                          and (not topic or topic.matches(hit.title, hit.snippet))]:
                return usable
        except Exception:
            pass
    try:
        return _ddgs_search(query, limit, general=general)
    except Exception:
        return []


def search_web(query: str, tavily_api_key: str | None, limit: int = 5, *, general: bool = False) -> list[SearchHit]:
    """Same query on the same market day returns the cached hits. Empty results are not cached."""
    key = cache.cache_key("general-search-v4" if general else "search", query, limit, cache.market_day())
    if general:
        if cached := _cached_hits(key, query, limit):
            return cached
    else:
        cached = cache.get(key)
        if cached is not None:
            return [SearchHit(**item) for item in cached]
    hits = (_search_live(query, tavily_api_key, limit, general=True) if general
            else _search_live(query, tavily_api_key, limit))
    if hits:
        cache.put(key, [hit.as_dict() for hit in hits])
    return hits


search_general_web = partial(search_web, general=True)
