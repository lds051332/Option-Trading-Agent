from __future__ import annotations

from dataclasses import dataclass
from functools import partial
from urllib.parse import urlsplit

from option_desk.events import cache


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


def _enable_yahoo_mobile_results(client) -> None:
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
    except (AttributeError, KeyError, TypeError):
        return


def _ddgs_search(query: str, limit: int, *, general: bool = False) -> list[SearchHit]:
    from ddgs import DDGS

    with DDGS() as ddgs:
        if general:
            _enable_yahoo_mobile_results(ddgs)
        # DDGS truncates merged results before we can reject missing links.
        # Isolate the primary source so a slow or malformed batch cannot
        # displace its hits. Keep the same topic and window on every route.
        routes = (
            ("text", "yahoo"),
            ("news", None),
            ("text", "brave"),
            ("text", "duckduckgo,google,startpage,mojeek,wikipedia,grokipedia"),
        ) if general else (("text", None),)
        for method, backend in routes:
            hits = []
            try:
                kwargs = {"backend": backend} if backend else {}
                for item in getattr(ddgs, method)(query, max_results=limit, **kwargs):
                    url = item.get("href") or item.get("url") or ""
                    if general:
                        link = urlsplit(url)
                        if link.scheme not in ("http", "https") or not link.hostname or not (item.get("title") or "").strip():
                            continue
                    hits.append(SearchHit(title=item.get("title") or "", url=url,
                                          snippet=(item.get("body") or item.get("snippet") or "")[:500],
                                          query=query))
            except Exception:
                continue
            if hits:
                return hits
    return []


def _search_live(query: str, tavily_api_key: str | None, limit: int, *, general: bool = False) -> list[SearchHit]:
    if tavily_api_key:
        try:
            return _tavily_search(query, tavily_api_key, limit)
        except Exception:
            pass
    try:
        return _ddgs_search(query, limit, general=general)
    except Exception:
        return []


def search_web(query: str, tavily_api_key: str | None, limit: int = 5, *, general: bool = False) -> list[SearchHit]:
    """Same query on the same market day returns the cached hits. Empty results are not cached."""
    key = cache.cache_key("general-search-v2" if general else "search", query, limit, cache.market_day())
    cached = cache.get(key)
    if cached is not None:
        return [SearchHit(**item) for item in cached]
    hits = (_search_live(query, tavily_api_key, limit, general=True) if general
            else _search_live(query, tavily_api_key, limit))
    if hits:
        cache.put(key, [hit.as_dict() for hit in hits])
    return hits


search_general_web = partial(search_web, general=True)
