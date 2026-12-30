"""서버를 켠 채로 REPORT.md 에 넣을 화면을 찍는다. 예: python tests/capture_report.py 1230-122916 school-2"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

out = Path(__file__).parent.parent / "output" / "captures"; out.mkdir(parents=True, exist_ok=True)
gid, pair = sys.argv[1:3]
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome"); pg = b.new_page(viewport={"width": 1360, "height": 900})
    pg.goto("http://127.0.0.1:8130/"); pg.wait_for_selector(f'[data-m="{gid}"]'); pg.wait_for_timeout(800); pg.screenshot(path=str(out / "1-home.png"))
    pg.click(f'[data-m="{gid}"]'); pg.wait_for_function("document.querySelector('#mnow').textContent.includes('완성')", timeout=60000); pg.wait_for_timeout(1500)
    pg.screenshot(path=str(out / "3-made.png"), full_page=True)
    pg.evaluate("document.querySelectorAll('main:not([hidden]) details').forEach(d => { if (/받은|돌려준/.test(d.querySelector('summary').textContent)) d.open = true })")
    pg.wait_for_timeout(500); pg.screenshot(path=str(out / "4-workers.png"), full_page=True)
    pg.goto(f"http://127.0.0.1:8130/?blind={pair}"); pg.wait_for_timeout(1500); pg.screenshot(path=str(out / "8-blind.png"))
    b.close()
