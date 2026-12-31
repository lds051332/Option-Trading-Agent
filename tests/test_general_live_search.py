"""Exercise DDGS routing with no network, including primary failures and day cache."""
import ddgs
import pytest

from option_desk.events import search
from option_desk.general import pipeline


@pytest.mark.parametrize("success_at", [0, 1, 2, 3, None])
def test_general_queries_keep_scope_and_fall_back(monkeypatch, tmp_path, success_at):
    monkeypatch.setenv("OPTION_DESK_SCOUT_CACHE", str(tmp_path / "g1.sqlite"))
    calls = []

    class Client:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def lookup(self, stage, query, max_results):
            calls.append(stage)
            assert query == "same query" and max_results == 4
            if stage == success_at:
                return [dict(title="Report", url="https://example.org/source", body="detail")]
            if stage == 0:
                return [dict(title="missing link", href="")]
            raise TimeoutError

        def text(self, query, *, max_results, backend="auto"):
            return self.lookup({"yahoo": 0, "brave": 2}.get(backend, 3), query, max_results)

        def news(self, query, *, max_results):
            return self.lookup(1, query, max_results)

    monkeypatch.setattr(ddgs, "DDGS", Client)
    for _ in range(2):
        hits = pipeline.search_web("same query", None, limit=4)
        if success_at is None:
            assert hits == []
        else:
            assert hits == [search.SearchHit("Report", "https://example.org/source", "detail", "same query")]
    assert calls == ([0, 1, 2, 3] * 2 if success_at is None else list(range(success_at + 1)))
    # A general search must never fill Wheel's cache, even with an identical query.
    search.search_web("same query", None, limit=4)
    assert calls[-1] == 3
    assert len(calls) == (9 if success_at is None else success_at + 2)


def test_yahoo_general_search_reads_mobile_and_desktop_results_without_global_changes(monkeypatch):
    from ddgs.ddgs import DDGS
    from ddgs.engines.yahoo import Yahoo

    # Two forms of the same organic result. An unrelated heading, ad and
    # linkless module on the same page must never count as coverage.
    mobile = """
        <section id="algo-bd"><section class="reg searchCenterMiddle">
        <section class="dd fst algo s-algo algo-sr Sr">
          <div class="grp grp-talgo">
            <div class="compTitle"><h3><a class="s-title" href="https://rd.search.yahoo.com/RU=https%3A%2F%2Fexample.org%2Fnews/RK=2">
              <span class="p-abs">Publisher</span>Fresh <b>report</b></a></h3></div>
            <div class="compText"><p>Actual details</p></div>
          </div>
        </section>
        <section class="ads"><h3><a href="https://example.com/ad">Sponsored</a></h3></section>
        <section class="s-algo"><h3>No link</h3></section></section></section>"""
    desktop = """
        <div class="algo relsrch"><div class="compTitle">
        <a href="https://example.org/news"><h3>Fresh report</h3></a></div>
        <div class="compText">Actual details</div></div>"""
    responses = iter([mobile, desktop, "<html><h3>no results</h3></html>"])
    def lookup(self, query, *, max_results, backend):
        if backend != "yahoo":
            return []
        yahoo, = self._get_engines("text", "yahoo")
        return [dict(title=r.title, href=r.href, body=r.body)
                for r in yahoo.post_extract_results(yahoo.extract_results(next(responses)))]

    monkeypatch.setattr(DDGS, "text", lookup)
    monkeypatch.setattr(DDGS, "news", lambda *a, **k: [])
    original = Yahoo.items_xpath, dict(Yahoo.elements_xpath)
    for _ in range(2):
        hits = search._ddgs_search("NVDA", 4, general=True)
        assert hits == [search.SearchHit("Fresh report", "https://example.org/news", "Actual details", "NVDA")]
    assert search._ddgs_search("NVDA", 4, general=True) == []
    assert (Yahoo.items_xpath, Yahoo.elements_xpath) == original

