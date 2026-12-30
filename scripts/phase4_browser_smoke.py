"""Offline regression against scripts.phase4_preview. Uses disposable Chrome contexts."""
import json
import re
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = f"http://127.0.0.1:{int(os.getenv('PREVIEW_PORT', '5175'))}"
OUT = Path(__file__).resolve().parents[1] / "reports"


def check(browser, lang, width):
    zh = lang == "zh"
    ctx = browser.new_context(viewport={"width":width, "height":860}, service_workers="block")
    ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith(BASE + "/") else r.abort())
    p = ctx.new_page()
    p.set_default_timeout(6000)
    errors, pricing = [], []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.on("request", lambda r: pricing.append(r.post_data_json) if r.url.endswith("/evaluate") else None)

    def button(en, cn):
        return p.get_by_role("button", name=cn if zh else en, exact=True)

    def fits():
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors, errors

    p.goto(BASE + "/general?lang=" + lang)
    # URL language is per page. Use the switch to keep it across navigation and reload.
    p.locator(".lang-switch").get_by_role("button", name="中文" if zh else "EN", exact=True).first.click()
    form = p.locator(".general-form")
    form.locator('input[min="100"][step="any"]').fill("4000")
    form.locator("input[value=neutral]").check()
    form.locator("select").select_option("CALENDAR")
    form.locator("[type=submit]").click()
    button("Add to my positions","加入我的持仓").click()
    sheet = p.locator(".group-dialog")
    expect(sheet).to_be_visible()
    sheet.locator("[name=opened]").fill("2026-12-01")
    sheet.locator("[name=count]").fill("2")
    sheet.locator("[name=price0]").fill("3")
    sheet.locator("[name=price1]").fill("5")
    sheet.locator("button[type=submit]").click()
    expect(sheet).to_be_visible()
    sheet.locator("[type=checkbox]").check()
    sheet.locator("button[type=submit]").click()
    p.locator("article a[href='/positions']").click()
    cards = p.locator("article.position-group")
    expect(cards).to_have_count(1)
    expect(cards.first).to_contain_text("-$400")
    assert not pricing
    button("+ Add strategy position", "+ 记录策略组合").click()
    sheet.locator("select").first.select_option("COLLAR")
    for name, value in dict(ticker="AMD", count=2, opened="2026-12-01", expiry="2027-01-05", shares=100,
                            cost=118, strike0=95, strike1=105, price0=2, price1=3).items():
        sheet.locator(f"[name={name}]").fill(str(value))
    sheet.locator("[type=submit]").click()
    expect(sheet.get_by_role("alert")).to_be_visible()
    sheet.locator("[name=shares]").fill("200")
    assert sheet.evaluate("e=>e.scrollWidth<=e.clientWidth")
    sheet.locator("[type=submit]").click()
    expect(cards).to_have_count(2)
    p.reload()
    expect(cards).to_have_count(2)
    assert not pricing
    collar = cards.filter(has_text="AMD")
    collar.get_by_role("button", name="编辑" if zh else "Edit").click()
    sheet.locator("[name=note]").fill("local note")
    sheet.locator("[type=submit]").click()
    button("Revalue","重新计算").click()
    expect(collar).to_contain_text("-$3,600")
    assert len(pricing) == 1 and "local note" not in str(pricing)
    expect(button("Roll","滚仓")).to_have_count(0)
    fits()
    expect(p.locator(".wordmark:visible svg")).to_be_visible()
    expect(p.locator('link[rel="icon"]')).to_have_attribute("href", re.compile("^/(?:assets/|favicon)"))
    assert p.evaluate("Array.from(document.images).every(i=>i.complete && i.naturalWidth>0)")
    p.screenshot(path=OUT / f"positions-{lang}.png",full_page=True)
    with p.expect_download() as dl:
        button("Export","导出").click()
    exported = json.loads(dl.value.path().read_text(encoding="utf-8"))
    assert exported["schemaVersion"] == 2 and len(exported["positions"]) == 2
    collar.get_by_role("button", name="记录整组平仓" if zh else "Record group close").click()
    for name,value in dict(close0=3, close1=1, fees=2).items():
        sheet.locator(f"[name={name}]").fill(str(value))
    sheet.locator("[type=submit]").click()
    expect(collar).to_contain_text("$598")
    p.reload()
    expect(collar).to_contain_text("$598")
    other=ctx.new_page()
    other.goto(BASE+"/positions?lang="+lang)
    expect(other.locator("article.position-group")).to_have_count(2)
    button("Import","导入").click()
    p.locator('input[type=file]').set_input_files({"name":"book.json","mimeType":"application/json",
                                                 "buffer":json.dumps(exported).encode()})
    expect(button("Record group close","记录整组平仓")).to_have_count(2)
    expect(other.locator(".position-group .group-actions")).to_have_count(2)
    # v1 IDs are opaque strings. A valid ID may also be an Object property name.
    old = dict(id="constructor", ticker="MSFT", strategy="CSP", expiry="2027-01-05", strike=95,
               contracts=1, entryPremium=3, optionType="PUT", openedAt="2026-11-03",
               status="OPEN", assignmentOk=True, note="local Wheel note")
    button("Import","导入").click()
    p.locator('input[type=file]').set_input_files({"name":"legacy.json","mimeType":"application/json",
        "buffer": json.dumps(dict(schemaVersion=1, positions=[old])).encode()})
    wheel = p.locator("article").filter(has_text="MSFT")
    expect(wheel).to_be_visible()
    assert len(pricing)==1
    button("Revalue","重新计算").click()
    expect(collar).to_contain_text("-$3,600")
    expect(wheel.locator(".stamp")).to_have_class(re.compile("stamp-(hold|roll|open)"))
    assert len(pricing)==2 and len(pricing[-1]["positions"])==3 and "local Wheel note" not in str(pricing)
    with p.expect_download() as dl:
        button("Export","导出").click()
    mixed = json.loads(dl.value.path().read_text(encoding="utf-8"))
    assert len(mixed["positions"]) == 3 and mixed["positions"][-1]["note"] == old["note"]
    assert mixed["positions"][-1]["legs"][0]["right"] == "P"
    fits()
    saved = p.evaluate("localStorage.getItem('option-desk:positions:v2')")
    posts = []
    p.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)
    p.locator('a[href="/replay/positions"]').click()
    stage = p.locator("main")
    select = stage.locator("select")
    expect(select.locator("option")).to_have_count(6)
    card = stage.locator(".position-group")
    dates = stage.locator("button[aria-pressed]").filter(has_text="2026-")
    for i, (stamp, amount) in enumerate([
        ("open", "$80"), ("open", "$155"), ("open", "$515"),
        ("open", "-$7"), ("roll", "$942"), ("skip", None),
    ]):
        select.select_option(str(i))
        expect(card.locator(".stamp")).to_have_class(re.compile("stamp-hold"))
        dates.nth(1).click()
        expect(card.locator(".stamp")).to_have_class(re.compile("stamp-" + stamp))
        if amount:
            expect(card).to_contain_text(amount)
        else:
            expect(card).to_contain_text("没有当前报价" if zh else "No current quote")
        if i == 3:
            p.screenshot(path=OUT / f"replays-{lang}.png", full_page=True)
            dates.nth(2).click()
            expect(card).to_contain_text("已到首个到期日" if zh else "settlement")
        expect(card.locator("button")).to_have_count(0)
        fits()
    stage.locator('a[href="/replay"]').click()
    expect(p.locator('a[href^="/replay/"]')).to_have_count(4)
    assert not posts and p.evaluate("localStorage.getItem('option-desk:positions:v2')") == saved
    ctx.close()
    print("PASS",lang,width,"calendar fills, collar coverage, edit, P/L, close, import/export, cross-tab sync, mixed book, 6 isolated replays")


