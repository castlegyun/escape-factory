"""팀과 단일 에이전트를 같은 입력으로 견준다. 예: python compare.py school 1 easy
easy 는 사람이 직접 해 보고 고르는 쌍, hard 는 AI 만 풀어 차이를 재는 쌍이다. 쉬우면 둘 다 만점이라 차이가 안 보인다.
끝난 단계는 output/compare 에 남아 다시 부르지 않는다. 그림은 두 게임에 똑같이 나중에 입힌다."""
import json
import os
import random
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from baseline import run_solo
from game import Game, same
from llm import CallLimit, Meter
from player import play_room
from team import PlanFailed, pick_truth, run_team

JUDGE, JUDGES = os.getenv("JUDGE_MODEL") or "claude-cli:claude-haiku-5-5", 2      # 만들 때 쓰지 않은 다른 회사 모델이 방마다 따로 풀어 본다
OUT = Path(__file__).parent / "output" / "compare"
OUT.mkdir(parents=True, exist_ok=True)


def keep(name: str, make):
    f = OUT / f"{name}.json"
    if not f.exists():
        f.write_text(json.dumps(make(), ensure_ascii=False, indent=1), encoding="utf-8")
    return json.loads(f.read_text(encoding="utf-8"))


def judge(o: dict) -> dict:
    """완성된 방을 처음 보는 모델이 푼다. 만들지 못한 방은 못 푼 것으로 센다."""
    if not o["game"]:
        return {"rooms": {}, "final": None, "usage": Meter().dict()}
    g, m = Game.model_validate(o["game"]), Meter()
    todo = [(r.id, i) for r in g.plan.rooms if r.id in g.rooms for i in range(JUDGES)]
    with ThreadPoolExecutor(4) as ex:
        runs = list(ex.map(lambda x: play_room(g, x[0], JUDGE, m), todo))
    rooms = {r.id: [] for r in g.plan.rooms}
    for (rid, _), r in zip(todo, runs):
        rooms[rid].append(r)
    final = [same(x["choice"], g.plan.final.answer) for x in pick_truth(g.plan, JUDGE, m)] if g.plan.final else None
    return {"model": JUDGE, "rooms": rooms, "final": final, "usage": m.dict()}


def team_run(prompt: str, level: str, budget: int) -> dict:
    """팀이 뼈대를 못 정하고 멈춘 것도 실패한 결과로 남긴다."""
    try:
        return run_team(prompt, level=level, max_calls=budget)
    except PlanFailed as e:
        return {"game": None, "seconds": None, "total": e.usage, "result": {"escapable": False, "steps": 0, "errors": {"plan": [e.why]}}}
    except CallLimit as e:
        return {"game": None, "seconds": None, "total": e.usage, "result": {"escapable": False, "steps": 0, "errors": {"budget": [str(e)]}}}


def asked(o: dict, want) -> str:
    """부탁한 방을 다 만들었나. 적게 만든 쪽이 쉬워 보이지 않게 방과 자물쇠 수를 함께 적는다."""
    rs = o["game"]["plan"]["rooms"] if o["game"] else []
    ok = len(rs) == want if isinstance(want, int) else all(any(w in r["name"] for r in rs) for w in want)
    return f"부탁한 방 {'모두 있음' if ok else '빠짐'}(방 {len(rs)}, 자물쇠 {sum(r['locks'] for r in rs)})"


if __name__ == "__main__":
    key, n, level = sys.argv[1:4]
    x = next(x for x in json.loads((Path(__file__).parent / "data/inputs.json").read_text(encoding="utf-8")) if x["id"] == key)
    prompt, budget = x["prompt"], x["budget"]
    key += "hard" * (level == "hard")
    with ThreadPoolExecutor(2) as ex:      # 예산이 서로 상관없으니 동시에 만든다
        a = ex.submit(keep, f"{key}-{n}-team", lambda: team_run(prompt, level, budget))
        b = ex.submit(keep, f"{key}-{n}-solo", lambda: run_solo(prompt, budget, on_event=lambda t: print(t, flush=True), level=level))
    team, solo = a.result(), b.result()
    with ThreadPoolExecutor(2) as ex:
        a = ex.submit(keep, f"{key}-{n}-team-judge", lambda: judge(team)); b = ex.submit(keep, f"{key}-{n}-solo-judge", lambda: judge(solo))
    for who, o, j in (("팀", team, a.result()), ("단일", solo, b.result())):
        rs = j["rooms"]
        print(f"{who}: {asked(o, x['rooms'])} | 호출 {o['total']['calls']}/{budget}{' 상한을 넘어 실패로 셈' if o['total']['calls'] > budget else ''}"
              f" | 정답을 알면 탈출 가능 {o['result']['escapable']} | 마지막 질문을 맞힌 Claude {j.get('final')} | 검사에 걸린 방 {list(o['result']['errors'])} | Claude가 푼 방 "
              + ", ".join(f"{k} {sum(r['solved'] for r in v)}/{JUDGES}" for k, v in rs.items())
              + f" | {o['seconds']}초 {o['total']} | 평가 {j['usage']}")
    keep(f"{key}-{n}-blind", lambda: dict(zip("ab", random.sample(["team", "solo"], 2))))      # 어느 쪽이 누구 것인지는 고른 뒤에 연다
