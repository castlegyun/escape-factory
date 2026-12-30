"""방탈출 게임의 규칙. 사람, AI 플레이어, 풀이 검사가 모두 이 규칙 하나를 쓴다. LLM 은 부르지 않는다."""
import re
from typing import Literal, Optional

from pydantic import BaseModel, Field


# ── 코디네이터가 정하는 것: 방들의 연결 ──────────────────────────────
class Item(BaseModel):
    id: str = Field(description="영어 소문자와 밑줄로 쓴 물건 id. 예: rusty_key")
    name: str = Field(description="화면에 보일 물건 이름")


class RoomPlan(BaseModel):
    id: str = Field(description="영어 소문자와 밑줄로 쓴 방 id")
    name: str = Field(description="화면에 보일 방 이름")
    brief: str = Field(description="워커에게 주는 제작 지시. 방의 분위기, 이야기에서 맡은 역할, 퍼즐의 소재")
    needs: list[str] = Field(description="이 방에 들어가려면 가지고 있어야 하는 물건 id. 처음부터 열려 있으면 빈 목록")
    gives: str = Field(description="이 방의 퍼즐을 풀면 얻는 물건 id 하나")
    locks: int = Field(description="이 방에 둘 자물쇠 수. 1~3")


class GamePlan(BaseModel):
    title: str
    story: str = Field(description="게임을 시작할 때 보여 줄 상황 설명 2~4문장")
    goal: str = Field(description="탈출 조건을 한 문장으로")
    items: list[Item]
    rooms: list[RoomPlan]
    exit_needs: list[str] = Field(description="탈출하려면 모두 가지고 있어야 하는 물건 id")
    ending: str = Field(description="탈출에 성공하면 보여 줄 글 2~3문장")


# ── 워커가 만드는 것: 방 하나의 내용 ────────────────────────────────
class Lock(BaseModel):
    kind: Literal["number", "word", "order"] = Field(description="number=숫자, word=낱말, order=보기를 순서대로 놓기")
    question: str = Field(description="자물쇠 앞에서 보이는 글. 이야기 속의 어떤 사실을 묻는지, 어떤 꼴로 넣는지(예: 시각 네 자리)")
    options: list[str] = Field(description="order 일 때만: 순서를 섞어 보여 줄 보기 3~6개. 아니면 빈 목록")
    clues: list[str] = Field(description="답을 알아내는 데 꼭 봐야 하는 물체 id. 같은 방의 물체만")
    how: str = Field(description="정답을 적기 전에 먼저 쓴다. 처음 보는 사람이 화면의 글만 읽고 답에 이르는 과정을 한 단계씩. 플레이어에게는 보이지 않는다")
    answer: list[str] = Field(description="how 의 마지막 단계에서 나온 답과 글자까지 같아야 한다. order 는 보기를 바른 순서로, number 와 word 는 정답 한 개만 든 목록")


class Thing(BaseModel):
    id: str = Field(description="방 안에서 겹치지 않는 영어 소문자 id")
    name: str = Field(description="화면에 보일 이름")
    look: str = Field(description="살펴보면 나오는 글. 잠겨 있으면 겉모습만 적는다")
    lock: Optional[Lock] = Field(description="잠겨 있으면 자물쇠, 아니면 null")
    inside: str = Field(description="잠금을 풀면 나오는 글. 잠겨 있지 않으면 빈 문자열")
    hidden_in: Optional[str] = Field(description="다른 물체를 열거나 살펴봐야 나타나면 그 물체 id, 처음부터 보이면 null")
    item: Optional[str] = Field(description="이 물체에서 얻는 물건 id. 없으면 null")


class Room(BaseModel):
    intro: str = Field(description="방에 들어서면 보이는 글 2~3문장")
    things: list[Thing]


class Game(BaseModel):
    plan: GamePlan
    rooms: dict[str, Room]


def norm(s: str) -> str:
    return re.sub(r"[\s\-_.,:·/]+", "", s).casefold()


def size(L: Lock) -> str:
    """몇 글자를 넣는지는 늘 보여 준다. "격리"와 "3번 구획 격리"처럼 뜻은 같고 글자만 다른 답에 막히지 않게 한다."""
    n = len(norm(L.answer[0])) if L.kind != "order" and L.answer else 0
    return f"\n({'숫자' if L.kind == 'number' else '글자'} {n}개)" if n else ""


