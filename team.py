"""에이전트 팀. 기획 → 워커(동시에) → 검사와 시험 플레이(동시에) → 점검 → 종합."""
import operator
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Annotated, Literal, TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send
from pydantic import BaseModel, Field

from game import Game, GamePlan, Room, check_game, check_plan, check_room
from llm import MAKER, PLAYER, Meter, ask
from player import play_room

MAX_ROOMS = 5       # 방 하나에 워커 한 명
MAX_DRAFTS = 3      # 워커가 코드 검사를 보고 고쳐 내는 횟수
PLAYERS = 3         # 방 하나를 따로 풀어 보는 플레이어 수
PASS = 2            # 이만큼 풀면 통과
MAX_REDO = 1        # 같은 방을 다시 맡기는 횟수

RULES = """[게임 규칙]
- 플레이어는 물체를 살펴보고(look), 자물쇠에 답을 넣고, 물건을 얻는다. 글로만 하는 게임이다.
- 자물쇠는 number(숫자 2~6자리), word(낱말 10자 이하), order(섞인 보기 3~6개를 순서대로) 세 가지다.
- 자물쇠의 단서는 같은 방의 다른 물체에 둔다. 단서는 그 자물쇠를 열기 전에 볼 수 있어야 한다.
- 물건을 합치거나 부수는 행동은 없다."""

PLAN_PROMPT = f"""너는 방탈출 게임 제작팀의 코디네이터다. 한 문장을 받아 게임의 뼈대를 짠다. 방마다 워커 한 명이 따로 만든다.
{RULES}
- 문장이 말하는 크기에 맞춰 방을 1~{MAX_ROOMS}개로 나눈다. 물건 하나나 아주 작은 공간이면 방 하나, 자물쇠 하나로 끝낸다. 문장에 방의 개수나 이름이 있으면 그대로 따른다.
- 마지막 문에서 거꾸로 정한다. 탈출에 필요한 물건 → 그 물건을 주는 방 → 그 방에 들어갈 때 필요한 물건.
- 방 하나를 풀면 물건 하나를 얻는다. 모든 방은 탈출에 필요해야 한다. 방이 셋 이상이면 동시에 풀 수 있는 방을 둔다.
- 워커는 서로의 방을 보지 못한다. brief 에 방의 분위기, 이야기에서 맡은 역할, 그 방의 자물쇠가 묻는 이야기 속 사실을 적는다. 방을 풀수록 이 이야기에 무슨 일이 있었는지 드러나게 하고, 방마다 추리하는 방법이 겹치지 않게 한다. 정답은 정하지 않는다."""

WORKER_PROMPT = f"""너는 방탈출 게임 제작팀의 워커다. 맡은 방 하나만 만든다.
{RULES}
- 자물쇠는 이야기 속 사실 하나를 묻는다(그가 마지막으로 나간 시각, 네 사람이 사라진 순서, 끝내 부르지 못한 이름). 플레이어는 그 자리에 있을 법한 물건(일기, 영수증, 멈춘 시계, 사진 뒷면, 녹음)을 견줘 그 사실을 추리한다.
- 푸는 법을 알려 주는 안내문을 두지 않는다. "첫 글자만 이어 붙일 것", "모두 더한 값이 암호", "이 순서대로 읽을 것" 같은 글은 숙제지 방탈출이 아니다. 물건이 스스로 말하게 한다.
- 물건 하나만 읽어서는 답이 안 나오고, 두 개 이상을 견주면 "아" 하고 풀려야 한다.
- 단서에서 정답까지 가는 길이 하나뿐이어야 한다. 읽는 순서, 세는 방법, 어느 글자를 쓰는지가 화면의 글만으로 정해져야 한다. 처음 보는 사람이 "아, 그래서 이 답이구나" 하고 납득해야 한다.
- 화면에 없는 지식이나 짐작이 필요하면 안 된다. how 에 적은 풀이의 근거는 모두 look, question, inside 에 있어야 한다.
- 정답을 그대로 적지 않는다. 단서는 되도록 물체 두 개 이상에 나눠 둔다.
- 물체는 4~7개. 단서가 아닌 물체는 한두 개만 두고, 단서로 착각할 숫자나 순서를 넣지 않는다.
- 자물쇠가 여러 개면 앞에서 연 곳에서 다음 단서가 나오게 잇는다. 마지막 자물쇠가 약속한 물건을 준다."""


