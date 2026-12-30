"""Offline checks for the local scripts.phase3_preview server. Requires Chrome and Playwright."""
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = f"http://127.0.0.1:{int(os.getenv('PREVIEW_PORT', '5174'))}"
REPORTS = Path(__file__).resolve().parents[1] / "reports"
CASES = [("neutral", "CALENDAR"), ("bullish", "DIAGONAL"), ("bearish", "DIAGONAL"),
         ("hedge", "PROTECTIVE_PUT"), ("hedge", "COLLAR")]


def check(browser, lang, width):
    ctx = browser.new_context(viewport={"width": width, "height": 860})
    ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith(BASE + "/") else r.abort())
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.on("response", lambda res: errors.append(res.status) if res.status >= 400 else None)
    page.set_default_timeout(8000)
    page.goto(BASE + "/general?lang=" + lang)
    expect(page.locator("aside").first).to_contain_text("Offline preview")
    form = page.locator(".general-form")
    article = page.locator("article:has(.stamp-open)")
    for direction, kind in CASES:
        form.locator('input[min="100"][step="any"]').fill("4000")
        form.locator(f"input[value={direction}]").check()
        form.locator("select").select_option(kind)
        if direction == "hedge":
            shares = form.locator('input[step="100"]')
            shares.fill("150")
            form.locator('input[min="0"]:enabled').fill("118")
            expect(form.locator('[type=submit]')).to_be_disabled()
            shares.fill("200")
        with page.expect_request("**/api/runs") as req:
            form.locator('[type=submit]').click()
        body = req.value.post_data_json
        assert body["requested_kind"] == kind and body["direction"] == direction
        assert ("holdings" in body) == (direction == "hedge")
        expect(article.locator("tbody tr")).to_have_count(1 if kind == "PROTECTIVE_PUT" else 2)
        expect(article).to_contain_text("风险预算占用（买卖盘）" if lang == "zh" else "Risk used at bid/ask")
        if direction == "hedge":
            expect(article).to_contain_text("$118")
            expect(article.locator(".payoff-plot")).to_be_visible()
        else:
            expect(article.locator("polyline")).to_have_count(2)
            slider = article.get_by_role("slider")
            previous = slider.get_attribute("aria-valuetext")
            assert article.locator("svg:has(polyline)").evaluate("el => el.parentElement.scrollWidth <= el.parentElement.clientWidth")
            slider.press("Home")
            assert slider.get_attribute("aria-valuetext") != previous
            slider.press("End")
            if kind == "CALENDAR":
                slider.press("Home")
                slider.press("ArrowRight")
                article.locator("section:has(polyline)").last.screenshot(path=REPORTS / f"term-{lang}.png")
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
        page.reload()
        expect(article).to_be_visible()
        page.get_by_role("button", name="修改参数" if lang == "zh" else "Edit inputs").click()
        expect(form.locator("select")).to_have_value(kind)
        if direction == "hedge":
            expect(form.locator('input[step="100"]')).to_have_value("200")
        assert not errors, errors
        print("PASS", lang, width, direction, kind, "including cache reload")
    form.locator("input[value=volatile]").check()
    expect(form.locator("select")).to_have_value("")
    assert form.locator("select option").evaluate_all("items => items.map(el => el.value)") == [
        "", "LONG_STRADDLE", "LONG_STRANGLE",
    ]
    expect(form.locator('input[step="100"]')).to_have_count(0)
    ctx.close()


if __name__ == "__main__":
    REPORTS.mkdir(exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        for lang, width in (("zh", 1280), ("en", 375)):
            check(browser, lang, width)
        browser.close()