def check_migration(browser):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, service_workers="block")
    ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith(BASE + "/") else r.abort())
    p = ctx.new_page()
    errors, pricing = [], []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.on("request", lambda r: pricing.append(r.post_data_json) if r.url.endswith("/evaluate") else None)
    url = BASE + "/positions?lang=en"
    p.goto(url)
    legacy = json.dumps([dict(id="wheel", ticker="MSFT", strategy="CSP", expiry="2027-01-05", strike=95,
        contracts=1, entryPremium=3, optionType="PUT", openedAt="2026-11-03", status="OPEN", assignmentOk=True)])
    p.evaluate("raw => localStorage.setItem('option-desk:positions:v1',raw)", legacy)
    p.reload()
    card = p.locator("article").filter(has_text="MSFT")
    expect(card).to_be_visible()
    assert not pricing and p.evaluate("localStorage.getItem('option-desk:positions:v2')") is None
    card.get_by_role("button", name="Edit", exact=True).click()
    p.evaluate("""() => {
        window.originalWriter = Storage.prototype.setItem;
        Storage.prototype.setItem = () => { throw new DOMException("quota", "QuotaExceededError") };
    }""")
    save = p.get_by_role("button", name="Save position", exact=True)
    save.click()
    expect(p.get_by_role("dialog").get_by_role("alert")).to_be_visible()
    assert p.evaluate("localStorage.getItem('option-desk:positions:v2')") is None
    p.evaluate("() => { Storage.prototype.setItem = window.originalWriter; }")
    save.click()
    expect(p.get_by_role("dialog")).to_have_count(0)
    assert p.evaluate("localStorage.getItem('option-desk:positions:v1')") == legacy
    assert p.evaluate("JSON.parse(localStorage.getItem('option-desk:positions:v2')).positions[0].legs[0].right") == "P"
    assert not pricing
    card.get_by_role("button", name="Close position", exact=True).click()
    confirm = p.get_by_role("button", name="Confirm close", exact=True)
    confirm.click()
    expect(confirm).to_be_visible()
    assert p.evaluate("JSON.parse(localStorage.getItem('option-desk:positions:v2')).positions[0].status") == "OPEN"
    p.get_by_role("button", name="Cancel", exact=True).click()
    p.get_by_role("button", name="Revalue").click()
    expect(card.locator(".stamp")).to_have_class(re.compile("stamp-hold"))
    other = ctx.new_page()
    other.goto(url)
    other.get_by_role("button", name="Take-profit rules").click()
    other.locator('form input[type="number"]').first.fill("10")
    other.get_by_role("button", name="Save", exact=True).click()
    expect(card.locator(".stamp")).to_have_class(re.compile("stamp-idle"))
    assert len(pricing) == 1
    p.get_by_role("button", name="Revalue").click()
    expect(card.locator(".stamp")).to_have_class(re.compile("stamp-open"))
    assert pricing[-1]["settings"]["profitTarget"] == .1
    assert not errors, errors
    ctx.close()
    print("PASS lazy v1 migration, quota recovery, empty close, original bytes, cross-tab take-profit settings")


