"""서버를 켠 채로 첫 화면에 문장을 넣고, 만들어지는 과정을 찍는다. 예: python tests/make_browser.py "문장" 캡처폴더"""
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

shots = Path(sys.argv[2]); shots.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome"); pg = b.new_page(viewport={"width": 1360, "height": 1000})
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto("http://127.0.0.1:8130/"); pg.wait_for_selector("#shelf img"); pg.wait_for_timeout(600); pg.screenshot(path=str(shots / "home.png"))
    pg.fill("#ask input", sys.argv[1]); pg.click("#ask .go"); t0, seen = time.time(), set()
    while time.time() - t0 < 420:
        now = pg.locator("#mnow").inner_text()
        if now not in seen:
            seen.add(now); pg.wait_for_timeout(2500); print(round(time.time() - t0), now, flush=True)
            pg.screenshot(path=str(shots / f"make-{len(seen)}.png"), full_page=True)
        if "완성" in now or "문제가" in now or "횟수" in now: break
        pg.wait_for_timeout(500)
    print("화면 오류", errs); b.close()
