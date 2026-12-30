"""방탈출 게임의 규칙. 사람, AI 플레이어, 풀이 검사가 모두 이 규칙 하나를 쓴다. LLM 은 부르지 않는다."""
import calendar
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
    reveals: str = Field(description="이 방을 풀면 수첩에 적히는 사건의 조각. 누가 무엇을 했는지 구체적인 사실 한두 문장. 결론은 적지 않는다")
    scene: str = Field(description="빈 방의 배경 그림 설명. 영어 한 문장. 벽, 바닥, 창, 빛만 적고 물건은 적지 않는다")


class Final(BaseModel):
    question: str = Field(description="마지막 문 앞에서 묻는 것. 이 사건의 진실을 묻는 한 문장")
    options: list[str] = Field(description="고를 답 3~4개. 처음에는 모두 그럴듯해 보인다")
    why: str = Field(description="이 답이 맞는 근거가 되는 조각을 짚은 짧은 해설 한두 문장. 플레이어에게는 보이지 않는다")
    answer: str = Field(description="options 가운데 하나와 글자까지 같다")
    wrong_ending: str = Field(description="잘못 골랐을 때의 결말 1~2문장. 정답은 흘리지 않는다")


class GamePlan(BaseModel):
    pitches: list[str] = Field(description="서로 전혀 다른 줄거리 3개. 저마다 '처음에 믿게 되는 것 → 뒤집히는 진실 → 그때 드는 감정'을 한두 문장으로. 플레이어에게는 보이지 않는다")
    chosen: str = Field(description="셋 중 친구에게 꼭 말해 주고 싶은 것 하나와, 그 매력을 한 문장으로. 아래는 모두 이것을 따른다")
    title: str
    story: str = Field(description="게임을 시작할 때 보여 줄 상황 설명 2~4문장")
    goal: str = Field(description="탈출 조건을 한 문장으로")
    items: list[Item]
    rooms: list[RoomPlan]
    exit_needs: list[str] = Field(description="탈출하려면 모두 가지고 있어야 하는 물건 id")
    final: Optional[Final] = Field(description="방이 둘 이상이면 꼭 만든다. 방이 하나면 null")
    ending: str = Field(description="진실을 맞히고 탈출하면 보여 줄 글 2~3문장")


# ── 워커가 만드는 것: 방 하나의 내용 ────────────────────────────────
COLORS, SHAPES = ("빨강", "노랑", "초록", "파랑", "보라", "하양"), ("달", "별", "해", "물방울", "잎", "눈")
MARKS = {f"{c} {s}" for c in COLORS for s in SHAPES}


class Face(BaseModel):
    """물체에 그려진 것. 그림은 코드가 그리므로 틀리지 않는다."""
    kind: Literal["clock", "calendar", "marks"]
    value: list[str] = Field(description="clock=[\"03:10\"], calendar=[\"4\", \"17\"](월, 동그라미 친 날), marks=[\"빨강 달\", \"파랑 별\"](무늬 1~6개. 색은 "
                             + "/".join(COLORS) + ", 모양은 " + "/".join(SHAPES) + ")")


class Lock(BaseModel):
    kind: Literal["number", "word", "order", "marks"] = Field(description="number=숫자, word=낱말, order=보기를 순서대로 놓기, marks=무늬 다이얼을 돌려 맞추기")
    question: str = Field(description="자물쇠 앞에서 보이는 글. 이야기 속의 어떤 사실을 묻는지, 어떤 꼴로 넣는지(예: 시각 네 자리)")
    options: list[str] = Field(description="order: 순서를 섞어 보여 줄 보기 3~6개. marks: 다이얼에 있는 무늬 4~6개. 아니면 빈 목록")
    clues: list[str] = Field(description="답을 알아내는 데 꼭 봐야 하는 물체 id. 같은 방의 물체만")
    how: str = Field(description="완성된 퍼즐의 짧은 해설 한두 문장. 어느 물체의 어떤 내용이 답의 근거인지. 플레이어에게는 보이지 않는다")
    answer: list[str] = Field(description="how 에 적은 답과 글자까지 같아야 한다. order 는 보기를 바른 순서로, number 와 word 는 정답 한 개만 든 목록, marks 는 options 에 있는 무늬 3~4개를 차례대로")
    hints: list[str] = Field(description="막혔을 때 하나씩 보여 줄 힌트 3개. 1=어디를 다시 볼지, 2=무엇과 무엇을 견줄지, 3=푸는 방법. 정답은 적지 않는다")
    wrong: str = Field(description="틀린 답을 넣었을 때 이 자물쇠가 보이는 반응 한 문장. 소리나 움직임으로")


