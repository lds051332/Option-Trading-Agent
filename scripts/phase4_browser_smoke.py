"""Offline regression against scripts.phase4_preview. Uses disposable Chrome contexts."""
import json
import re
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = "http://127.0.0.1:5175"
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
    expect(p.locator("header img").first).to_have_attribute("src", re.compile("^/assets/"))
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


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome",headless=True)
        for language, w in (("zh",1280),("en",375)):
            check(browser,language,w)
        check_migration(browser)
        browser.close()
