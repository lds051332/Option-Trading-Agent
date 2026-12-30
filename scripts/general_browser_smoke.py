"""Optional S14 offline acceptance: python scripts/general_browser_smoke.py
Requires existing web/dist, Python Playwright and local Chrome. No install,
server, credentials, live market data, or default pytest discovery.
"""
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

DIST = Path(__file__).resolve().parents[1] / 'web' / 'dist'
ORIGIN = 'https://desk.invalid'
DAY, EXP = '2026-01-02', '2026-02-06'
ME = dict(ok=True, tickers=['NVDA'], cash=50000, delta=.15, shares=100,
          cost_basis=75, language='en', suggested_language='en', ads=None)


def sse(body):
    """Synthetic wire events; never call the screener or LLM."""
    if body["direction"] in ("neutral", "volatile"):
        return paired_sse(body)
    call = body['direction'] == 'bullish'
    right, kind, be = ('C', 'LONG_CALL', 102) if call else ('P', 'LONG_PUT', 98)
    lang = body['language']
    reason = '离线样例：预算不足' if lang == 'zh' else 'Offline fixture: insufficient budget'
    marker = f"OFFLINE {lang}/{body['direction']}"
    events, snapshots, decisions = [], [], []

    def event(name, data, ticker=None):
        payload = dict(type=name, message=marker, ticker=ticker, data=data)
        events.append(f'event: {name}\ndata: {json.dumps(payload)}\n\n')

    for i, ticker in enumerate(body['tickers']):
        premium = 2 if not i else 25  # One blocked lot would exceed the $2000 budget.
        q = dict(contract_id=f'{ticker}260206{right}00100000', ticker=ticker, expiry=EXP,
                 dte=35, strike=100, bid=premium-.1, ask=premium+.1, mid=premium, iv=.3,
                 delta=.5,  # ContractQuote uses absolute delta for both rights.
                 open_interest=500, volume=100, spread_pct=.1,
                 quote_source='nbbo', iv_source='chain', right=right)
        cid = f"{ticker}-{kind}-standard-{EXP.replace('-', '')}"
        cand = dict(candidate_id=cid, ticker=ticker, kind=kind, variant='standard',
                    legs=[dict(side='long', right=right, quote=q, ratio=1)], contracts=1,
                    multiplier=100, net_premium=-premium, max_profit=None if call else (100-premium)*100,
                    max_loss=premium*100, breakevens=[100+premium if call else 100-premium],
                    capital_required=premium*100+10, risk_required=premium*100+10, pop=.45, warnings=[], blocked_reasons=[reason] if i else [])
        snap = dict(ticker=ticker, spot=100, as_of=DAY, fetched_at=DAY+'T16:00:00Z', mode='general',
                    iv_context={"regime":"low"}, candidates=[cand], buckets={}, notes=[], calendar=dict(ticker=ticker, hard_skip=False,
                    hard_reasons=[], earnings_dates=[], fomc_dates=[], soft_macros=[], holding_start=DAY, holding_end=EXP))
        payoff = dict(structure=None, kind=kind, spot=100, expiry=EXP, dte=35, short_strike=100,
                      long_strike=100, breakeven=be, breakevens=[be], credit_per_share=-2,
                      contracts=1, max_profit_unbounded=call, max_profit=cand['max_profit'],
                      max_loss=200, loss_limited=True, assignment_cash=None, pnl_at_spot=-200,
                      x_min=90, x_max=110, points=[dict(spot=s, pnl=100*(max(s-100 if call else 100-s, 0)-2))
                                                   for s in sorted([90, be, 100, 110])])
        decisions.append(dict(ticker=ticker, action='SKIP' if i else 'OPEN', structure=None,
                              delta_bucket=None, contract_id=None if i else q["contract_id"], assignment_ok=False,
                              why=reason if i else marker, premium_tradeoff=None,
                              candidate_id=None if i else cid, payoff=None if i else payoff))
        snapshots.append(snap)
        event('screen_started', {}, ticker)
        event('screen_done', {'snapshot': snap}, ticker)
    desk = dict(decisions=decisions, portfolio_note=marker, used_llm=False)
    event('desk_done', {'desk': desk, 'changes': []})
    view = {k: body[k] for k in ('direction', 'risk_budget', 'cash', 'target_price') if k in body}
    event('run_finished', {'run': dict(mode='general', view=view, as_of=DAY, fetched_at=DAY+'T16:00:00Z',
          cash=body['cash'], snapshots=snapshots, events=[], desk=desk, warnings=[], llm_label='offline', language=lang)})
    return ''.join(events)