def test_mobile_nested_cards_never_merge_sibling_titles_links_or_descriptions():
    from ddgs.ddgs import DDGS

    with DDGS() as client:
        search._enable_yahoo_mobile_results(client)
        engine, = client._get_engines("text", "yahoo")
        html = """
          <section id="algo-bd"><section class="s-algo">
            <div class="grp grp-talgo"><div class="compTitle">
              <h3><a href="https://one.example/"><span class="p-abs">Site</span>First</a></h3>
              <a href="https://one.example/aux">More</a>
            </div></div>
            <div class="grp grp-talgo-ext"><div class="compText">Details</div></div>
            <section class="s-algo">
              <div class="grp grp-talgo"><div class="compTitle">
                <h3><a href="https://two.example/">Second</a></h3>
              </div></div>
              <div class="grp grp-talgo-ext"><div class="compText">Other</div></div>
            </section>
          </section></section>"""
        hits = engine.post_extract_results(engine.extract_results(html))
        assert [(r.title, r.href, r.body) for r in hits] == [
            ("First", "https://one.example/", "Details"),
            ("Second", "https://two.example/", "Other"),
        ]


@pytest.mark.parametrize("page, retry", [
    ("<div>We did not find results for: SNDK</div>", True),
    ("<div>We did <b>not</b> find results for: SNDK</div>", True),
    ("<div>We had temporary problems searching for web pages. Search again for SNDK</div>", True),
    ("<div>Verify you are human</div><script>We did not find results for</script>", False),
    (None, False),
])
def test_confirmed_empty_page_only_retries_once_with_identical_topic_and_dates(monkeypatch, page, retry):
    from ddgs.ddgs import DDGS

    seen, clients = [], []
    query = "SNDK Azure OR AI capex from 2026-12-30 through 2027-02-05"
    def lookup(self, q, *, max_results, backend):
        if backend != "yahoo":
            return []
        seen.append(q)
        clients.append(self)
        yahoo, = self._get_engines("text", "yahoo")
        if len(seen) == 1:
            if page:
                yahoo.extract_results(page)
            raise RuntimeError("No results found.")
        return [dict(title="Cloud spending", href="https://example.org/news", body="Article")]

    monkeypatch.setattr(DDGS, "text", lookup)
    monkeypatch.setattr(DDGS, "news", lambda *a, **k: [])
    hits = search._ddgs_search(query, 4, general=True)
    if retry:
        assert seen == [query, "SNDK Azure OR AI capex from Dec 30 2026 through Feb 5 2027"]
        assert len(hits) == 1 and hits[0].query == query
        assert clients[0] is not clients[1]
    else:
        assert not hits and seen == [query]


def test_bad_item_cannot_discard_valid_source_or_poison_general_cache(monkeypatch, tmp_path):
    monkeypatch.setenv("OPTION_DESK_SCOUT_CACHE", str(tmp_path / "cache.sqlite"))
    monkeypatch.setattr(search, "_tavily_search", lambda *a: [search.SearchHit("", "javascript:void(0)", "", "Q")])
    calls = []
    def text(self, query, **kwargs):
        calls.append(query)
        return [dict(title="bad", href="https://["), None, dict(title="ok", href="https://example.org/1")]
    from ddgs.ddgs import DDGS
    monkeypatch.setattr(DDGS, "text", text)
    monkeypatch.setattr(DDGS, "news", lambda *a, **k: [])
    for _ in range(2):
        assert search.search_general_web("Q", "test-key") == [search.SearchHit("ok", "https://example.org/1", "", "Q")]
    assert calls == ["Q"]

def test_brave_only_accepts_the_results_own_title_link(monkeypatch):
    from ddgs.ddgs import DDGS
    from ddgs.engines.brave import Brave

    original = dict(Brave.elements_xpath)
    page = """
        <div data-type="web">
          <a href="https://example.net/info">Info</a>
          <a href="https://example.org/report"><section><div class="title">Earnings</div></section></a>
          <a href="https://example.net/secondary"><div class="subtitle">Other</div></a>
        </div>
        <div data-type="web"><a href="https://example.org/page">Related</a><div class="title">Orphan</div></div>
    """
    def lookup(self, q, *, max_results, backend):
        if backend != "brave":
            return []
        engine, = self._get_engines("text", "brave")
        return [dict(title=r.title, href=r.href) for r in engine.extract_results(page)]

    monkeypatch.setattr(DDGS, "text", lookup)
    monkeypatch.setattr(DDGS, "news", lambda *_a, **_k: [])
    hits = search._ddgs_search("event", 4, general=True)
    assert hits == [search.SearchHit("Earnings", "https://example.org/report", "", "event")]
    assert Brave.elements_xpath == original


