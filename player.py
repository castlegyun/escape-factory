"""정답을 모르는 AI 플레이어. 사람 화면에 보이는 것만 보고 방 하나를 푼다."""
import threading

from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware, ToolCallLimitMiddleware
from langchain_core.tools import tool

from game import Game, Play
from llm import Meter, model

MAX_TURNS = 10      # 플레이어 한 명이 생각하는 횟수
MAX_ACTS = 30       # 플레이어 한 명이 살펴보고 답을 넣는 횟수

PROMPT = """너는 방탈출 게임을 처음 하는 플레이어다. 방에 있는 것을 살펴보고 단서로 자물쇠를 풀어 물건을 얻는다.
- 먼저 look 으로 보이는 것을 모두 살펴본다. 한 번에 여러 개를 살펴봐도 된다.
- 단서에서 답을 추리한 뒤에 answer 를 쓴다. 숫자를 하나씩 바꿔 가며 찍지 않는다.
- [클리어]가 나오면 바로 끝낸다.
- 단서가 모자라거나 답이 여러 개로 읽히면 억지로 찍지 말고 끝낸다. 마지막 말에 어느 자물쇠에서 무엇이 헷갈렸는지 두 문장으로 적는다."""


def play_room(game: Game, rid: str, name: str, meter: Meter, on_act=lambda e: None, turns=MAX_TURNS) -> dict:
    p, log, lock = Play(game, only=rid), [], threading.Lock()

    def screen():
        v = p.view()["rooms"][0]
        return "보이는 것: " + ", ".join(f"{t['name']}(id={t['id']}{', 잠김' if t['locked'] else ''})" for t in v["things"])

    def act(what, out):
        log.append({"do": what, "got": out})
        on_act({"thing": what.split(": ")[1].split(" ←")[0], "tried": what.startswith("답"), "ok": out.startswith("열렸"), "done": p.cleared()})
        return out + ("\n[클리어]" if p.cleared() else "\n" + screen())

    @tool
    def look(thing_id: str) -> str:
        """물체 하나를 살펴본다."""
        with lock:
            return act(f"살펴봄: {thing_id}", p.look(rid, thing_id))

    @tool
    def answer(thing_id: str, value: list[str]) -> str:
        """잠긴 물체에 답을 넣는다. 숫자와 낱말은 하나만 든 목록, 순서 자물쇠는 보기를 순서대로 모두 넣는다."""
        with lock:
            return act(f"답을 넣음: {thing_id} ← {', '.join(value)}", p.answer(rid, thing_id, value))

    agent = create_agent(model(name), tools=[look, answer], system_prompt=PROMPT, middleware=[
        ModelCallLimitMiddleware(run_limit=turns, exit_behavior="end"),
        ToolCallLimitMiddleware(run_limit=MAX_ACTS)])
    r = agent.invoke({"messages": [{"role": "user", "content":
                     f"{game.plan.story}\n\n[{p.plans[rid].name}] {game.rooms[rid].intro}\n{screen()}"}]},
                     config={"callbacks": [meter]})
    n = sum(bool(t.lock) for t in game.rooms[rid].things)
    return {"solved": p.cleared(), "locks": n, "opened": len(p.opened), "acts": len(log),
            "wrong": [{"thing": t, "value": v} for _, t, v in p.wrong], "log": log, "said": r["messages"][-1].text}
