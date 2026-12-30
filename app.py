"""데모 서버. 한 문장을 받아 팀이 만드는 과정을 흘려보내고, 만든 게임을 플레이하게 한다. 정답은 서버 밖으로 나가지 않는다."""
import json
import queue
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints

from game import Game, Play
from llm import CallLimit, DailyLimit
from team import run_team

ROOT = Path(__file__).parent
GAMES = ROOT / "output" / "games"
GAMES.mkdir(parents=True, exist_ok=True)
app = FastAPI()
jobs: dict[str, dict] = {}
plays: dict[str, dict] = {}
BEST = "1230-122916"            # 첫 화면 맨 앞에 두는 대표 게임
making = threading.Lock()       # 한 번에 한 판만 만든다


def folder(gid: str) -> Path:
    if not re.fullmatch(r"[a-z0-9_-]{1,40}", gid) or not (GAMES / gid / "game.json").exists():
        raise HTTPException(404, "그런 게임이 없습니다.")
    return GAMES / gid


class Ask(BaseModel):
    prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]      # 공백만 넣으면 만들지 않는다


def why(e: Exception) -> str:
    """화면에 보일 까닭. 사용자가 고칠 수 있는 것은 무엇을 할지 알려 준다."""
    t = str(e).lower()
    if "spend limit" in t or "insufficient_quota" in t or "credit balance" in t:
        return "API 키의 사용 금액 한도에 닿아 멈췄습니다. 한도를 늘린 뒤에 다시 만들어 주세요."
    if "credentials" in t or "api_key" in t or "authentication" in t:
        return "API 키가 없거나 맞지 않습니다. .env 파일에 키를 넣고 서버를 다시 켜 주세요. 만들어 둔 게임은 키 없이 할 수 있습니다."
    return "만드는 중에 문제가 생겼습니다. 한 번 더 눌러 주세요."


@app.post("/api/make")
def make(a: Ask):
    if not making.acquire(blocking=False):
        raise HTTPException(409, "지금 다른 게임을 만들고 있습니다. 끝난 뒤에 다시 눌러 주세요.")
    gid = time.strftime("%m%d-%H%M%S")
    j = jobs[gid] = {"events": [], "new": threading.Condition()}
    t0 = time.time()

    def tell(e):
        with j["new"]:
            j["events"].append({"at": round(time.time() - t0, 2), **e})
            j["new"].notify_all()

    def work():
        try:
            o = run_team(a.prompt, on_event=tell, art_dir=GAMES / gid)
            res, names = o["result"], {r["id"]: r["name"] for r in o["game"]["plan"]["rooms"]}
            if not res["escapable"]:        # 끝까지 풀 수 없는 게임은 내놓지 않는다
                (ROOT / "state" / f"failed-{gid}.json").write_text(json.dumps(o, ensure_ascii=False, default=str), encoding="utf-8")
                return tell({"type": "error", "text": "만든 게임을 검사하니 끝까지 탈출할 수 없어 내놓지 않았습니다. 다시 만들어 주세요."})
            weak = [names[i] for i in names if i in res["stuck"] or i in res["errors"]]
            (GAMES / gid).mkdir(exist_ok=True)
            for n, x in (("game", o["game"]), ("record", {**{k: v for k, v in o.items() if k != "art_dir"}, "events": j["events"]})):
                (GAMES / gid / f"{n}.json").write_text(json.dumps(x, ensure_ascii=False), encoding="utf-8")
            tell({"type": "done", "game": gid, "seconds": o["seconds"], "total": o["total"], "weak": weak})
        except (CallLimit, DailyLimit) as e:
            tell({"type": "error", "text": str(e)})
        except Exception as e:
            print("제작 실패:", repr(e), flush=True)
            tell({"type": "error", "text": why(e)})
        finally:
            making.release()

    threading.Thread(target=work, daemon=True).start()
    return {"game": gid}


@app.get("/api/events/{gid}")
def events(gid: str):
    if gid not in jobs:
        raise HTTPException(404, "그런 작업이 없습니다.")
    j = jobs[gid]

    def flow():
        i = 0
        while True:
            with j["new"]:
                if i >= len(j["events"]):
                    j["new"].wait(15)
                new = j["events"][i:]
            i += len(new)
            for e in new:
                yield f"data: {json.dumps(e, ensure_ascii=False)}\n\n"
                if e["type"] in ("done", "error"):
                    return
            if not new:
                yield ": 기다리는 중\n\n"
    return StreamingResponse(flow(), media_type="text/event-stream")


@app.get("/api/games")
def games():
    out = []
    for f in sorted(GAMES.glob("*/game.json"), key=lambda f: (f.parent.name == BEST, f.stat().st_mtime), reverse=True):
        if f.parent.name.startswith("blind-"):      # 가린 비교용 게임은 비교 화면에서만 연다
            continue
        p = json.loads(f.read_text(encoding="utf-8"))["plan"]
        out.append({"id": f.parent.name, "title": p["title"], "rooms": [{"id": r["id"], "name": r["name"]} for r in p["rooms"]],
                    "record": (f.parent / "record.json").exists()})
    return out