@pytest.mark.parametrize("first, second, elapsed, recover", [
    ("temporary", "temporary", 8, True),
    ("empty", "temporary", 9, False),
    ("temporary", "empty", 8, False),
    ("temporary", "challenge", 9, False),
    ("temporary", "limit", 9, False),
    ("temporary", "non200", 7, False),
    ("temporary", "temporary", 2.9, False),
    ("temporary", "temporary", 14, False),
])
def test_exact_recovery_only_after_two_explicit_transient_failures_and_backoff(
    monkeypatch, first, second, elapsed, recover,
):
    from ddgs.ddgs import DDGS

    failure = "We had temporary problems searching for web pages"
    pages = {
        "temporary": failure,
        "empty": "We did not find results for NVDA",
        "challenge": f"Verify you are human. {failure}",
        "limit": f"Too many requests. {failure}",
    }
    query = "NVDA from 2026-12-30 through 2027-02-05"
    timer = iter([100, 100 + elapsed])
    monkeypatch.setattr(search, "monotonic", lambda: next(timer, 100 + elapsed))
    attempts = []

    def lookup(self, q, *, max_results, backend):
        if backend != "yahoo":
            attempts.append(backend)
            return []
        attempts.append(q)
        if len(attempts) <= 2:
            page = (first, second)[len(attempts) - 1]
            if page != "non200":
                engine, = self._get_engines("text", "yahoo")
                engine.extract_results(f"<div>{pages[page]}</div>")
            raise RuntimeError("No results found.")
        assert self._timeout == 3 and max_results == 4
        return [dict(title="Report", href="https://example.org/news")]

    monkeypatch.setattr(DDGS, "text", lookup)
    monkeypatch.setattr(DDGS, "news", lambda *a, **k: [])
    hits = search._ddgs_search(query, 4, general=True)
    assert attempts[:3] == [query, "NVDA from Dec 30 2026 through Feb 5 2027", "brave"]
    assert len(attempts) == 4
    if recover:
        assert attempts[3] == query
    else:
        assert "duckduckgo" in attempts[3]
    assert [hit.query for hit in hits] == ([query] if recover else [])


@pytest.mark.parametrize("url", [
    "https://www.bing.com/aclick?x=1", "https://BING.com/aClick", "https://r.search.yahoo.com/RU=foo",
    "https://site.org:wrong/report", "http://site.org:99999/", "https://user@host.org",
    "https://example.org\\spoof", "https://exam\x00ple.org", "https://.", "https://a..com/a",
])
def test_reject_unusable_or_misleading_source_urls(url):
    assert not search._valid_source("News", url)


@pytest.mark.parametrize("bad", ["broken", [], [None], {"title": "bad"}, [
    {"query": "wrong", "url": "https://example.org", "title": "Report", "snippet": ""}
], [
    {"query": "Q", "url": "javascript:void(0)", "title": "Report", "snippet": ""}
], [
    {"query": "Q", "url": "https://example.org", "title": "Report", "snippet": []}
]])
def test_corrupt_general_cache_is_a_miss_and_repaired(monkeypatch, tmp_path, bad):
    db = tmp_path / "cache.sqlite"
    monkeypatch.setenv("OPTION_DESK_SCOUT_CACHE", str(db))
    good = search.SearchHit("Report", "https://example.org/1", "Text", "Q")
    lookups = []

    def lookup(*args, **kwargs):
        lookups.append(args)
        return [good]

    monkeypatch.setattr(search, "_search_live", lookup)
    assert search.search_general_web("Q", None) == [good]
    conn = search.cache._connect(db)
    key, = conn.execute("SELECT key FROM scout_cache").fetchone()
    if bad == "broken":
        conn.execute("UPDATE scout_cache SET value = ?", ("{",))
    else:
        search.cache.put(key, bad)
    for _ in range(2):
        assert search.search_general_web("Q", None) == [good]
    assert len(lookups) == 2