class Thing(BaseModel):
    id: str = Field(description="방 안에서 겹치지 않는 영어 소문자 id")
    name: str = Field(description="화면에 보일 이름")
    art: str = Field(description="그림으로 그릴 겉모습. 영어로 재료, 색, 눈에 띄는 작은 부분 2~4개. 글자나 숫자는 넣지 않는다")
    spot: Literal["wall", "floor"] = Field(description="wall=벽에 걸린 것, floor=바닥에 선 것. 작은 물건은 받침이나 탁자 위에 놓인 모습으로 그리고 floor 로 둔다")
    face: Optional[Face] = Field(description="눈으로 봐야 하는 단서(멈춘 시계, 표시된 달력, 무늬)가 있으면 적고, 없으면 null")
    look: str = Field(description="살펴보면 나오는 글 1~3문장. 잠겨 있으면 겉모습만 적는다. face 가 있으면 그 값을 글로 되풀이하지 않는다")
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


def same(a: str, b: str) -> bool:
    """마지막 질문의 답을 견준다. AI 가 보기의 따옴표나 마침표를 빼고 답해도 같은 답이다."""
    clean = lambda s: re.sub(r"[\"'“”‘’]", "", norm(s))
    return clean(a) == clean(b)


def drawn(f: Face | None) -> str:
    """그림 단서를 글로 옮긴 것. AI 플레이어는 사람이 그림에서 보는 것을 이 글로 본다."""
    if not f:
        return ""
    v = f.value
    if f.kind == "clock":
        return f"\n[그림] 시곗바늘이 {v[0]} 에 멈춰 있다"
    if f.kind == "calendar":
        return f"\n[그림] {v[0]}월 달력에서 {v[1]}일에 동그라미가 있다"
    return "\n[그림] 무늬가 왼쪽부터 " + ", ".join(v)


