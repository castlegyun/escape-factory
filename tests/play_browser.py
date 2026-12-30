"""서버를 켠 채로 진짜 크롬에서 게임을 눌러 끝까지 탈출한다. 예: python tests/play_browser.py drawer3 캡처폴더 [너비 높이]"""
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).parent.parent
gid, shots = sys.argv[1], Path(sys.argv[2]); w, h = map(int, sys.argv[3:5] or (1360, 860))
g = json.loads((ROOT / "output/games" / gid / "game.json").read_text(encoding="utf-8"))
shots.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome"); pg = b.new_page(viewport={"width": w, "height": h}); pg.set_default_timeout(6000)
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    snap = lambda n: pg.screenshot(path=str(shots / f"{gid}-{w}-{n}.png"))
    pg.goto(f"http://127.0.0.1:8130/?play={gid}"); pg.wait_for_selector("#modal button"); snap("0-start"); pg.click("#modal button")
    done, first = set(), True
    for _ in range(12):
        for r in g["plan"]["rooms"]:
            tab = pg.locator(f'[data-r="{r["id"]}"]')
            if r["id"] in done or tab.is_disabled():
                continue
            tab.click(); pg.wait_for_timeout(700)
            if first: snap("1-room")
            things = {t["id"]: t for t in g["rooms"][r["id"]]["things"]}; seen, opened = set(), set()
            for _ in range(20):
                ids = [x.get_attribute("data-t") for x in pg.locator(".th").all()]
                left = [i for i in ids if i not in seen and not things[i]["lock"]] or [i for i in ids if things[i]["lock"] and i not in opened]
                if not left: break
                t = things[left[0]]; seen.add(t["id"]); th = pg.locator(f'[data-t="{t["id"]}"]')
                th.click(); pg.wait_for_function("!G.to"); pg.wait_for_timeout(300)
                if t["face"]: snap(f"2-face-{t['face']['kind']}")
                if L := t["lock"]:
                    snap(f"3-lock-{L['kind']}")
                    pg.click("#modal form .b.go"); pg.wait_for_function("document.querySelector('.no').textContent"); pg.click("[data-h]"); pg.wait_for_timeout(250)
                    if L["kind"] == "word": pg.fill("input.w", L["answer"][0])
                    elif L["kind"] == "order":
                        for x in L["answer"]: pg.locator("#modal .cards button").nth(L["options"].index(x)).click()
                    else:
                        s = list("0123456789") if L["kind"] == "number" else L["options"]
                        for i, x in enumerate(L["answer"][0] if L["kind"] == "number" else L["answer"]):
                            for _ in range(s.index(x)): pg.click(f'[data-i="{i}"][data-d="1"]')
                    if first: snap("4-filled")
                    pg.click("#modal form .b.go"); pg.wait_for_timeout(900); opened.add(t["id"]); snap(f"5-open-{r['id']}"); first = False
                    if t["item"]:
                        pg.wait_for_selector(".note", timeout=9000)
                pg.wait_for_timeout(80)
                for q in ("#modal [data-x]", "#modal .b.go"):
                    if pg.locator(q).count():
                        pg.click(q); break
            done.add(r["id"])
    pg.click("#exit"); pg.wait_for_timeout(300)
    if f := g["plan"]["final"]:
        snap("6-final")
        bad = next(i for i, o in enumerate(f["options"]) if o != f["answer"])
        pg.locator("#modal .cards button").nth(bad).click(); pg.wait_for_function("document.querySelector('#modal .no').textContent")
        pg.locator("#modal .cards button").nth(f["options"].index(f["answer"])).click()
    pg.wait_for_selector("text=탈출했습니다"); pg.wait_for_timeout(300); snap("7-end")
    print(gid, w, "탈출 성공. 방", len(done), "/", len(g["plan"]["rooms"]), "가로 넘침", pg.evaluate("document.documentElement.scrollWidth>innerWidth"), "화면 오류", errs)
    b.close()