def test_general_search_discards_bad_items_and_deduplicates(monkeypatch):
    from ddgs.ddgs import DDGS
    url = "https://example.org/report"
    monkeypatch.setattr(DDGS, "text", lambda *_a, **_k: [
        dict(title="Report", href=url), dict(title="Bad", href="https://other.org", body=123),
        dict(title="Duplicate", href=url), dict(title="Related", href="https://example.org/2"),
    ])
    assert [h.title for h in search._ddgs_search("Q", 4, general=True)] == ["Report", "Related"]


@pytest.mark.parametrize("status", [500, 502, 503, 504, 403, 429, 202, 404])
def test_yahoo_does_not_treat_transient_upstream_errors_as_throttling_or_empty(monkeypatch, status):
    from types import SimpleNamespace
    from ddgs.ddgs import DDGS
    from ddgs.http_client import HttpClient

    queries = []
    query = "SNDK antitrust OR DOJ from 2026-12-30 through 2027-02-05"

    def request(self, method, url, **kwargs):
        assert url.startswith("https://search.yahoo.com/")
        queries.append(kwargs["params"]["p"])
        if len(queries) == 1:
            return SimpleNamespace(status_code=status, text="")
        page = '<div class="relsrch"><div class="Title"><a href="https://example.org/doc"><h3>SNDK lawsuit</h3></a></div></div>'
        return SimpleNamespace(status_code=200, text=page)

    original = DDGS.text
    monkeypatch.setattr(HttpClient, "request", request)
    monkeypatch.setattr(DDGS, "news", lambda *a, **k: [])
    monkeypatch.setattr(DDGS, "text", lambda self, *a, **k: original(self, *a, **k)
                        if k["backend"] == "yahoo" else [])
    hits = search._ddgs_search(query, 4, general=True)
    assert queries[0] == query
    if status >= 500:
        assert queries == [query, search._alternate_dates(query)]
        assert [h.query for h in hits] == [query]
    else:
        assert len(queries) == 1 and not hits


@pytest.mark.parametrize("topic, bad, good", [
    (0, "Cheap stock tips", "BIS announces China chip export restrictions"),
    (1, "GPU server hosting deals", "Hyperscaler AI capital spending slows"),
    (2, "DOJ asks court to block delivery merger", "SanDisk faces new antitrust suit"),
    (2, "Sandisk stock price today", "SNDK lowers guidance for the quarter"),
    (3, "Inflation-proof home loans", "January CPI and FOMC calendar"),
    (4, "AMD quarterly earnings", "SNDK earnings calendar"),
])
def test_real_general_topics_require_matching_sources_and_cache(monkeypatch, tmp_path, topic, bad, good):
    from datetime import date
    from ddgs.ddgs import DDGS

    query = list(pipeline._general_queries(["SNDK"], date(2026, 12, 30), date(2027, 2, 5)))[topic]
    monkeypatch.setenv("OPTION_DESK_SCOUT_CACHE", str(tmp_path / "news.db"))
    key = search.cache.cache_key("general-search-v3", query, 4, search.cache.market_day())
    search.cache.put(key, [search.SearchHit(bad, "https://example.org/bad", "", query).as_dict()])
    lookups = []

    def lookup(self, q, **kwargs):
        lookups.append(q)
        return [dict(title=bad, href="https://example.org/bad"),
                dict(title=good, href="https://example.org/verified")]

    monkeypatch.setattr(DDGS, "text", lookup)
    for _ in range(2):
        assert search.search_general_web(query, None, 4) == [
            search.SearchHit(good, "https://example.org/verified", "", query)]
    assert len(lookups) == 1 and "2026-12-30 through 2027-02-05" in lookups[0]


