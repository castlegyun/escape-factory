"""혼자 하는 에이전트. 팀과 같은 모델, 지침, 코드 검사, 시험 플레이어를 쓰고, 입력마다 미리 정한 호출 수를 넘지 못한다."""
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from langchain.agents import create_agent
from langchain.agents.middleware import before_model
from langchain_core.tools import tool

from game import Game, GamePlan, Room, check_game, check_plan, check_room, long_plan, long_room
from llm import MAKER, PLAYER, Meter, model
from player import MAX_TURNS, play_room
from team import LEVEL, MAX_ROOMS, PLAN_PROMPT, PLAYERS, WORKER_PROMPT, pick_truth

SOLO = """너는 방탈출 게임을 혼자서 처음부터 끝까지 만든다. 뼈대도 방도 모두 네가 만들고, 점검과 고치기도 네가 정한다.
아래에 뼈대를 짜는 지침과 방을 만드는 지침이 있다. 워커에게 맡긴다는 말은 네가 이어서 직접 만든다는 뜻으로 읽는다.

[일하는 법]
- save_plan 으로 뼈대를 내고, save_room 으로 방을 하나씩 낸다. 낼 때마다 코드 검사 결과가 돌아온다. 걸린 것은 고쳐서 전체를 다시 낸다.
- test_final 은 정답을 모르는 플레이어 3명에게 조각만 주고 마지막 질문을 풀게 한다. test_room 은 3명에게 그 방을 풀게 하고 기록을 돌려준다. 쓸지 말지, 언제 쓸지는 네가 정한다.
- 네가 생각하는 것과 플레이어가 움직이는 것 모두 남은 호출 수에서 빠진다. 남은 수는 결과마다 알려 준다. 모든 방을 만들기 전에 다 쓰면 게임이 완성되지 않는다.
- 다 됐으면 도구를 부르지 말고 "끝"이라고 말한다.

[뼈대 지침]
""" + PLAN_PROMPT + "\n\n[방 지침]\n" + WORKER_PROMPT


def run_solo(prompt: str, budget: int, maker=MAKER, player=PLAYER, on_event=lambda t: None, level="easy") -> dict:
    t0, m, s, lock, log = time.time(), Meter(), {"plan": None, "rooms": {}}, threading.Lock(), []

    def left():
        return budget - m.calls

    def back(kind, text, **more):
        log.append({"at": round(time.time() - t0, 1), "do": kind, "got": text, **more})
        on_event(f"{log[-1]['at']}초 {kind} | {text[:150]!r} | 남은 호출 {left()}")
        return f"{text}\n(남은 호출 {left()}번)"

    @tool
    def save_plan(plan: GamePlan) -> str:
        """게임의 뼈대를 낸다. 다시 내면 앞의 것을 바꾼다."""
        with lock:
            errs = check_plan(plan, MAX_ROOMS, level) + long_plan(plan)
            if not errs:
                s["plan"] = plan
                s["rooms"] = {k: v for k, v in s["rooms"].items() if k in {r.id for r in plan.rooms}}
            return back("뼈대", "통과했다." if not errs else "걸렸다. 저장하지 않았다.\n- " + "\n- ".join(errs), content=plan.model_dump())

    @tool
    def save_room(room_id: str, room: Room) -> str:
        """방 하나를 낸다. 다시 내면 앞의 것을 바꾼다. 검사에 걸려도 저장은 되니 고쳐서 다시 낸다."""
        with lock:
            if not s["plan"] or room_id not in {r.id for r in s["plan"].rooms}:
                return back(f"방 {room_id}", "뼈대에 없는 방이다.")
            errs = check_room(s["plan"], room_id, room, level) + long_room(room)
            s["rooms"][room_id] = room
            return back(f"방 {room_id}", "통과했다." if not errs else "걸렸다.\n- " + "\n- ".join(errs), content=room.model_dump())

    @tool
    def test_room(room_id: str) -> str:
        """정답을 모르는 플레이어 3명이 방 하나를 풀게 한다."""
        with lock:
            turns = min(MAX_TURNS, (left() - 1) // PLAYERS)
            if room_id not in s["rooms"] or turns < 2:
                return back(f"시험 {room_id}", "아직 없는 방이거나 남은 호출이 모자란다.")
            g = Game(plan=s["plan"], rooms=s["rooms"])
            with ThreadPoolExecutor(PLAYERS) as ex:
                runs = list(ex.map(lambda _: play_room(g, room_id, player, m, turns=turns), range(PLAYERS)))
            return back(f"시험 {room_id}", f"{PLAYERS}명 중 {sum(r['solved'] for r in runs)}명이 풀었다.\n\n" + "\n\n".join(
                f"[플레이어 {i + 1}] {'풀었음' if r['solved'] else '못 풂'}\n" + "\n".join(f"{x['do']} → {x['got']}" for x in r["log"]) + f"\n마지막 말: {r['said']}"
                for i, r in enumerate(runs)), solved=sum(r["solved"] for r in runs))

    @tool
    def test_final() -> str:
        """정답을 모르는 플레이어 3명이 조각만 보고 마지막 질문을 풀게 한다."""
        with lock:
            if not s["plan"] or not s["plan"].final or left() <= PLAYERS:
                return back("마지막 질문 시험", "마지막 질문이 없거나 남은 호출이 모자란다.")
            got = pick_truth(s["plan"], player, m)
            return back("마지막 질문 시험", "\n".join(f"{x['choice']} ({x['reason']})" for x in got))

    @before_model(can_jump_to=["end"])
    def stop(state, runtime):
        return {"jump_to": "end"} if left() <= 0 else None

    a = create_agent(model(maker), tools=[save_plan, save_room, test_room, test_final], system_prompt=SOLO + LEVEL[level], middleware=[stop])
    a.invoke({"messages": [{"role": "user", "content": f"{prompt[:200]}\n(남은 호출 {left()}번)"}]}, config={"callbacks": [m], "recursion_limit": 400})
    g = Game(plan=s["plan"], rooms=s["rooms"]).model_dump() if s["plan"] else None
    return {"prompt": prompt, "level": level, "maker": maker, "player": player, "budget": budget, "seconds": round(time.time() - t0, 1), "total": m.dict(),
            "game": g, "result": check_game(Game.model_validate(g)) if g else {"escapable": False, "steps": 0, "errors": {"plan": ["뼈대를 내지 못했다"]}}, "log": log}