# ── 플레이 ────────────────────────────────────────────────────────
class Play:
    """게임 한 판. view() 와 행동의 반환값에는 화면에 보여도 되는 것만 담는다."""

    def __init__(self, game: Game, only: str | None = None):
        """only 를 주면 그 방만 따로 연다(방 하나를 시험할 때). 들어갈 때 필요한 물건은 가진 것으로 친다."""
        self.g, self.only = game, only
        self.plans = {r.id: r for r in game.plan.rooms if only in (None, r.id)}
        self.names = {i.id: i.name for i in game.plan.items}
        self.have: list[str] = list(self.plans[only].needs) if only else []
        self.seen: set[tuple[str, str]] = set()      # 살펴본 물체
        self.opened: set[tuple[str, str]] = set()    # 잠금을 푼 물체
        self.wrong: list[tuple[str, str, str]] = []
        self.escaped = False

    def can_enter(self, rid: str) -> bool:
        return set(self.plans[rid].needs) <= set(self.have)

    def visible(self, rid: str) -> list[Thing]:
        if rid not in self.plans or rid not in self.g.rooms or not self.can_enter(rid):
            return []
        return [t for t in self.g.rooms[rid].things if t.hidden_in is None or self._done(rid, t.hidden_in)]

    def _done(self, rid: str, tid: str) -> bool:
        t = next((x for x in self.g.rooms[rid].things if x.id == tid), None)
        return bool(t) and (rid, tid) in (self.opened if t.lock else self.seen)

    def _find(self, rid, tid):
        return next((t for t in self.visible(rid) if t.id == tid), None)

    def _take(self, t: Thing) -> str:
        if t.item and t.item not in self.have:
            self.have.append(t.item)
            return f"\n[얻음] {self.names.get(t.item, t.item)}"
        return ""

    def look(self, rid: str, tid: str) -> str:
        t = self._find(rid, tid)
        if not t:
            return "그런 것은 보이지 않습니다."
        self.seen.add((rid, tid))
        if t.lock and (rid, tid) not in self.opened:
            opts = f"\n보기: {' / '.join(t.lock.options)}" if t.lock.options else ""
            return f"{t.look}\n[잠김] {t.lock.question}{opts}{size(t.lock)}"
        return (f"{t.look}\n{t.inside}" if t.lock else t.look) + self._take(t)

    def answer(self, rid: str, tid: str, given: list[str]) -> str:
        t = self._find(rid, tid)
        if not t or not t.lock:
            return "잠긴 것이 아닙니다."
        if (rid, tid) in self.opened:
            return "이미 열었습니다."
        if [norm(x) for x in given] != [norm(x) for x in t.lock.answer]:
            self.wrong.append((rid, tid, ", ".join(given)))
            return "맞지 않습니다."
        self.opened.add((rid, tid))
        return f"열렸습니다!\n{t.inside}" + self._take(t)

    def escape(self) -> str:
        if set(self.g.plan.exit_needs) <= set(self.have) and not self.only:
            self.escaped = True
            return self.g.plan.ending
        return "아직 나갈 수 없습니다."

    def cleared(self) -> bool:
        return self.escaped if not self.only else self.plans[self.only].gives in self.have

    def view(self) -> dict:
        rooms = []
        for rid, p in self.plans.items():
            ok = self.can_enter(rid) and rid in self.g.rooms
            rooms.append({"id": rid, "name": p.name, "open": ok,
                          "needs": [self.names.get(i, i) for i in p.needs if i not in self.have],
                          "intro": self.g.rooms[rid].intro if ok else "",
                          "things": [{"id": t.id, "name": t.name, "locked": bool(t.lock) and (rid, t.id) not in self.opened,
                                      "seen": (rid, t.id) in self.seen,
                                      "kind": t.lock.kind if t.lock and (rid, t.id) in self.seen else None,
                                      "options": t.lock.options if t.lock and (rid, t.id) in self.seen else [],
                                      "size": len(norm(t.lock.answer[0])) if t.lock and t.lock.kind != "order" and (rid, t.id) in self.seen else 0}
                                     for t in self.visible(rid)]})
        return {"title": self.g.plan.title, "goal": self.g.plan.goal, "rooms": rooms, "escaped": self.escaped,
                "have": [{"id": i, "name": self.names.get(i, i)} for i in self.have],
                "can_escape": not self.only and set(self.g.plan.exit_needs) <= set(self.have)}


# ── 풀이 검사 ─────────────────────────────────────────────────────
def solve(play: Play, use_answers=True) -> int:
    """더 할 것이 없을 때까지 진행한다. 물건을 잃거나 길이 닫히는 규칙이 없어 순서는 결과를 바꾸지 않는다.
    답은 필요한 단서를 모두 본 뒤에만 넣는다. 쓴 행동 수를 돌려준다."""
    steps, moved = 0, True
    while moved:
        moved = False
        for rid in play.plans:
            for t in play.visible(rid):
                k = (rid, t.id)
                if k not in play.seen:
                    play.look(*k); steps += 1; moved = True
                if use_answers and t.lock and k not in play.opened and all(_read(play, rid, c) for c in t.lock.clues):
                    if play.answer(*k, t.lock.answer).startswith("열렸"):
                        steps += 1; moved = True
    if play.cleared() is False and not play.only:
        play.escape()
        steps += play.escaped
    return steps


def _read(play, rid, cid):
    """단서를 봤나. 잠긴 물체는 열기 전에도 겉모습이 단서일 수 있어 살펴본 것으로 친다."""
    return (rid, cid) in play.seen