def test_unrelated_issuer_links_do_not_fill_a_topic_or_block_fallback(monkeypatch):
    from datetime import date
    from ddgs.ddgs import DDGS

    q = list(pipeline._general_queries(["PLTR"], date(2026, 12, 30), date(2027, 2, 5)))[2]
    seen = []

    def lookup(self, query, **kwargs):
        seen.append(query)
        if len(seen) == 1:
            return [dict(title="DOJ lawsuit against DoorDash", href="https://example.org/bad")]
        return [dict(title="Palantir lawsuit", href="https://example.org/legal")]

    monkeypatch.setattr(DDGS, "text", lookup)
    monkeypatch.setattr(DDGS, "news", lambda *a, **k: [])
    assert search._ddgs_search(q, 4, general=True) == [
        search.SearchHit("Palantir lawsuit", "https://example.org/legal", "", q)]
    assert len(seen) == 2 and all(name in seen[0] for name in ("PLTR", "DOJ", "lawsuit", "guidance cut"))
    assert "Dec 30 2026 through Feb 5 2027" in seen[1]


def test_production_query_templates_all_have_topic_checks_and_preserve_portfolio():
    from datetime import date
    from option_desk.events.general_topics import general_topic

    topics = [general_topic(q) for q in pipeline._general_queries(
        ["ABCD", "BRK.B"], date(2026, 12, 30), date(2027, 2, 5))]
    assert [t.kind for t in topics] == ["export", "cloud", "legal", "macro", "earnings"]
    assert topics[2].matches("BRK.B under antitrust investigation", "")
    assert topics[4].matches("Quarterly results", "NASDAQ:ABCD")
    assert not topics[4].matches("Quarterly earnings for ABCDE", "")
    assert not topics[2].matches("BRKXB lawsuit", "")
    assert all("ABCD OR BRK.B" in t.phrase for t in topics if t.kind != "macro")


def test_no_company_match_on_any_route_stays_empty_and_uncached(monkeypatch, tmp_path):
    from datetime import date
    from ddgs.ddgs import DDGS

    monkeypatch.setenv("OPTION_DESK_SCOUT_CACHE", str(tmp_path / "news.db"))
    q = list(pipeline._general_queries(["AMD"], date(2026, 12, 30), date(2027, 2, 5)))[4]
    calls = []

    def other(self, *args, **kwargs):
        calls.append(args[0])
        return [dict(title="NVDA earnings", href="https://example.org/foreign")]

    monkeypatch.setattr(DDGS, "text", other)
    monkeypatch.setattr(DDGS, "news", other)
    for _ in range(2):
        assert search.search_general_web(q, None, 4) == []
    assert calls.count(q) >= 2 and len(calls) == 10


def test_filter_full_first_page_before_limiting_topic_and_retry_same_scoped_query(monkeypatch):
    from datetime import date
    from ddgs.ddgs import DDGS
    from ddgs.http_client import HttpClient
    from types import SimpleNamespace

    q = list(pipeline._general_queries(["PLTR"], date(2026, 12, 30), date(2027, 2, 5)))[2]
    seen = []
    timer = iter([1, 8])
    monkeypatch.setattr(search, "monotonic", lambda: next(timer))

    def request(self, method, url, **kwargs):
        seen.append(kwargs["params"]["p"])
        body = "<div>We had temporary problems searching for web pages</div>"
        if len(seen) == 3:
            titles = ["DOJ sues unrelated company"] * 4 + [f"PLTR lawsuit {i}" for i in range(6)]
            body = "".join(f'<div class="relsrch"><div class="Title"><a href="https://example.org/{i}">'
                           f'<h3>{title}</h3></a></div></div>' for i, title in enumerate(titles))
        return SimpleNamespace(status_code=200, text=body)

    original = DDGS.text
    monkeypatch.setattr(HttpClient, "request", request)
    monkeypatch.setattr(DDGS, "news", lambda *a, **k: [])
    monkeypatch.setattr(DDGS, "text", lambda self, *a, **k: original(self, *a, **k)
                        if k["backend"] == "yahoo" else [])
    hits = search._ddgs_search(q, 4, general=True)
    assert len(seen) == 3 and seen[0] == seen[2] and seen[0].count("PLTR") == 4
    assert len(hits) == 4 and all(h.query == q and "PLTR" in h.title for h in hits)


