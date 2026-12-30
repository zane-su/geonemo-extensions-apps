"""Optional loopback-only UI smoke check with Playwright in an independent environment."""

import os
from collections import Counter
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

from geoext.settings import BASE, PI_UI, UI, save


def check():
    errors = []
    external = set()

    def route(req):
        target = urlparse(req.request.url)
        if target.hostname == "127.0.0.1" or target.scheme in {"data", "blob", "about"}:
            req.continue_()
        else:
            external.add(target.hostname)
            req.abort()

    result = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=os.environ.get("CHROME_BIN") or None, headless=True
        )
        try:
            ctx = browser.new_context(viewport={"width": 1440, "height": 940}, locale="zh-CN")
            ctx.route("**/*", route)
            feed = ctx.request.get(UI + "/tasks/feed").json()
            tasks = [t for t in feed["tasks"] if t["status"] == "succeeded"]
            print("Feed", dict(Counter(t["kind"] for t in tasks)), flush=True)

            def visit(name, url, selector, images=0):
                page = ctx.new_page()
                page.on("pageerror", lambda e: errors.append((name, str(e)[:120])))
                page.on(
                    "response",
                    lambda r: (
                        errors.append((name, r.status, urlparse(r.url).path[:90]))
                        if r.status >= 400
                        else None
                    ),
                )
                try:
                    assert page.goto(url, wait_until="domcontentloaded", timeout=25000).ok
                    page.locator(selector).first.wait_for(timeout=25000)
                    if images:
                        page.wait_for_function(
                            """([s,n])=> [...document.querySelectorAll(s)]
                              .filter(i=>i.complete && i.naturalWidth>0 && i.getClientRects().length).length>=n""",
                            arg=[selector, images],
                            timeout=25000,
                        )
                    if name == "gallery":
                        # The hidden welcome suggestions use the same /preview/ URLs.
                        # Exercise an actual hit and all five dates in the viewer.
                        page.locator(".scene-panel .sc-card").first.click()
                        page.locator(".scene-dialog .sc-film").wait_for()
                        days = page.locator(".scene-dialog .sc-day")
                        assert days.count() == 5
                        for button in days.all():
                            day = button.get_attribute("data-date")
                            button.click()
                            assert button.get_attribute("aria-pressed") == "true"
                            page.wait_for_function(
                                """day => {
                                  const i = document.querySelector(".scene-dialog .sc-large img");
                                  return i && i.getClientRects().length && i.complete &&
                                    i.naturalWidth === 128 && i.naturalHeight === 128 &&
                                    i.src.includes("/preview/" + day + "/");
                                }""",
                                arg=day,
                                timeout=8000,
                            )
                    print("OK", name, flush=True)
                    result[name] = True
                finally:
                    page.close()

            visit("pi", PI_UI + "/", "#cards img", 3)
            visit("gallery", PI_UI + "/scenes", '.scene-panel .sc-card img[src^="/preview/"]', 2)
            visit("samples", UI + "/tasks/samples?dataset=floodplus", 'img[alt^="floodplus_"]', 1)
            for kind in (
                "sam",
                "sam3",
                "dinov3",
                "olmoearth",
                "tessera",
                "benchmark",
                "change",
                "match",
                "water",
            ):
                prefix = "files/cases" if kind in ("change", "match") else "earth-files"
                selector = f'.tc-pair img[src^="/tasks/{prefix}/"]'
                task = next(t for t in tasks if t["kind"] == kind)
                visit(
                    kind,
                    UI + "/tasks?run=" + task["id"],
                    ".tc-water svg" if kind == "water" else selector,
                    0 if kind == "water" else 2,
                )
            if any(t["kind"] == "maritime" for t in tasks):
                visit("maritime", PI_UI + "/maritime/", "h1")
                for entry in (r for r in tasks if r["kind"] == "maritime"):
                    visit(
                        "port_" + entry["inputs"][0],
                        UI + "/tasks?run=" + entry["id"],
                        ".tc-port img",
                        1,
                    )
            visit("examples", PI_UI + "/examples", "h1")
            assert not errors, errors[:8]
            assert not external, "Unexpected external browser requests"
            save(BASE / "artifacts" / "browser-check.json", result)
        finally:
            browser.close()


if __name__ == "__main__":
    check()