@app.get("/api/record/{gid}")
def record(gid: str):
    """만든 과정. 정답이 들어 있어 화면은 누른 사람에게만 보여 준다."""
    f = folder(gid) / "record.json"
    if not f.exists():
        raise HTTPException(404, "만든 기록이 없습니다.")
    return FileResponse(f)


COMPARE = ROOT / "output" / "compare"


def pair_file(pair: str) -> Path:
    f = COMPARE / f"{pair}-blind.json"
    if not f.exists():
        f = COMPARE / "pilot" / f.name      # 지침을 고치기 전에 해 본 쌍
    if not re.fullmatch(r"[a-z]{1,20}-\d", pair) or not f.exists():
        raise HTTPException(404, "그런 비교가 없습니다.")
    return f


@app.get("/api/blind/{pair}")
def blind(pair: str):
    pair_file(pair)
    out = {}
    for x in "ab":
        g = json.loads((folder(f"blind-{pair}-{x}") / "game.json").read_text(encoding="utf-8"))["plan"]
        out[x] = {"id": f"blind-{pair}-{x}", "title": g["title"], "rooms": len(g["rooms"]), "first": g["rooms"][0]["id"]}
    return out


class Pick(BaseModel):
    winner: str = Field(pattern="^[ab=]$")
    reason: str = Field(min_length=2, max_length=1000)


@app.post("/api/blind/{pair}")
def pick(pair: str, p: Pick):
    """사람의 판단을 적어 둔 뒤에야 누가 만들었는지 알려 준다."""
    who = json.loads(pair_file(pair).read_text(encoding="utf-8"))
    with (COMPARE / "human.jsonl").open("a", encoding="utf-8") as h:
        h.write(json.dumps({"pair": pair, "at": time.strftime("%Y-%m-%d %H:%M"), "winner": who.get(p.winner, "same"), "reason": p.reason, "shown": who}, ensure_ascii=False) + "\n")
    return who


@app.get("/art/{gid}/{room}/{name}.png")
def art(gid: str, room: str, name: str):
    f = folder(gid) / room / f"{name}.png"
    if not re.fullmatch(r"\w+", room) or not re.fullmatch(r"\w+", name) or not f.exists():
        raise HTTPException(404)
    return FileResponse(f)


@app.post("/api/play/{gid}")
def start(gid: str):
    g = Game.model_validate_json((folder(gid) / "game.json").read_text(encoding="utf-8"))
    sid = uuid.uuid4().hex
    if len(plays) > 200:
        plays.pop(next(iter(plays)))
    plays[sid] = {"play": Play(g), "t": time.time(), "acts": 0}
    return {"sid": sid, "story": g.plan.story, "view": plays[sid]["play"].view(), **slots(g)}


def slots(g: Game) -> dict:
    """물체가 놓일 자리(0~1). 숨은 물체의 자리도 미리 비워 두어, 나타날 때 다른 물체가 움직이지 않는다."""
    out = {}
    for rid, r in g.rooms.items():
        for spot in ("wall", "floor"):
            ts = [t.id for t in r.things if t.spot == spot]
            for i, t in enumerate(ts):
                out[f"{rid}/{t}"] = round((i + .5) / len(ts), 4)
    return {"slots": out}


class Act(BaseModel):
    sid: str
    do: str
    room: str = ""
    thing: str = ""
    value: list[str] = Field(default=[], max_length=8)


@app.post("/api/act")
def act(a: Act):
    s = plays.get(a.sid)
    if not s:
        raise HTTPException(404, "시간이 오래 지나 게임이 닫혔습니다. 처음부터 다시 시작해 주세요.")
    p = s["play"]
    before, s["acts"] = (len(p.opened), len(p.have)), s["acts"] + 1
    if a.do == "look":
        text = p.look(a.room, a.thing)
    elif a.do == "answer":
        text = p.answer(a.room, a.thing, a.value)
    elif a.do == "hint":
        text = p.hint(a.room, a.thing)
    elif a.do == "escape":
        text = p.escape(a.value[0] if a.value else "")
    else:
        raise HTTPException(400, "모르는 행동입니다.")
    text = re.sub(r"\n\[(그림|잠김)\][^\n]*|\n보기: [^\n]*|\n\((숫자|글자|다이얼) \d+개\)|\n\[얻음\][^\n]*", "", text)     # 화면이 그림과 단추로 따로 보여 준다
    t = p._find(a.room, a.thing) if a.thing else None
    q = t.lock.question if t and t.lock and (a.room, a.thing) not in p.opened else ""
    out = {"text": text.strip(), "question": q, "opened": len(p.opened) > before[0], "got": p.names.get(p.have[-1]) if len(p.have) > before[1] else None, "view": p.view()}
    if p.escaped:
        out["score"] = {"seconds": round(time.time() - s["t"]), "acts": s["acts"], "hints": sum(p.hinted.values()), "wrong": len(p.wrong) + len(p.guesses)}
    return out


app.mount("/hero", StaticFiles(directory=ROOT / "web" / "hero"))


@app.get("/")
def home():
    return FileResponse(ROOT / "web" / "index.html", headers={"Cache-Control": "no-cache"})


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8130, log_level="warning")
