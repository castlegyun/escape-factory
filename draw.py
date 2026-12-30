"""만든 게임의 그림을 그린다. 예: python draw.py output/try/school2.json output/games/school2"""
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import llm  # noqa: F401  .env 를 읽는다
from art import draw_room

g, out, t0 = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), Path(sys.argv[2]), time.time()
g = g.get("game", g)
with ThreadPoolExecutor(5) as ex:
    r = list(ex.map(lambda p: {"room": p["id"], **draw_room(p, g["rooms"][p["id"]], out / p["id"])}, g["plan"]["rooms"]))
(out / "game.json").write_text(json.dumps(g, ensure_ascii=False), encoding="utf-8")
print(round(time.time() - t0, 1), "초", r, "약 $%.2f" % (sum(x["image_tokens"] for x in r) * 30e-6))
