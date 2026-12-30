"""공개 페이지(docs/)를 진짜 크롬에서 확인한다. 예: python tests/pages_browser.py [주소]
1) 브라우저 규칙(local.js)과 서버 규칙(app.py)에 같은 행동을 섞어 넣어 응답이 똑같은지 본다. 2) 화면을 눌러 끝까지 탈출한다."""
import functools
import http.server
import json
import random
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).parent.parent; sys.path.insert(0, str(ROOT))
import app      # noqa: E402

if len(sys.argv) > 1:
    base = sys.argv[1]
else:       # 실제 주소처럼 하위 폴더에 두고 연다
    class H(http.server.SimpleHTTPRequestHandler):
        def translate_path(self, p): return super().translate_path(p.replace("/escape-factory/", "/", 1))
        def log_message(self, *a): pass
        def handle(self):
            try: super().handle()
            except ConnectionError: pass       # 창을 닫을 때 끊긴 요청
    http.server.ThreadingHTTPServer.request_queue_size = 128      # 그림을 한꺼번에 달라고 해도 거절하지 않게
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(H, directory=str(ROOT / "docs")))
    threading.Thread(target=srv.serve_forever, daemon=True).start(); base = f"http://127.0.0.1:{srv.server_port}/escape-factory/"


def moves(g, seed):
    """맞는 행동, 틀린 답, 없는 물건, 이른 탈출을 섞는다. 뒤로 갈수록 다 열린다."""
    R, out, all_ = random.Random(seed), [{"do": "escape", "value": ["x"]}], [(r, t) for r, x in g["rooms"].items() for t in x["things"]]
    for _ in range(140):
        r, t = R.choice(all_); a = {"room": r, "thing": t["id"]}; k = R.random()
        if k < .5: out.append({"do": "look", **a})
        elif k < .6: out.append({"do": "hint", **a})
        elif k < .65: out.append({"do": "look", "room": r, "thing": "none"})
        elif t["lock"]:
            v = t["lock"]["answer"]
            out.append({"do": "answer", **a, "value": R.choice([v, v, ["틀림"], [*v[::-1], "1"], list(v[0]) if len(v) == 1 else v])})
        else: out.append({"do": "answer", **a, "value": ["1"]})
    f = g["plan"]["final"]
    return out + ([{"do": "escape", "value": [o]} for o in [o for o in f["options"] if o != f["answer"]][:1] + [f["answer"]]] if f else [{"do": "escape", "value": [""]}])