class Verdict(BaseModel):
    cause: Literal["clue", "player"] = Field(description="clue=단서가 모자라거나 여러 뜻으로 읽힌다, player=단서는 충분한데 플레이어가 실수했다")
    reason: str = Field(description="플레이 기록의 어느 부분을 보고 그렇게 판단했는지 한두 문장")
    fix: str = Field(description="clue 일 때 워커에게 줄 수정 지시. 무엇을 고치고 무엇을 그대로 둘지. 고치는 방법은 하나만 정하고, 고친 뒤의 정답이 무엇이 되는지까지 적는다. 푸는 법을 대신 적어 주지 말고 화면에 빠진 사실만 더하게 한다. player 면 빈 문자열")


class Polish(BaseModel):
    story: str = Field(description="게임을 시작할 때 보여 줄 글 2~4문장")
    intros: list[str] = Field(description="방마다 들어설 때 보이는 글 2~3문장. 받은 방 순서대로")
    ending: str = Field(description="탈출했을 때 보여 줄 글 2~3문장")


class State(TypedDict):
    prompt: str
    maker: str
    player: str
    plan: dict
    todo: list                                  # 이번에 워커를 보낼 일 {"room", "fix", "old"}
    drafts: Annotated[list, operator.add]       # 워커가 낸 방. 다시 맡긴 것도 이어 붙여 둘 다 남긴다
    tests: Annotated[list, operator.add]        # 방마다 플레이어들의 기록
    reviews: Annotated[list, operator.add]
    spans: Annotated[list, operator.add]        # 누가 언제 시작해 언제 끝났나
    usage: Annotated[list, operator.add]
    game: dict
    result: dict


class Job:
    """노드 하나가 한 일의 시작, 끝, 호출 수를 남기고 화면에 알린다."""

    def __init__(self, who, room=None, turn=1):
        self.m, self.w = Meter(), get_stream_writer()
        self.info = {"who": who, "room": room, "turn": turn, "start": time.time()}
        self.w({"type": "start", **self.info})

    def done(self, **show):
        self.info |= {"end": time.time(), **self.m.dict()}
        self.w({"type": "end", **self.info, **show})
        return {"spans": [self.info], "usage": [self.m.dict()]}


def latest(s: State) -> dict:
    return {d["room"]: d for d in s["drafts"]}      # 나중 것이 앞의 것을 덮는다


def as_game(s: State) -> Game:
    return Game(plan=GamePlan.model_validate(s["plan"]),
                rooms={k: Room.model_validate(d["content"]) for k, d in latest(s).items() if d["content"]})


def plan(s: State):
    j = Job("기획")
    msgs = [{"role": "user", "content": s["prompt"]}]
    for _ in range(MAX_DRAFTS):
        p = ask(s["maker"], PLAN_PROMPT, msgs, GamePlan, j.m)
        errs = check_plan(p, MAX_ROOMS)
        if not errs:
            break
        msgs += [{"role": "assistant", "content": p.model_dump_json()},
                 {"role": "user", "content": "코드 검사에서 걸렸다. 고쳐서 전체를 다시 내라.\n- " + "\n- ".join(errs)}]
    else:
        raise RuntimeError("방의 연결을 정하지 못했습니다: " + "; ".join(errs))
    return {"plan": p.model_dump(), "todo": [{"room": r.id, "fix": "", "old": None, "turn": 1} for r in p.rooms],
            **j.done(plan=p.model_dump())}


def to_workers(s: State):
    if not s["todo"]:
        return "synthesize"
    return [Send("worker", {"plan": s["plan"], "maker": s["maker"], "job": t}) for t in s["todo"]]


