"""견줄 두 게임에 같은 방법으로 그림을 입혀 비교 화면에 올린다. 예: python blind.py school-1"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor

from app import COMPARE, GAMES
from art import draw_room

pair = sys.argv[1]
who = json.loads((COMPARE / f"{pair}-blind.json").read_text(encoding="utf-8"))
jobs = []
for x, w in who.items():
    g, d = json.loads((COMPARE / f"{pair}-{w}.json").read_text(encoding="utf-8"))["game"], GAMES / f"blind-{pair}-{x}"
    d.mkdir(exist_ok=True)
    (d / "game.json").write_text(json.dumps(g, ensure_ascii=False), encoding="utf-8")
    jobs += [(x, r, g["rooms"][r["id"]], d / r["id"]) for r in g["plan"]["rooms"] if r["id"] in g["rooms"] and not (d / r["id"] / "room.png").exists()]
with ThreadPoolExecutor(6) as ex:
    for (x, r, *_), a in zip(jobs, ex.map(lambda j: draw_room(*j[1:]), jobs)):
        print(x, r["name"], "빠진 그림", a["missing"], "약 $%.2f" % (a["image_tokens"] * 30e-6))