def one(job):
    gid, w, h = job
    g = json.loads((ROOT / "docs/data" / f"{gid}.json").read_text(encoding="utf-8")); c, msgs = TestClient(app.app), []
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome"); pg = b.new_page(viewport={"width": w, "height": h}, has_touch=w < 500); pg.set_default_timeout(8000)
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.on("response", lambda r: errs.append(f"{r.status} {r.url}") if r.status >= 400 else None)
        pg.goto(base); pg.wait_for_selector(f'[data-g="{gid}"]')
        n = done = 0
        for seed in range(4):
            sv = c.post(f"/api/play/{gid}").json(); sid = sv.pop("sid"); ms = moves(g, seed)
            js = pg.evaluate("async([g,ms])=>{const s=await localApi('/api/play/'+g,{}),sid=s.sid;delete s.sid;delete s.pics;const o=[JSON.parse(JSON.stringify(s))];for(const m of ms)o.push(JSON.parse(JSON.stringify(await localApi('/api/act',{sid,...m}))));return o}", [gid, ms])
            py = [sv] + [c.post("/api/act", json={"sid": sid, **m}).json() for m in ms]
            for x in js + py: x.get("score", {}).pop("seconds", None)
            for i, (x, y) in enumerate(zip(js, py)):
                n += 1; assert x == y, (gid, seed, ms[i - 1] if i else "시작", x, y)
            done += bool(js[-1].get("score"))
        pg.click(f'[data-m="{gid}"]'); pg.wait_for_function("document.querySelector('#mnow').textContent.includes('완성')", timeout=40000)
        assert pg.locator(".site details").count() >= 2 * len(g["plan"]["rooms"])
        pg.goto(base + "?play=" + gid); pg.wait_for_selector("#modal button"); pg.click("#modal button"); opened = set()
        for _ in range(12):
            for r in g["plan"]["rooms"]:
                tab = pg.locator(f'[data-r="{r["id"]}"]')
                if r["id"] in opened or tab.is_disabled(): continue
                tab.click(); things = {t["id"]: t for t in g["rooms"][r["id"]]["things"]}; seen = set()
                pg.wait_for_function("r => G.room == r && document.querySelector('.th')", arg=r["id"]); pg.wait_for_timeout(400)
                for _ in range(20):
                    ids = [x.get_attribute("data-t") for x in pg.locator(".th").all()]; left = [i for i in ids if i not in seen and not things[i]["lock"]] or [i for i in ids if i not in seen]
                    if not left: break
                    t = things[left[0]]; seen.add(t["id"]); pg.locator(f'[data-t="{t["id"]}"]').click(); pg.wait_for_function("!G.to"); pg.wait_for_timeout(200)
                    if L := t["lock"]:
                        pg.wait_for_selector("#modal form")
                        if L["kind"] == "word": pg.fill("input.w", L["answer"][0])
                        elif L["kind"] == "order":
                            for x in L["answer"]: pg.locator("#modal .cards button").nth(L["options"].index(x)).click()
                        else:
                            want = list(L["answer"][0]) if L["kind"] == "number" else L["answer"]
                            for i, x in enumerate(want):
                                wh = pg.locator("#modal .wheel").nth(i)
                                for _ in range(12):
                                    e = wh.locator("span"); now = e.inner_text().strip() or e.locator("canvas").get_attribute("aria-label")
                                    if now == x: break
                                    wh.locator("button").last.click()
                        pg.click("#modal form .b.go"); pg.wait_for_function("!document.querySelector('#modal form')")
                        for x in things.values():       # 열면 나타나는 물건이 화면에 놓일 때까지
                            if x["hidden_in"] == t["id"]: pg.wait_for_selector(f'[data-t="{x["id"]}"]')
                        if t["item"]:       # 방을 풀면 수첩 알림이 조금 뒤에 뜬다. 사람처럼 닫고 이어 간다
                            pg.wait_for_selector("#modal .acts button"); pg.locator("#modal .acts button").last.click(); pg.wait_for_function("!document.querySelector('#modal').innerHTML")
                    elif pg.locator("#modal button").count(): pg.keyboard.press("Escape"); pg.wait_for_timeout(100)
                opened.add(r["id"])
            if len(opened) == len(g["plan"]["rooms"]): break
        pg.click("#exit")
        if f := g["plan"]["final"]: pg.wait_for_selector("#modal .cards button"); pg.locator("#modal .cards button", has_text=f["answer"]).click()
        pg.wait_for_selector("text=탈출했습니다"); wide = pg.evaluate("document.documentElement.scrollWidth>innerWidth"); b.close()
        return f"{gid} {w}: 규칙 {n}번 같음(탈출까지 {done}판), 화면에서 탈출 성공, 가로 넘침 {wide}, 오류 {errs}"


def safe(job):
    try:
        return True, one(job)
    except Exception as e:
        return False, f"{job} 실패: {type(e).__name__} {str(e)[:500]}"


with ThreadPoolExecutor(6) as ex:
    ids = [g["id"] for g in json.loads((ROOT / "docs/data/games.json").read_text(encoding="utf-8"))]
    got = list(ex.map(safe, [(g, w, h) for g in ids for w, h in ((1360, 860), (390, 800))]))
print("\n".join(t for _, t in got)); sys.exit(not all(ok for ok, _ in got))