def paired_sse(body):
    # Run real offline assembly and stamping in the project environment. The
    # Playwright interpreter only needs the browser package.
    import subprocess
    root = DIST.parents[1]
    interpreter = root / ".venv" / "Scripts" / "python.exe"
    if not interpreter.exists():
        interpreter = root / ".venv" / "bin" / "python"
    return subprocess.check_output(
        [str(interpreter), "-X", "utf8", "-m", "tests.general_browser_fixture"],
        cwd=root, input=json.dumps(body).encode(), timeout=30).decode()


class OfflineRoutes:
    def __init__(self):
        self.enabled = False
        self.interrupt = False
        self.runs, self.headers, self.unexpected = [], [], []
        self.external = 0

    def __call__(self, route):
        req = route.request
        url = urlsplit(req.url)
        if f'{url.scheme}://{url.netloc}' != ORIGIN:
            self.external += 1  # Remote fonts/branding intentionally unavailable.
            return route.abort('blockedbyclient')
        if req.method == 'GET' and url.path == '/api/me':
            return route.fulfill(json={**ME, 'general': self.enabled})
        if req.method == 'GET' and url.path == '/api/demos':
            return route.fulfill(json={'scenarios': []})
        if req.method == 'POST' and url.path == '/api/runs' and self.enabled:
            body = req.post_data_json
            self.runs.append(body)
            self.headers.append((req.headers.get('accept'), req.headers.get('x-option-desk-lang')))
            if self.interrupt:
                return route.fulfill(content_type="text/event-stream", body=": interrupted\\n\\n")
            return route.fulfill(content_type='text/event-stream; charset=utf-8', body=sse(body))
        path = (DIST / url.path.lstrip('/')).resolve()
        if url.path in ('/', '/put', '/call', '/general'):
            path = DIST / 'index.html'
        if req.method == 'GET' and path.is_relative_to(DIST) and path.is_file():
            mime = {'.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.png': 'image/png'}
            return route.fulfill(path=path, content_type=mime.get(path.suffix, 'application/octet-stream'))
        self.unexpected.append((req.method, url.path))
        route.abort('blockedbyclient')


def layout(page, tables=False):
    assert page.evaluate('document.documentElement.scrollWidth === innerWidth'), 'page overflows viewport'
    if tables:
        collapsed = page.locator('details.run-trail:not([open]) > summary')
        if collapsed.count():
            collapsed.click()
        assert page.locator('.general-scroll').evaluate_all('''els => els.length && els.every(el => {
          el.scrollLeft = 40; const moved = el.scrollLeft > 0; el.scrollLeft = 0;
          return moved && el.getBoundingClientRect().right <= innerWidth;
        })'''), 'expected locally scrollable narrow tables'


def check_focus_exit(combo):
    # Deterministically exercise focus leaving before the pending select-on-focus
    # animation frame. Real Tab navigation and an unforced pointer click follow.
    stayed_outside = combo.evaluate('''async input => {
      const next = input.form.querySelector('input[type=number]');
      input.focus(); next.focus();
      await new Promise(requestAnimationFrame);
      await new Promise(requestAnimationFrame);
      return document.activeElement === next;
    }''')
    assert stayed_outside, 'ticker stole focus back on the next animation frame'
    expect(combo).to_have_attribute('aria-expanded', 'false')