def worker(s: dict):
    """받는 것은 세계관, 자기 방의 약속, 다른 방의 이름과 지시뿐이다."""
    t = s["job"]
    p = GamePlan.model_validate(s["plan"])
    r = next(x for x in p.rooms if x.id == t["room"])
    j = Job("워커", r.id, t["turn"])
    names = {i.id: i.name for i in p.items}
    order = (f"[세계관] {p.story}\n[맡은 방] {r.name}\n[제작 지시] {r.brief}\n[자물쇠 수] {r.locks}개\n"
             f"[들고 들어오는 물건] {', '.join(names[i] for i in r.needs) or '없음'}\n"
             f"[이 방이 줘야 하는 물건] {names[r.gives]} (item={r.gives})\n"
             f"[다른 워커가 맡은 방] {'; '.join(f'{x.name}: {x.brief[:80]}' for x in p.rooms if x.id != r.id) or '없음'}")
    msgs = [{"role": "user", "content": order}]
    if t["old"]:
        msgs += [{"role": "assistant", "content": Room.model_validate(t["old"]).model_dump_json()},
                 {"role": "user", "content": "시험해 보니 문제가 있다. 지시한 곳만 고치고 나머지는 그대로 두어 전체를 다시 내라.\n" + t["fix"]}]
    room, errs, history = None, ["만들지 못했다"], []
    for _ in range(MAX_DRAFTS):
        room = ask(s["maker"], WORKER_PROMPT, msgs, Room, j.m)
        errs = check_room(p, r.id, room)
        history.append(errs)
        if not errs:
            break
        msgs += [{"role": "assistant", "content": room.model_dump_json()},
                 {"role": "user", "content": "코드 검사에서 걸렸다. 걸린 곳을 고쳐 전체를 다시 내라.\n- " + "\n- ".join(errs)}]
    d = {"room": r.id, "turn": t["turn"], "order": order, "fix": t["fix"], "content": room.model_dump(),
         "errors": errs, "history": history}
    return {"drafts": [d], **j.done(draft=d)}


def gather(s: State):
    """워커가 모두 돌아오면 여기로 모인다. 코드 검사는 워커가 이미 받았으므로 시험할 방만 넘긴다."""
    return {}


def to_testers(s: State):
    now = latest(s)
    ready = [Send("tester", {"game": as_game(s).model_dump(), "player": s["player"], "room": t["room"], "turn": t["turn"]})
             for t in s["todo"] if not now[t["room"]]["errors"]]
    return ready or "review"


def tester(s: dict):
    j, g = Job("플레이어", s["room"], s["turn"]), Game.model_validate(s["game"])
    with ThreadPoolExecutor(PLAYERS) as ex:
        runs = list(ex.map(lambda _: play_room(g, s["room"], s["player"], j.m), range(PLAYERS)))
    t = {"room": s["room"], "turn": s["turn"], "solved": sum(r["solved"] for r in runs), "of": PLAYERS, "runs": runs}
    return {"tests": [t], **j.done(test=t)}


REVIEW_PROMPT = """너는 방탈출 게임 제작팀의 코디네이터다. 정답을 모르는 플레이어들이 방 하나를 푼 기록과, 만든 사람의 풀이를 견줘 본다.
- 플레이어가 못 풀었다고 퍼즐이 잘못된 것은 아니다. 화면에 나온 글만으로 풀이의 단계가 모두 정해지는지 직접 따져 본다.
- 플레이어들이 서로 다른 답을 넣었거나, 풀이에 필요한 규칙(읽는 순서, 세는 방법)이 화면에 없으면 clue 다.
- 단서가 충분한데 잘못 세거나 덜 살펴본 것이면 player 다."""


def review(s: State):
    j, now, todo, notes = Job("점검"), latest(s), [], []
    g = as_game(s)
    last = {t["room"]: t for t in s["tests"]}
    for t in s["todo"]:
        rid, d = t["room"], now[t["room"]]
        if d["errors"]:
            n = {"room": rid, "turn": t["turn"], "by": "code", "cause": "clue", "reason": "; ".join(d["errors"]), "fix": "- " + "\n- ".join(d["errors"])}
        elif last[rid]["solved"] >= PASS:
            notes.append({"room": rid, "turn": t["turn"], "by": "players", "cause": "ok", "reason": f"{PLAYERS}명 중 {last[rid]['solved']}명이 풀었다", "fix": ""})
            continue
        else:
            runs = "\n\n".join(f"[플레이어 {i + 1}] {'풀었음' if r['solved'] else '못 풂'}\n" + "\n".join(f"{x['do']} → {x['got']}" for x in r["log"])
                               + f"\n마지막 말: {r['said']}" for i, r in enumerate(last[rid]["runs"]))
            v = ask(s["maker"], REVIEW_PROMPT, [{"role": "user", "content":
                    f"[만든 방과 풀이]\n{g.rooms[rid].model_dump_json()}\n\n{runs}"}], Verdict, j.m)
            n = {"room": rid, "turn": t["turn"], "by": "lead", **v.model_dump()}
        n["redo"] = n["cause"] == "clue" and t["turn"] <= MAX_REDO
        notes.append(n)
        if n["redo"]:
            todo.append({"room": rid, "fix": n["fix"], "old": d["content"], "turn": t["turn"] + 1})
    return {"todo": todo, "reviews": notes, **j.done(reviews=notes)}