def check_face(f: Face) -> bool:
    if f.kind == "clock":
        return len(f.value) == 1 and bool(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", f.value[0]))
    if f.kind == "calendar":
        return len(f.value) == 2 and all(x.isdigit() for x in f.value) and 1 <= int(f.value[0]) <= 12 \
            and 1 <= int(f.value[1]) <= calendar.monthrange(2023, int(f.value[0]))[1]
    return 1 <= len(f.value) <= 6 and set(f.value) <= MARKS


def size(L: Lock) -> str:
    """몇 글자를 넣는지는 늘 보여 준다. "격리"와 "3번 구획 격리"처럼 뜻은 같고 글자만 다른 답에 막히지 않게 한다."""
    if L.kind == "marks":
        return f"\n(다이얼 {len(L.answer)}개)"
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
        self.hinted: dict[tuple[str, str], int] = {}
        self.escaped = False
        self.guesses: list[str] = []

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
            return f"{t.look}{drawn(t.face)}\n[잠김] {t.lock.question}{opts}{size(t.lock)}"
        return t.look + drawn(t.face) + (f"\n{t.inside}" if t.lock else "") + self._take(t)

    def answer(self, rid: str, tid: str, given: list[str]) -> str:
        t = self._find(rid, tid)
        if not t or not t.lock:
            return "잠긴 것이 아닙니다."
        if (rid, tid) in self.opened:
            return "이미 열었습니다."
        if t.lock.kind in ("number", "word"):       # AI 는 1117 을 1, 1, 1, 7 로 나눠 넣기도 한다. 이어 붙여 같으면 맞은 것이다
            given = ["".join(given)]
        if [norm(x) for x in given] != [norm(x) for x in t.lock.answer]:
            self.wrong.append((rid, tid, ", ".join(given)))
            return f"맞지 않습니다. {t.lock.wrong}"
        self.opened.add((rid, tid))
        return f"열렸습니다!\n{t.inside}" + self._take(t)

    def hint(self, rid: str, tid: str) -> str:
        t = self._find(rid, tid)
        if not t or not t.lock or (rid, tid) not in self.seen:
            return "먼저 잠긴 것을 살펴보세요."
        n = self.hinted[(rid, tid)] = min(self.hinted.get((rid, tid), 0) + 1, len(t.lock.hints))
        return "\n".join(t.lock.hints[:n])

    def notes(self) -> list[dict]:
        """수첩. 방을 풀 때마다 사건의 조각이 하나씩 적힌다."""
        return [{"room": p.name, "text": p.reveals} for p in self.g.plan.rooms if p.gives in self.have]

    def escape(self, choice: str = "") -> str:
        f = self.g.plan.final
        if self.only or not set(self.g.plan.exit_needs) <= set(self.have):
            return "아직 나갈 수 없습니다."
        if f and choice != f.answer:
            if choice in f.options:
                self.guesses.append(choice)
                return f.wrong_ending
            return "답을 골라 주세요."
        self.escaped = True
        return self.g.plan.ending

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
                                      "opened": (rid, t.id) in self.opened, "spot": t.spot,
                                      "face": t.face.model_dump() if t.face and (rid, t.id) in self.seen else None,
                                      "seen": (rid, t.id) in self.seen,
                                      "kind": t.lock.kind if t.lock and (rid, t.id) in self.seen else None,
                                      "options": t.lock.options if t.lock and (rid, t.id) in self.seen else [],
                                      "size": len(norm(t.lock.answer[0])) if t.lock and t.lock.kind in ("number", "word") and (rid, t.id) in self.seen
                                      else len(t.lock.answer) if t.lock and (rid, t.id) in self.seen else 0}
                                     for t in self.visible(rid)]})
        ready, f = not self.only and set(self.g.plan.exit_needs) <= set(self.have), self.g.plan.final
        return {"title": self.g.plan.title, "notes": self.notes(),
                "final": {"question": f.question, "options": f.options} if f and ready else None, "goal": self.g.plan.goal, "rooms": rooms, "escaped": self.escaped,
                "have": [{"id": i, "name": self.names.get(i, i)} for i in self.have],
                "can_escape": ready}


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
        play.escape(play.g.plan.final.answer if play.g.plan.final else "")
        steps += play.escaped
    return steps


def _read(play, rid, cid):
    """단서를 봤나. 잠긴 물체는 열기 전에도 겉모습이 단서일 수 있어 살펴본 것으로 친다."""
    return (rid, cid) in play.seen


LONG = {"look": 85, "inside": 70, "question": 40, "intro": 75, "reveals": 65, "story": 130, "ending": 120}      # 화면 글의 글자 수 한도


def too_long(*pairs) -> list[str]:
    """(어디, 종류, 글)을 받아 한도를 넘은 것을 알려 준다. 만드는 동안에만 검사한다. 사람이 길고 어렵다고 한 뒤에 넣었다."""
    return [f"{where}의 {k} 가 {len(text)}자다. {LONG[k]}자 안으로 줄여라. 단서는 남기고 꾸미는 말을 뺀다" for where, k, text in pairs if len(text or "") > LONG[k]]


def long_plan(p: GamePlan) -> list[str]:
    return too_long(("게임", "story", p.story), ("게임", "ending", p.ending), *((r.name, "reveals", r.reveals) for r in p.rooms))


def long_room(r: Room) -> list[str]:
    return too_long(("방", "intro", r.intro), *((t.name, k, v) for t in r.things for k, v in (("look", t.look), ("inside", t.inside), ("question", t.lock.question if t.lock else "")))) + [
        f"{t.name}: 열었을 때 나오는 글(inside)이 비어 있다" for t in r.things if t.lock and not (t.inside or "").strip()]