def run_case(page, routes, lang, bullish):
    zh = lang == 'zh'
    direction = 'bullish' if bullish else 'bearish'
    form = page.locator('.general-form')
    submit = form.locator('[type=submit]')
    combos = form.locator('input[role="combobox"]')
    budget, _, target = form.get_by_role('spinbutton').all()
    check_focus_exit(combos.first)
    budget.fill('2000')
    if bullish:
        expect(form.locator('input:checked')).to_have_count(0)
        expect(submit).to_be_disabled()
    label = ('看涨' if bullish else '看跌') if zh else direction.title()
    form.get_by_role('radio', name=label, exact=True).check()
    add = form.get_by_role('button', name=re.compile('添加标的' if zh else 'Add ticker', re.I))
    if bullish:
        target.fill('123')
        add.click()
        expect(target).to_be_disabled()
        expect(target).to_have_value('')
        combos.nth(1).fill('NVDA')
        combos.nth(1).press('Tab')
        expect(submit).to_be_disabled()
        combos.nth(1).fill('AAPL')
        combos.nth(1).press('Tab')
        expect(combos.nth(1)).not_to_be_focused()
        expect(form.get_by_role('listbox')).to_have_count(0)
        add.click()
        expect(combos).to_have_count(3)
        expect(add).to_have_count(0)
        form.get_by_role('button', name=re.compile('移除|Remove', re.I)).last.click()
    else:
        form.get_by_role('button', name=re.compile('移除|Remove', re.I)).last.click()
        expect(target).to_be_enabled()
        expect(target).to_have_value('')
        target.fill('120')
        combos.first.fill('QQQ')
        combos.first.press('Tab')
        expect(target).to_have_value('')
        target.fill('90')
    layout(page)
    submit.click()
    marker = f'OFFLINE {lang}/{direction}'
    verdict = page.locator('article:has(.stamp-open)')
    expect(verdict).to_contain_text(marker)
    strategy = ('买入看涨期权' if bullish else '买入看跌期权') if zh else ('Long call' if bullish else 'Long put')
    expect(verdict.get_by_role('heading', level=3)).to_contain_text(strategy)
    expect(verdict.locator('table tbody')).to_contain_text(('NVDA260206C' if bullish else 'QQQ260206P')+'00100000')
    expect(verdict.locator('.payoff-plot')).to_be_visible()
    paths = verdict.locator('.payoff-line')
    expect(paths).to_have_count(2)
    up, down = paths.evaluate_all("els => els.map(el => el.getAttribute('d'))")
    assert up == down and up.count('L') == 3, (up, down)
    profit = ('无上限' if zh else 'Unbounded') if bullish else '$9,800'
    be = '102' if bullish else '98'
    assert verdict.locator('.payoff-stats dd').all_inner_texts() == [profit, be, '$200', ('净支出' if zh else 'Net debit')+' $2']
    if bullish:
        reason = '离线样例：预算不足' if zh else 'Offline fixture: insufficient budget'
        expect(page.locator('.general-reasons')).to_contain_text(('已阻止' if zh else 'Blocked')+': '+reason)
        skip = page.locator('article:has(.stamp-skip)')
        expect(skip).to_contain_text(reason)
        expect(skip.locator('.payoff-plot')).to_have_count(0)
    tickers = ['NVDA', 'AAPL'] if bullish else ['QQQ']
    assert routes.runs[-1] == dict(mode='general', tickers=tickers, direction=direction, risk_budget=2000,
                                   cash=50000, language=lang, **({} if bullish else {'target_price': 90}))
    assert routes.headers[-1] == ('text/event-stream', lang)
    layout(page, tables=True)
    count = len(routes.runs)
    page.reload()
    expect(verdict).to_contain_text(marker)
    expect(page.get_by_text(re.compile('本机缓存|Cached on this device'))).to_be_visible()
    assert len(routes.runs) == count
    print(f'PASS {marker}: {tickers}; refresh without POST')