def check_filters(browser):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, service_workers="block")
    ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith(BASE + "/") else r.abort())
    p = ctx.new_page()
    p.set_default_timeout(6000)
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.goto(BASE + "/general?lang=zh")
    p.locator(".toolbar .tool:visible").click()
    expect(p.locator("html")).to_have_attribute("data-theme", "dark")
    examples = p.locator(".preview-choices button")
    expect(examples).to_have_count(6)
    examples.first.click()
    form = p.locator(".general-form")
    kinds = set()
    for direction in ("bullish", "bearish", "neutral", "volatile", "hedge"):
        if direction == "hedge":
            examples.last.click()
        form.locator(f'input[value="{direction}"]').check()
        kinds_in_menu = form.locator("select option").evaluate_all("opts=>opts.map(o=>o.value).filter(Boolean)")
        for kind in kinds_in_menu:
            form.locator("select").select_option(kind)
            form.locator('input[min="100"][step="any"]').fill("15000")
            with p.expect_request("**/api/runs") as sent:
                form.locator("[type=submit]").click()
            assert sent.value.post_data_json["requested_kind"] == kind
            article = p.locator(".general-verdict article")
            expect(article).to_be_visible()
            assert article.locator(".stamp-open").count(), (kind, article.inner_text()[:240])
            expect(article.get_by_role("img")).to_be_visible()
            assert p.evaluate("scrollY===0 && document.documentElement.scrollWidth<=innerWidth"), kind
            article.locator(".group-actions button").click()
            expect(p.locator(".group-dialog [name=opened]")).to_have_value("2026-12-01")
            assert p.locator(".group-dialog").evaluate("el=>el.scrollWidth<=el.clientWidth"), kind
            assert p.locator(".group-dialog input:not([type=checkbox])").evaluate_all(
                "fields => fields.length > 0 && fields.every(field => field.validity.valid)"
            ), kind
            p.keyboard.press("Escape")
            expect(p.locator(".group-dialog")).to_have_count(0)
            p.locator(".request-strip .muted-btn").click()
            expect(form.locator("select")).to_have_value(kind)
            kinds.add(kind)
    assert len(kinds) == 15 and not errors, (kinds, errors)
    assert p.evaluate("localStorage.getItem('option-desk:positions:v2')") is None
    ctx.close()
    print("PASS 15 strategy filters, both diagonals, mobile dark mode, prefill and cancel")