POLISH_PROMPT = """너는 방탈출 게임 제작팀의 코디네이터다. 따로 만든 방들을 한 이야기로 묶는다.
- 시작하는 글, 방에 들어서는 글, 끝나는 글만 다시 쓴다. 방에서 방으로 이야기가 이어지게 한다.
- 물체의 글과 퍼즐은 고칠 수 없다. 정답이나 푸는 방법을 흘리지 않는다. 방에 없는 물체를 있다고 쓰지 않는다."""


def synthesize(s: State):
    j, g = Job("종합"), as_game(s)
    ids = [r.id for r in g.plan.rooms if r.id in g.rooms]
    before = check_game(g)
    p = ask(s["maker"], POLISH_PROMPT, [{"role": "user", "content": f"[뼈대] {g.plan.model_dump_json()}\n\n" + "\n\n".join(
        f"[{i}] 지금 글: {g.rooms[i].intro}\n물체: {', '.join(t.name for t in g.rooms[i].things)}" for i in ids)}], Polish, j.m)
    new = g.model_copy(deep=True)
    new.plan.story, new.plan.ending = p.story, p.ending
    kept = "묶은 글을 씀"
    if len(p.intros) == len(ids):
        for i, t in zip(ids, p.intros):
            new.rooms[i].intro = t
    answers = [a for r in g.rooms.values() for t in r.things if t.lock and t.lock.kind != "order" for a in t.lock.answer if len(a) > 1]
    text = p.story + p.ending + "".join(p.intros)
    if any(a in text for a in answers) or check_game(new) != before:      # 묶다가 정답을 흘리거나 게임이 바뀌면 묶기 전 글로 되돌린다
        new, kept = g, "정답이 새어 묶기 전 글로 되돌림"
    last = {t["room"]: t for t in s["tests"]}
    stuck = [i for i in (r.id for r in g.plan.rooms) if i not in last or last[i]["turn"] != latest(s)[i]["turn"]
             or (last[i]["solved"] < PASS and [n for n in s["reviews"] if n["room"] == i][-1]["cause"] == "clue")]
    res = check_game(new) | {"synth": kept, "stuck": stuck}      # stuck: 한 번 고치고도 단서 문제가 남은 방
    return {"game": new.model_dump(), "result": res, **j.done(result=res)}


def build():
    b = StateGraph(State)
    for f in (plan, worker, gather, tester, review, synthesize):
        b.add_node(f.__name__, f)
    b.add_edge(START, "plan")
    b.add_conditional_edges("plan", to_workers, ["worker", "synthesize"])
    b.add_edge("worker", "gather")
    b.add_conditional_edges("gather", to_testers, ["tester", "review"])
    b.add_edge("tester", "review")
    b.add_conditional_edges("review", to_workers, ["worker", "synthesize"])
    b.add_edge("synthesize", END)
    return b.compile()


def run_team(prompt: str, maker=MAKER, player=PLAYER, on_event=lambda e: None) -> dict:
    t0, out = time.time(), None
    start = {"prompt": prompt[:200], "maker": maker, "player": player, "drafts": [], "tests": [], "reviews": [], "spans": [], "usage": []}
    for mode, x in build().stream(start, stream_mode=["custom", "values"]):
        if mode == "custom":
            on_event(x)
        else:
            out = x
    out["seconds"] = round(time.time() - t0, 1)
    out["total"] = {k: sum(u[k] for u in out["usage"]) for k in ("calls", "tokens_in", "tokens_out")}
    return out