def main():
    assert (DIST / 'index.html').is_file(), 'missing web/dist build'
    routes = OfflineRoutes()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome', args=['--disable-background-networking', '--disable-quic',
            '--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND'])
        ctx = browser.new_context(offline=True, service_workers='block', viewport={'width': 375, 'height': 812})
        page = ctx.new_page()
        page.set_default_timeout(20000)
        page.route('**/*', routes)
        errors = []
        page.on('pageerror', lambda err: errors.append(err.name))
        print('Chrome', browser.version, '375x812; all requests fulfilled locally or blocked')
        for path in ('/', '/general'):
            page.goto(ORIGIN+path)
            expect(page.locator('.mode-tabs a[href="/put"]')).to_be_visible()
            expect(page).to_have_url(ORIGIN+'/')
            expect(page.locator('a[href="/general"], .general-form')).to_have_count(0)
        routes.enabled = True
        page.reload()
        page.locator('nav.nav-list a[href="/general"]').click()
        expect(page).to_have_url(ORIGIN+'/general')
        print('PASS flag off home/direct redirect; flag on home entry')
        for lang in ('en', 'zh'):
            if lang == 'zh':
                page.get_by_role('button', name='中文', exact=True).first.click()
                expect(page.locator('.stamp-open')).to_have_count(0)
            run_case(page, routes, lang, True)
            page.get_by_role('button', name='修改参数' if lang == 'zh' else 'Edit inputs').click()
            run_case(page, routes, lang, False)
        page.get_by_role('button', name='EN', exact=True).first.click()
        expect(page.locator('article:has(.stamp-open)')).to_contain_text('OFFLINE en/bearish')
        expect(page.get_by_text('OFFLINE zh/bearish', exact=True)).to_have_count(0)
        for mode in ('put', 'call'):
            page.goto(ORIGIN+'/')
            page.locator(f'.mode-tabs a[href="/{mode}"]').click()
            expect(page).to_have_url(ORIGIN+'/'+mode)
            expect(page.locator('#ticker')).to_be_visible()
            check_focus_exit(page.locator('#ticker'))
            page.locator('#ticker').fill('qqq')
            page.locator('#ticker').press('Tab')
            expect(page.locator('#ticker')).to_have_value('QQQ')
            expect(page.get_by_role('listbox')).to_have_count(0)
            expect(page.locator('form input[type=number]')).to_have_count(2 if mode == 'put' else 3)
            expect(page.locator('.general-form, .stamp-open')).to_have_count(0)
        assert len(routes.runs) == 4 and not errors and not routes.unexpected, (errors, routes.unexpected)
        print(f'PASS cache language isolation, Wheel entries, narrow table scroll; 4 fixture POSTs; '
              f'{routes.external} external asset requests blocked; no unexpected same-origin requests or page errors')
        for lang, width in (("en", 1280), ("zh", 375)):
            page.set_viewport_size({"width": width, "height": 812})
            page.evaluate("localStorage.clear()")
            page.goto(ORIGIN+"/general")
            page.get_by_role("button", name="中文" if lang == "zh" else "EN", exact=True).first.click()
            form = page.locator(".general-form")
            budget, _, target = form.get_by_role("spinbutton").all()
            budget.fill("2000")
            form.locator("[value=bullish]").check()
            target.fill("115")
            for direction in ("neutral", "volatile"):
                form.locator("[value=volatile]").check()
                checkbox = form.get_by_role("checkbox")
                expect(checkbox).not_to_be_checked()
                checkbox.check()
                form.locator("[value=neutral]").check()
                expect(checkbox).to_have_count(0)
                expect(target).to_be_disabled()
                expect(target).to_have_value("")
                if direction == "volatile":
                    form.locator("[value=volatile]").check()
                    expect(checkbox).not_to_be_checked()
                    checkbox.check()
                count = len(routes.runs)
                form.locator("[type=submit]").click()
                article = page.locator("article:has(.stamp-open)")
                expect(article.locator(".payoff-plot")).to_be_visible()
                assert len(routes.runs) == count + 1
                assert "target_price" not in routes.runs[-1]
                assert routes.runs[-1].get("require_earnings", False) == (direction == "volatile")
                expect(article.locator("tbody tr")).to_have_count(4 if direction == "neutral" else 2)
                if direction == "volatile":
                    expect(article).to_contain_text("IV")
                else:
                    expect(article.locator(".payoff-kicker")).to_contain_text("5 组" if lang == "zh" else "5 units")
                    stats = article.locator(".payoff-stats dd").all_inner_texts()
                    assert stats[:3] == ["$697.5", "88.605 / 111.395", "$1,802.5"], stats
                    expect(article.locator(".general-metrics").first).to_contain_text("$88.605 / $111.395")
                    axis = article.locator(".payoff-ylabel").all_text_contents()
                    assert axis == ["+$697.5", "$0", "−$1,802.5"], axis
                layout(page, tables=width == 375)
                page.reload()
                expect(article).to_be_visible()
                page.get_by_role("button", name="修改参数" if lang == "zh" else "Edit inputs").click()
            routes.interrupt = True
            form.locator("[type=submit]").click()
            expect(page.get_by_role("alert")).to_be_visible()
            routes.interrupt = False
            print("PASS", lang, width, "two-sided structures, date constraint, stale input, refresh, interruption")
        page.add_init_script("""Object.defineProperty(window, 'localStorage', {get() {throw Error('off')}});
            const nativeFetch = window.fetch;
            window.runCalls = 0;
            window.fetch = (url, options) => {
              if (url === '/api/runs' && window.runCalls++ < 2) {
                return new Promise((_, reject) => options.signal.addEventListener('abort', () => {
                  window.aborts = (window.aborts || 0) + 1;
                  reject(new DOMException('cancelled','AbortError'));
                }));
              }
              return nativeFetch(url, options);
            };""")
        page.goto(ORIGIN+"/general")
        form = page.locator(".general-form")
        form.get_by_role("spinbutton").first.fill("1000")
        form.locator("[value=bearish]").check()
        form.evaluate("f => { f.requestSubmit(); f.requestSubmit() }")
        stop = page.get_by_role("button", name=re.compile("停止分析|Stop analysis", re.I))
        stop.click()
        expect(page.get_by_role("alert")).to_be_visible()
        assert page.evaluate("window.runCalls === 1 && window.aborts === 1")
        edit = page.get_by_role("button", name=re.compile("修改参数|Edit inputs"))
        edit.click()
        form.locator("[type=submit]").click()
        page.locator("nav.nav-list a[href='/']").click()
        page.locator('nav.nav-list a[href="/general"]').click()
        expect(form).to_be_visible()
        assert page.evaluate("window.aborts === 2")
        form.get_by_role("spinbutton").first.fill("1000")
        form.locator("[value=bearish]").check()
        form.locator("[type=submit]").press("Enter")
        expect(page.locator(".stamp-open")).to_be_visible()
        print("PASS storage disabled, duplicate submission, cancellation, leave and return, keyboard submit")
        assert not errors and not routes.unexpected, (errors, routes.unexpected)
        browser.close()


if __name__ == '__main__':
    main()