def check_plan(p: GamePlan, max_rooms=5, level="hard") -> list[str]:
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
    if level == "easy" and (bad := [r.name for r in p.rooms if r.locks != 1]):
        e.append("쉬움에서는 방마다 자물쇠가 하나여야 한다: " + ", ".join(bad))
    if len(ids) > 1 and not p.final:
        e.append("방이 둘 이상이면 마지막 질문(final)이 있어야 한다")
    if p.final and (not 3 <= len(p.final.options) <= 4 or p.final.options.count(p.final.answer) != 1 or len(set(p.final.options)) != len(p.final.options)):
        e.append("마지막 질문의 답은 서로 다른 보기 3~4개 가운데 하나여야 한다")
    used = {n for r in p.rooms for n in r.needs} | set(p.exit_needs)
    if idle := [r.name for r in p.rooms if r.gives not in used]:
        e.append("풀지 않아도 탈출되는 방: " + ", ".join(idle))
    return e


def check_room(plan: GamePlan, rid: str, room: Room, level="hard") -> list[str]:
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
        if t.face and not check_face(t.face):
            e.append(f"{t.name}: 그림 단서의 값이 형식에 맞지 않는다({t.face.value})")
            t.face = None
        if not t.lock:
            continue
        L, a = t.lock, t.lock.answer
        if len(L.hints) != 3:
            e.append(f"{t.name}: 힌트는 3개여야 한다")
        if L.kind == "marks":
            L.options.sort()        # 보기가 정답 순서로 놓여 있으면 추리하지 않고도 열린다. 늘 가나다순으로 놓는다
            if L.options[:len(a)] == a:
                L.options.reverse()
            if not (4 <= len(set(L.options)) == len(L.options) <= 6 and set(L.options) <= MARKS and 3 <= len(a) <= 4 and set(a) <= set(L.options)):
                e.append(f"{t.name}: 무늬 다이얼은 정해진 무늬 4~6개를 보기로 두고 그 가운데 3~4개를 정답으로 해야 한다")
            if any(o.face and o.face.kind == "marks" and o.face.value == a for o in room.things):
                e.append(f"{t.name}: 정답 무늬가 순서까지 그대로 그려져 있다. 순서나 무늬를 추리하게 나눠라")
        elif L.kind == "order":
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
        if L.kind in ("number", "word") and len(a) == 1:      # 정답이 그대로 적혀 있으면 퍼즐이 아니다
            for o in room.things:
                if o.hidden_in == t.id:     # 이 자물쇠를 열어야 나타나는 물체는 정답을 말해도 된다
                    continue
                shown = [o.look, drawn(o.face), *(o.lock.hints if o.lock else []), o.lock.question if o.lock else "", o.inside if o.id != t.id else ""]
                if any(norm(a[0]) in norm(s) for s in shown) and len(norm(a[0])) > 1:
                    e.append(f"{t.name}: 정답이 '{o.name}'의 글에 그대로 적혀 있다")
    walls = sum(t.spot == "wall" for t in room.things)
    if walls > 3 or len(room.things) - walls > 5:
        e.append(f"벽에는 3개, 바닥에는 5개까지만 놓을 수 있다(지금 벽 {walls}개, 바닥 {len(room.things) - walls}개)")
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
    if level == "easy":
        for t in room.things:
            if t.lock and (len(t.lock.clues) > 2 or t.lock.kind in ("order", "marks") and len(t.lock.answer) > 3):
                e.append(f"{t.name}: 쉬움에서는 단서가 되는 물체가 2개까지, 순서와 무늬는 3칸까지다")
    return e


def check_game(g: Game) -> dict:
    """합친 게임을 시작부터 탈출까지 푼다."""
    errs = {"plan": check_plan(g.plan)}
    for r in g.plan.rooms:
        errs[r.id] = check_room(g.plan, r.id, g.rooms[r.id]) if r.id in g.rooms else ["방이 만들어지지 않았다"]
    p = Play(g)
    steps = solve(p)
    return {"escapable": p.escaped, "steps": steps, "errors": {k: v for k, v in errs.items() if v}}