def check_plan(p: GamePlan, max_rooms=5) -> list[str]:
    """워커를 띄우기 전에 방의 연결만 검사한다."""
    e, ids, items = [], [r.id for r in p.rooms], [i.id for i in p.items]
    if not 1 <= len(ids) <= max_rooms:
        e.append(f"방은 1~{max_rooms}개여야 한다(지금 {len(ids)}개)")
    if len(set(ids)) != len(ids) or len(set(items)) != len(items):
        e.append("방이나 물건의 id 가 겹친다")
    gives = [r.gives for r in p.rooms]
    if len(set(gives)) != len(gives):
        e.append("두 방이 같은 물건을 준다")
    for i in {*gives, *p.exit_needs, *(n for r in p.rooms for n in r.needs)}:
        if i not in items:
            e.append(f"물건 목록에 없는 id 를 쓴다: {i}")
    if not p.exit_needs:
        e.append("탈출에 필요한 물건이 없다")
    have, left = set(), list(p.rooms)
    while (go := [r for r in left if set(r.needs) <= have]):
        have |= {r.gives for r in go}
        left = [r for r in left if r not in go]
    if left:
        e.append("들어갈 수 없는 방: " + ", ".join(f"{r.name}(필요: {', '.join(r.needs)})" for r in left))
    if miss := set(p.exit_needs) - set(gives):
        e.append(f"탈출에 필요한데 아무 방도 주지 않는 물건: {', '.join(sorted(miss))}")
    if bad := [r.name for r in p.rooms if not 1 <= r.locks <= 3]:
        e.append("자물쇠 수가 1~3이 아닌 방: " + ", ".join(bad))
    used = {n for r in p.rooms for n in r.needs} | set(p.exit_needs)
    if idle := [r.name for r in p.rooms if r.gives not in used]:
        e.append("풀지 않아도 탈출되는 방: " + ", ".join(idle))
    return e


def check_room(plan: GamePlan, rid: str, room: Room) -> list[str]:
    """방 하나를 따로 열어 검사한다."""
    e, by = [], {t.id: t for t in room.things}
    rp = next(r for r in plan.rooms if r.id == rid)
    if len(by) != len(room.things):
        e.append("물체 id 가 겹친다")
    if [t.item for t in room.things if t.item] != [rp.gives]:
        e.append(f"이 방은 {rp.gives} 하나만 줘야 한다")
    for t in room.things:
        if t.hidden_in and t.hidden_in not in by:
            e.append(f"{t.name}: 없는 물체에 숨겨져 있다({t.hidden_in})")
        if not t.lock:
            continue
        L, a = t.lock, t.lock.answer
        if L.kind == "order":
            if not 3 <= len(L.options) <= 6 or sorted(map(norm, L.options)) != sorted(map(norm, a)):
                e.append(f"{t.name}: 보기와 정답의 구성이 다르다")
            elif [*map(norm, L.options)] == [*map(norm, a)]:
                e.append(f"{t.name}: 보기가 이미 정답 순서로 놓여 있다")
        elif len(a) != 1:
            e.append(f"{t.name}: 정답은 하나여야 한다")
        elif L.kind == "number" and not re.fullmatch(r"\d{2,6}", norm(a[0])):
            e.append(f"{t.name}: 숫자 정답은 2~6자리여야 한다")
        elif L.kind == "word" and not 1 <= len(norm(a[0])) <= 10:
            e.append(f"{t.name}: 낱말 정답은 1~10자여야 한다")
        if not [c for c in L.clues if c != t.id]:
            e.append(f"{t.name}: 다른 물체에 단서가 없다")
        for c in L.clues:
            if c not in by:
                e.append(f"{t.name}: 없는 물체를 단서로 적었다({c})")
        if L.kind != "order" and len(a) == 1:      # 정답이 그대로 적혀 있으면 퍼즐이 아니다
            for o in room.things:
                shown = [o.look, o.lock.question if o.lock else "", o.inside if o.id != t.id else ""]
                if any(norm(a[0]) in norm(s) for s in shown) and len(norm(a[0])) > 1:
                    e.append(f"{t.name}: 정답이 '{o.name}'의 글에 그대로 적혀 있다")
    if (n := sum(bool(t.lock) for t in room.things)) != rp.locks:
        e.append(f"자물쇠는 {rp.locks}개여야 한다(지금 {n}개)")
    if e:
        return e
    g = Game(plan=plan, rooms={rid: room})
    p = Play(g, only=rid); solve(p, use_answers=False)
    if p.cleared():
        e.append("퍼즐을 풀지 않아도 물건을 얻는다")
    p = Play(g, only=rid); solve(p)
    if stuck := [t.name for t in room.things if t.lock and (rid, t.id) not in p.opened]:
        e.append("열 수 없는 자물쇠: " + ", ".join(stuck) + " (단서가 잠긴 곳 안에 있거나 서로 물려 있다)")
    if not p.cleared():
        e.append(f"끝까지 풀어도 {rp.gives} 를 얻지 못한다")
    return e


def check_game(g: Game) -> dict:
    """합친 게임을 시작부터 탈출까지 푼다."""
    errs = {"plan": check_plan(g.plan)}
    for r in g.plan.rooms:
        errs[r.id] = check_room(g.plan, r.id, g.rooms[r.id]) if r.id in g.rooms else ["방이 만들어지지 않았다"]
    p = Play(g)
    steps = solve(p)
    return {"escapable": p.escaped, "steps": steps, "errors": {k: v for k, v in errs.items() if v}}