def check_wheel_spread(browser, ticker="SPREAD"):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, service_workers="block")
    ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith(BASE + "/") else r.abort())
    page = ctx.new_page()
    page.set_default_timeout(4500)
    page.goto(BASE + "/put?lang=zh")
    page.locator("#ticker").fill(ticker)
    page.locator("form [type=submit]").first.click()
    expect(page.locator(".stamp-open")).to_be_visible()
    page.reload()
    expect(page.locator(".stamp-open")).to_be_visible()
    page.get_by_role("button", name="加入我的持仓").click()
    sheet = page.locator(".group-dialog")
    expect(sheet.locator("[name=count]")).to_have_value("21")
    expect(sheet.locator("[name=strike0]")).to_have_value("92.5")
    assert float(sheet.locator("[name=strike1]").input_value()) == 90
    fills = [float(sheet.locator(f"[name=price{i}]").input_value()) for i in range(2)]
    assert all(p > 0 for p in fills) and round(fills[0]-fills[1],4) == .1306
    sheet.locator("button[type=submit]").click()
    expect(sheet).to_be_visible()
    assert not page.evaluate("localStorage.getItem('option-desk:positions:v2')")
    sheet.locator("[type=checkbox]").check()
    sheet.locator("button[type=submit]").click()
    expect(sheet).to_have_count(0)
    record, = page.evaluate("JSON.parse(localStorage.getItem('option-desk:positions:v2')).positions")
    assert record["strategy"] == "BULL_PUT_SPREAD" and record["contracts"] == 21
    assert [leg["side"] for leg in record["legs"]] == ["short", "long"]
    assert [leg["entryPremium"] for leg in record["legs"]] == fills
    page.locator('nav a[href="/positions"]').click()
    with page.expect_response("**/api/positions/evaluate") as response:
        page.get_by_role("button", name="重新计算").click()
    mark, = response.value.json()["evaluations"]
    assert mark["entryCash"] == 274.26 and record["ticker"] == ticker
    if ticker == "WIDE":
        assert mark["markPnl"] is mark["estimatedClosePnl"] is None and "QUOTE_UNAVAILABLE" in mark["warnings"]
    else:
        assert mark["markPnl"] == 0 and mark["estimatedClosePnl"] == -21, mark

    def disabled(route):
        route.fulfill(json={**route.fetch().json(), "general": False})

    page.route(BASE + "/api/me", disabled)
    page.goto(BASE + "/put?lang=zh")
    expect(page.locator(".stamp-open")).to_be_visible()
    expect(page.get_by_role("button", name="加入我的持仓")).to_have_count(0)
    ctx.close()
    print(f"PASS Wheel {ticker} reload, both fills, confirmation, grouped save, repricing and flag off")


def check_wheel(browser):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, service_workers="block")
    ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith(BASE + "/") else r.abort())
    p = ctx.new_page()
    p.set_default_timeout(6000)
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    for mode in ("put", "call"):
        p.goto(BASE + f"/{mode}?lang=zh")
        p.locator("form [type=submit]").first.click()
        expect(p.locator(".stamp-open")).to_be_visible()
        stats = p.locator(".payoff-stats")
        expect(stats).to_contain_text("股价跌到 $0 时")
        expect(stats).to_contain_text("每张净权利金")
        assert "无上限" not in stats.inner_text()
        assert p.evaluate("scrollY===0 && document.documentElement.scrollWidth<=innerWidth")
        p.get_by_role("button",name="加入我的持仓").click()
        expect(p.locator("dialog input[type=date]").last).to_have_value("2026-12-01")
        p.locator("dialog input[type=checkbox]").check()
        p.locator("dialog [type=submit]").click()
        expect(p.locator("dialog")).to_have_count(0)
    p.locator('nav a[href="/positions"]').click()
    expect(p.locator("article")).to_have_count(2)
    with p.expect_response("**/api/positions/evaluate") as response:
        p.get_by_role("button",name="重新计算").click()
    marks = response.value.json()["evaluations"]
    assert len(marks) == 2 and all(m["markPnl"] == 0 for m in marks), marks
    assert not errors, errors
    ctx.close()
    print("PASS Wheel put and call, finite downside, frozen date, premium precision, mark-to-entry")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome",headless=True)
        for language, w in (("zh",1280),("en",375)):
            check(browser,language,w)
        check_filters(browser)
        check_wheel(browser)
        check_wheel_spread(browser)
        check_wheel_spread(browser, "WIDE")
        check_migration(browser)
        browser.close()