@pytest.mark.parametrize("page, expected", [
    ('<div id="web"><ol class="reg searchCenterMiddle"><li><div class="Video uds">Videos</div></li></ol></div>', True),
    ('<div id="web"><ol class="reg searchCenterMiddle"><li>Verify you are human</li></ol></div>', False),
    ('<div id="web"><div class="sidebar">Search</div></div>', False),
    ('<div class="relsrch"><div class="Title"><a href="https://www.bing.com/aclick?ad=1">'
     '<h3>AI servers</h3></a></div></div>', True),
])
def test_yahoo_confirmed_shell_without_organic_sources(monkeypatch, page, expected):
    from datetime import date
    from types import SimpleNamespace
    from ddgs.ddgs import DDGS
    from ddgs.http_client import HttpClient

    q = list(pipeline._general_queries(["AAPL"], date(2026, 12, 30), date(2027, 2, 5)))[1]
    seen = []

    def request(self, method, url, **kwargs):
        seen.append(kwargs["params"]["p"])
        alternate = ('<div class="relsrch"><div class="Title"><a href="https://example.org/news">'
                     '<h3>Cloud spending</h3></a></div></div>')
        return SimpleNamespace(status_code=200, text=page if len(seen) == 1 else alternate)

    original = DDGS.text
    monkeypatch.setattr(HttpClient, "request", request)
    monkeypatch.setattr(DDGS, "news", lambda *a, **k: [])
    monkeypatch.setattr(DDGS, "text", lambda self, *a, **k: original(self, *a, **k)
                        if k["backend"] == "yahoo" else [])
    hits = search._ddgs_search(q, 4, general=True)
    assert seen == ([q, search._alternate_dates(q)] if expected else [q])
    assert [hit.url for hit in hits] == (["https://example.org/news"] if expected else [])


@pytest.mark.parametrize("message, expected", [
    ("We did not find results for SNDK", ["yahoo", "yahoo", "news"]),
    ("We had temporary problems searching for web pages", ["yahoo", "news", "yahoo"]),
])
def test_try_alternate_first_only_on_confirmed_empty_results(monkeypatch, message, expected):
    from ddgs.ddgs import DDGS

    seen = []

    def text(self, query, **kwargs):
        seen.append(kwargs["backend"])
        if len(seen) == 1:
            yahoo, = self._get_engines("text", "yahoo")
            yahoo.extract_results(f"<div>{message}</div>")
        return []

    monkeypatch.setattr(DDGS, "text", text)
    monkeypatch.setattr(DDGS, "news", lambda *_a, **_k: seen.append("news") or [])
    assert not search._ddgs_search("SNDK from 2026-12-30 through 2027-02-05", 4, general=True)
    assert seen[:3] == expected and seen[3] == "brave" and len(seen) == 5


def test_recover_before_slow_final_group_and_retain_fallback_on_failure(monkeypatch):
    from ddgs.ddgs import DDGS

    query = "NVDA earnings OR unexpected news from 2026-12-30 through 2027-02-05"
    seen = []
    timer = iter([0, 5])
    monkeypatch.setattr(search, "monotonic", lambda: next(timer, 6))

    def text(self, q, *, backend, max_results):
        seen.append(backend)
        if backend == "yahoo":
            engine, = self._get_engines("text", "yahoo")
            engine.extract_results("<div>We had temporary problems searching for web pages</div>")
        if "," in backend:
            return [dict(title="Nvidia earnings", href="https://example.org/news")]
        return []

    monkeypatch.setattr(DDGS, "text", text)
    monkeypatch.setattr(DDGS, "news", lambda *a, **k: seen.append("news") or [])
    assert search._ddgs_search(query, 4, general=True)
    assert seen[:5] == ["yahoo", "news", "yahoo", "brave", "yahoo"]
    assert len(seen) == 6 and "," in seen[-1]


@pytest.mark.parametrize("elapsed, count", [(2.99, 2), (3, 3), (13.999, 3), (14, 2)])
def test_fast_backups_never_bypass_backoff_or_enable_second_recovery(monkeypatch, elapsed, count):
    clock = iter([0.9, elapsed])
    monkeypatch.setattr(search, "monotonic", lambda: next(clock))
    notice = search._YahooNotice(temporary=True)
    q = "SNDK from 2026-12-30 through 2027-02-05"
    routes = list(search._general_routes(q, q, notice, notice, 0))
    assert sum(backend == "yahoo" for _, backend, _ in routes) == count
    assert sum(bool(backend and "google" in backend) for _, backend, _ in routes) == 1
