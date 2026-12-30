"""가린 비교 화면이 뜨고, 게임에 들어갔다 나오면 다시 고르는 화면으로 오는지 본다. 고르기는 누르지 않는다(사람의 판단만 남긴다).
예: python tests/blind_browser.py school-1 캡처폴더"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

pair, out = sys.argv[1], Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome")
    for w in (1360, 390):
        pg, bad = b.new_page(viewport={"width": w, "height": 860}), []
        pg.on("pageerror", lambda e: bad.append(str(e))); pg.on("response", lambda r: bad.append(r.url) if r.status >= 400 else None)
        pg.goto(f"http://127.0.0.1:8130/?blind={pair}"); pg.wait_for_selector("#blind form")
        pg.wait_for_load_state("networkidle"); pg.screenshot(path=out / f"blind-{w}.png", full_page=True)
        text = pg.inner_text("#blind")
        for k in "ab":
            pg.click(f'#blind [data-k="{k}"]'); pg.wait_for_selector("#game:not([hidden])"); pg.click("#modal button"); pg.wait_for_timeout(700)
            pg.click("#out"); pg.wait_for_selector("#blind form")
        print(w, "정체가 새는 낱말", [x for x in ("team", "solo") if x in pg.content().split("<script>")[0]], "해 봄 표시", pg.inner_text("#blind").count("해 봄"),
              "가로 넘침", pg.evaluate("document.documentElement.scrollWidth>innerWidth"), "화면 오류", bad)
    b.close()
