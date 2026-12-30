"""에이전트 팀. 기획 → 워커(동시에) → 검사와 시험 플레이(동시에) → 점검 → 종합."""
import operator
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Annotated, Literal, TypedDict

from langgraph.config import get_config, get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send
from pydantic import BaseModel, Field

from game import LONG, Game, GamePlan, Room, check_game, check_plan, check_room, long_plan, long_room, same, too_long
from llm import MAKER, PLAYER, Meter, ask
from player import play_room

MAX_ROOMS = 5       # 방 하나에 워커 한 명
MAX_DRAFTS = 3      # 워커가 코드 검사를 보고 고쳐 내는 횟수
PLAYERS = 3         # 방 하나를 따로 풀어 보는 플레이어 수
PASS = 2            # 이만큼 풀면 통과
MAX_REDO = 1        # 같은 방을 다시 맡기는 횟수
MAX_CALLS = 120     # 게임 한 판에서 모델을 부르는 횟수 전부. 다섯 방 게임이 실제로 쓴 67번의 두 배에 조금 못 미친다

RULES = f"""[게임 규칙]
- 도트 그림으로 된 방을 옆에서 본 게임이다. 플레이어는 방 안의 물체를 눌러 살펴보고, 자물쇠를 풀고, 물건을 얻는다.
- 자물쇠는 number(숫자 2~6자리), word(낱말 10자 이하), order(섞인 보기 3~6개를 순서대로), marks(색 무늬 다이얼 3~4개) 네 가지다.
- art 에는 단서의 답이 될 그림(시곗바늘, 무늬, 개수)을 적지 않는다. 그런 것은 face 와 look 에만 둔다.
- 글로 된 단서 말고 눈으로 보는 단서(face)도 있다: 멈춘 시계, 동그라미 친 달력, 색 무늬.
- 자물쇠의 단서는 같은 방의 다른 물체에 둔다. 단서는 그 자물쇠를 열기 전에 볼 수 있어야 한다.
- 방을 하나 풀 때마다 수첩에 사건의 조각(reveals)이 적힌다. 마지막 문은 조각을 모두 모아야 답할 수 있는 질문(final)을 던진다.
- 물건을 합치거나 부수는 행동은 없다.
- 화면의 글(story, intro, look, question, wrong, inside, ending)은 주인공이 그 자리에서 하는 혼잣말이다. 아래 [말투]를 따른다. 글자 수 한도: look {LONG["look"]}, inside {LONG["inside"]}, question {LONG["question"]}, intro {LONG["intro"]}, reveals {LONG["reveals"]}, story {LONG["story"]}, ending {LONG["ending"]}."""

RULES += """
[말투]
- 주인공은 겁도 나지만 농담으로 넘기는 보통 사람이다. 처음 보는 사람도 한 번 읽으면 안다. 초등학생도 아는 낱말, 한 문장에 한 가지.
- story 만 읽고 세 가지를 알아야 한다: 여기가 어디인가, 왜 못 나가나, 무엇을 찾아야 하나. 이 셋만 짧게 말하고 바로 시작한다.
- 주인공은 이름 없이 그냥 "나"다. "졸업생 민재인 나는"처럼 자기소개를 하지 않는다.
- 이름이 나오는 사람은 게임 전체에서 한 명까지다. 그 밖의 사람은 "선생님", "옆집 아저씨"처럼 부르고, 꼭 필요할 때만 나온다. 이름이 여럿이면 읽는 사람 머리만 어지럽다. 물건의 주인을 일일이 이름으로 밝히지 않는다.
- 앞 문장과 뒤 문장이 이어진다. 멋을 낸 비유, 수수께끼 같은 말("별은 하늘 친구다"), 분위기만 잡는 문장은 쓰지 않는다. 줄이느라 뜻이 끊기면 안 된다.
- 단서가 되는 글은 다음에 볼 물건을 이름으로 가리킨다. 쪽지나 편지의 글은 작은따옴표로 옮기고, 주인공의 말은 큰따옴표로 쓴다.
- 단서가 아닌 물건은 주인공의 짧은 농담이나 추억으로 웃기거나 정들게 한다.
[말투 본보기. 말하는 방식만 배우고 이야기, 이름, 물건, 정답은 베끼지 않는다]
story: 할머니 집 다락방에 올라왔다. 쾅! 문이 닫히더니 손잡이가 툭 떨어졌다. “…나 갇힌 거야?” 열쇠는 할머니 서랍에 있다. 그런데 서랍도 잠겼다. “할머니, 너무해!”
look(단서 1, 앞치마): “할머니 앞치마다! 주머니에 쪽지가 있네.” ‘지우가 비 맞은 고양이를 데려왔다. 이름은 내 자장가에 나오는 간식으로 지었다.’ “아, 그 뚱냥이!”
look(단서 2, 자장가 악보): “할머니가 지은 자장가다. 가사가 왜 다 먹는 얘기야?” ‘겨울이면 지우가 찾는 간식, 꾹 눌러 구워 속에는 꿀설탕.’
look(단서 아님, 의자): “여기 앉아서 노래 불러 주셨는데. 맨날 할머니가 먼저 주무셨지.”
question: “쪽지가 붙어 있어. ‘우리 집 고양이 이름은?’” (정답 호떡)
wrong: “어, 아니네. 걔 이름이 뭐였더라?”
inside: “열렸다! 열쇠다! …어? 밑에 사진도 있네.”
ending: 문을 열고 나왔다. 비싼 보물이 들어 있을 줄 알았는데, 할머니의 보물은 나랑 호떡이였다. “…호떡 사 먹으러 가야겠다.”"""

PLAN_PROMPT = f"""너는 방탈출 게임 제작팀의 코디네이터다. 한 문장을 받아 "한 판 더 하고 싶은" 게임의 뼈대를 짠다. 방마다 워커 한 명이 따로 만든다.
{RULES}
[이야기]
- pitches 에 줄거리 셋을 먼저 쓴다. 첫째로 떠오르는 뻔한 것(범인이 녹음을 이용해 가뒀다, 관리자가 비리를 숨겼다)은 버린다. 셋은 느낌이 달라야 한다. 예: 뭉클한 것, 오싹한 것, 어처구니없이 웃긴 것.
- 처음에 누구나 믿을 만한 설명이 있고, 진실은 그것을 뒤집는다. 범인 찾기보다 "왜 그랬나", "여기는 사실 무엇이었나", "나는 누구였나"처럼 알고 나면 앞의 물건이 모두 다르게 보이는 진실이 좋다. 무서워 보이던 일이 알고 보니 누군가를 위한 것이었다거나, 그 반대다.
- 이야기의 중심은 "나"와 다른 한 명(사람이나 동물)이다. 그 한 명에게 별난 버릇과 아끼는 물건이 있고, 나에게 바라는 것이 있다. 읽는 사람이 좋아하게 만든다.
- 서류, 서명, 점검표, 출입 기록, 접수증, 시스템 로그로 이야기하지 않는다. 음식, 옷, 장난감, 편지, 낙서, 노래, 사진, 선물처럼 손때 묻은 것으로 이야기한다.
- story 는 플레이어가 왜 지금 여기 갇혔는지로 시작한다. 첫 문장에서 궁금해져야 한다. 진실은 흘리지 않는다.
- reveals 는 방마다 다른 사실 하나다. 조각 하나만 보면 틀린 답이 더 그럴듯하고, 모두 모으면 final 의 답이 하나만 남아야 한다. 조각에 결론을 적지 않는다. options 는 길이와 말투를 비슷하게 맞춘다.
- ending 은 진실이 드러난 뒤의 장면이다. 여운이나 웃음이 남게 한다.
[구조]
- 문장이 말하는 크기에 맞춰 방을 1~{MAX_ROOMS}개로 나눈다. 물건 하나나 아주 작은 공간이면 방 하나, 자물쇠 하나로 끝낸다. 문장에 방의 개수나 이름이 있으면 그대로 따른다.
- 마지막 문에서 거꾸로 정한다. 탈출에 필요한 물건 → 그 물건을 주는 방 → 그 방에 들어갈 때 필요한 물건.
- 방 하나를 풀면 물건 하나를 얻는다. 모든 방은 탈출에 필요해야 한다. 방이 셋 이상이면 동시에 풀 수 있는 방을 둔다. 처음 방은 쉽게, 뒤로 갈수록 어렵게 한다.
- 방마다 brief 에 세 줄을 꼭 적는다. ① 풀기 전에는 무엇으로 보이는가 ② 어떤 두 흔적을 견주면 무엇을 알아내는가 ③ 열고 나면 그 물건이 왜 다시 보이는가. 이 셋이 이어지는 소재를 고른다. 예: 노래 가사의 빈 낱말이 앞치마임을 알아내고, 열어 보니 비 오던 날 그 앞치마로 고양이를 덮어 준 사진이 나온다.
- 워커는 서로의 방을 보지 못한다. brief 에 방의 분위기, 이 방의 주인과 그 사람이 여기서 한 일, 자물쇠가 묻는 이야기 속 사실, 쓸 자물쇠 종류를 적는다. 방마다 자물쇠 종류와 추리하는 방법이 겹치지 않게 하고, 게임 전체에서 눈으로 보는 단서를 적어도 하나, 방이 셋 이상이면 marks 자물쇠를 하나 쓰게 한다. 정답은 정하지 않는다."""

WORKER_PROMPT = f"""너는 방탈출 게임 제작팀의 워커다. 맡은 방 하나만 만든다.
{RULES}
[퍼즐]
- 자물쇠는 이야기 속 사실 하나를 묻는다(그가 마지막으로 나간 시각, 밤마다 불을 끈 순서, 고양이에게 붙여 준 이름). 플레이어는 그 자리에 있을 법한 물건(일기, 영수증, 멈춘 시계, 사진 뒷면, 녹음)을 견줘 그 사실을 추리한다.
- question 은 인물이 실제로 궁금해할 사건 하나와 넣는 꼴만 묻는다. question 에도 풀이 절차를 쓰지 않는다. 서로 다른 물건에서 숫자를 떼어 이어 붙이는 암호("시 두 자리와 날짜 두 자리를 차례로")는 만들지 않는다.
- 푸는 법을 알려 주는 안내문을 두지 않는다. "첫 글자만 이어 붙일 것", "모두 더한 값이 암호", "이 순서대로 읽을 것" 같은 글은 숙제지 방탈출이 아니다. 물건이 스스로 말하게 한다.
- 물건 하나만 읽어서는 답이 안 나오고, 두 개 이상을 견주면 "아" 하고 풀려야 한다. 평범해 보이던 것이 다른 물건을 본 뒤에 뜻이 바뀌면 가장 좋다. how 를 쓴 뒤 단서를 하나씩 가려 본다. 하나를 가려도 답이 정해지면 고친다. 한 물건은 그럴듯한 후보를 둘 이상 남기고, 다른 물건이 인물의 버릇이나 사건의 흔적으로 하나만 남기게 한다.
- 단서에서 정답까지 가는 길이 하나뿐이어야 한다. 읽는 순서, 세는 방법, 어느 글자를 쓰는지가 화면에 보이는 것만으로 정해져야 한다.
- 화면에 없는 지식이나 짐작이 필요하면 안 된다. how 에 적은 풀이의 근거는 모두 look, face, question, inside 에 있어야 한다.
- 정답을 그대로 적지 않는다. 긴 계산은 시키지 않는다. 자물쇠 하나를 2~3분 안에 풀 수 있어야 한다.
- marks 와 order 는 순서를 알려 주는 흔적과, 누가 어느 것인지 알려 주는 흔적을 서로 다른 물체에 둔다. marks 의 보기에는 색이 같거나 모양이 같은 것을 섞어 한쪽만 봐서는 못 풀게 한다.
- 무늬를 단서로 쓰면 무늬 하나하나가 누구 것인지, 무엇의 것인지 look 이나 같은 물체의 글에 이름으로 적는다("해바라기 화분에는 별"). 놓인 자리나 색만으로 짐작하게 하지 않는다.
- marks 자물쇠는 무늬의 순서를 추리하게 한다. 예: 화분마다 자기 무늬가 있고, 물을 준 순서대로 무늬를 맞춘다.
[좋은 퍼즐의 모양. 방식만 배우고 그대로 베끼지 않는다]
- 뜻이 바뀐다: 식탁에 수저가 네 벌인데 의자 하나만 먼지가 두껍다. 생일 케이크의 이름과 견주면, 아무도 앉지 않은 자리가 누구 것인지 알게 된다.
- 버릇으로 맞춘다: 할머니는 자기 전에 늘 창문, 난로, 등불을 차례로 살폈다. 고양이가 그 뒤를 따라다닌 이야기가 쪽지에 있다. 그 순서대로 놓는다.
- 그림에서 본다: 아이가 그린 그림에 화분마다 다른 무늬가 있다. 쪽지에는 "해바라기 먼저, 다음은 튤립, 선인장은 맨 나중에 물을 준다"고 적혔다. 무늬를 그 순서로 맞춘다.
- 순서나 무늬는 물건, 음식, 동물, 장소로 만든다. 여러 사람의 이름을 짝짓거나 줄 세우는 퍼즐은 만들지 않는다.
- 단서에서 답까지 억지 연상을 시키지 않는다. "노란 수건을 두른 사람의 별명은 병아리"처럼 사람마다 다르게 떠올릴 답은 안 된다. 적힌 특징을 읽으면 누구나 같은 것을 떠올려야 한다.
- 그림으로 세어 넣는 숫자, 물건으로 알아내는 이름은 좋다. 시각표를 시간순으로 늘어놓기, 용어의 이름 맞히기, 적힌 숫자를 더하기는 재미없으니 쓰지 않는다.
[물체]
- 물체는 5~7개. wall 은 2~3개, floor 는 5개까지. 물체는 따로 떼어 그릴 수 있는 물건이어야 한다(발자국, 얼룩, 그림자, 방 풍경은 안 된다). 단서가 아닌 물체는 한두 개만 두고, 단서로 착각할 숫자나 순서를 넣지 않는다. 대신 웃기거나 오싹한 한마디로 이야기를 보탠다.
- look 은 물건 설명서가 아니라 주인공이 물건을 보고 하는 말이다.
- 잠금을 풀면 inside 에서 이야기가 한 걸음 나아간다. "수첩에 적힌다" 같은 게임 설명은 쓰지 않는다. 숨어 있다가 나타나는 물체(hidden_in)를 하나 두면 좋다.
- 자물쇠가 여러 개면 앞에서 연 곳에서 다음 단서가 나오게 잇는다. 마지막 자물쇠가 약속한 물건을 준다."""


LEVEL = {
"easy": """
[난이도: 쉬움. 위의 지침과 부딪치면 이쪽을 따른다]
- 방탈출을 거의 안 해 본 사람이 방 하나를 1~2분에 힌트 없이 푼다. 막혀서 멈추는 것보다 술술 풀리며 이야기가 이어지는 것이 낫다.
- 방마다 자물쇠는 하나, 단서가 되는 물체는 두 개까지다. order 와 marks 의 답은 3칸이다. 뒤로 가도 어려워지지 않는다.
- 두 단서를 다 본 사람은 바로 "아, 이거네" 해야 한다. 생각을 한 번만 건너뛰게 한다. 둘을 잇는 말(같은 이름, 같은 색, 같은 물건)이 두 물체에 똑같이 나온다.
- 중요한 사실은 look 의 한 문장에 또렷하게 적는다. 돌려 말하거나 비유로 감추지 않는다. 틀린 답으로 끄는 단서는 두지 않는다.
- question 은 무엇을 넣어야 하는지 헷갈리지 않게 묻는다. word 의 답은 누구나 아는 두세 글자 낱말이고, 다르게 부를 만한 이름이 없어야 한다.
- 첫 힌트는 살펴볼 물체 두 개의 이름을 바로 알려 준다.""",
"hard": """
[난이도: 어려움]
- 방탈출을 많이 해 본 사람이 방 하나를 5분쯤 고민한다. 단서를 셋까지 견주게 해도 좋다.""",
}


class Pick(BaseModel):
    reason: str = Field(description="근거가 된 조각을 한 문장으로")
    choice: str = Field(description="보기 가운데 하나를 글자 그대로")


def pick_truth(p: GamePlan, name: str, m: Meter) -> list[dict]:
    """정답을 모르는 플레이어들에게 조각만 주고 마지막 질문을 풀게 한다."""
    q = (f"{p.story}\n\n[수첩]\n" + "\n".join(f"- {r.name}: {r.reveals}" for r in p.rooms)
         + f"\n\n[질문] {p.final.question}\n[보기] " + " / ".join(p.final.options))
    with ThreadPoolExecutor(PLAYERS) as ex:
        return [x.model_dump() for x in ex.map(lambda _: ask(name, "방탈출 게임의 마지막 문 앞이다. 수첩의 조각만 보고 답을 고른다.",
                                                             [{"role": "user", "content": q}], Pick, m), range(PLAYERS))]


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
    level: str                                  # easy=사람이 하는 게임, hard=AI 끼리 견주는 실험
    maker: str
    player: str
    plan: dict
    picks: list                                 # 마지막 질문을 미리 풀어 본 기록
    todo: list                                  # 이번에 워커를 보낼 일 {"room", "fix", "old"}
    drafts: Annotated[list, operator.add]       # 워커가 낸 방. 다시 맡긴 것도 이어 붙여 둘 다 남긴다
    tests: Annotated[list, operator.add]        # 방마다 플레이어들의 기록
    reviews: Annotated[list, operator.add]
    spans: Annotated[list, operator.add]        # 누가 언제 시작해 언제 끝났나
    usage: Annotated[list, operator.add]
    art_dir: str                                # 그림을 둘 폴더. 비어 있으면 그리지 않는다(비교 실험)
    arts: Annotated[list, operator.add]
    game: dict
    result: dict


class Job:
    """노드 하나가 한 일의 시작, 끝, 호출 수를 남기고 화면에 알린다."""

    def __init__(self, who, room=None, turn=1):
        self.m, self.w = Meter(get_config()["configurable"]["run"]), get_stream_writer()      # 노드마다 세고, 한 판 전체로도 센다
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


class PlanFailed(RuntimeError):
    """뼈대를 끝내 정하지 못했다. 비교할 때 이것도 실패로 세도록 쓴 호출 수를 함께 넘긴다."""
    def __init__(self, why, usage):
        super().__init__("방의 연결을 정하지 못했습니다: " + why)
        self.why, self.usage = why, usage


def plan(s: State):
    j = Job("기획")
    msgs, picks = [{"role": "user", "content": s["prompt"]}], []
    for _ in range(MAX_DRAFTS):
        p = ask(s["maker"], PLAN_PROMPT + LEVEL[s["level"]], msgs, GamePlan, j.m)
        errs = check_plan(p, MAX_ROOMS, s["level"]) + long_plan(p)
        if p.final and not errs:       # 워커를 부르기 전에 마지막 질문부터 풀어 본다
            got = pick_truth(p, s["player"], j.m)
            picks.append({"answer": p.final.answer, "picks": got})
            if sum(same(g["choice"], p.final.answer) for g in got) < PASS:
                errs = ["조각만 보고는 마지막 질문의 답을 고르지 못했다. 조각에 빠진 사실을 더해 답이 하나만 남게 하라. 시험한 사람들의 답: "
                        + " / ".join(f"{g['choice']}({g['reason']})" for g in got)]
        if not errs:
            break
        msgs += [{"role": "assistant", "content": p.model_dump_json()},
                 {"role": "user", "content": "코드 검사에서 걸렸다. 고쳐서 전체를 다시 내라.\n- " + "\n- ".join(errs)}]
    else:
        raise PlanFailed("; ".join(errs), j.m.dict())
    return {"plan": p.model_dump(), "todo": [{"room": r.id, "fix": "", "old": None, "turn": 1} for r in p.rooms],
            "picks": picks, **j.done(plan=p.model_dump(), picks=picks)}


def to_workers(s: State):
    if not s["todo"]:
        return "synthesize"
    return [Send("worker", {"plan": s["plan"], "level": s["level"], "maker": s["maker"], "job": t}) for t in s["todo"]]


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
             f"[방을 풀면 수첩에 적히는 조각] {r.reveals}\n"
             f"[다른 워커가 맡은 방] {'; '.join(f'{x.name}: {x.brief[:80]}' for x in p.rooms if x.id != r.id) or '없음'}")
    msgs = [{"role": "user", "content": order}]
    if t["old"]:
        msgs += [{"role": "assistant", "content": Room.model_validate(t["old"]).model_dump_json()},
                 {"role": "user", "content": "시험해 보니 문제가 있다. 지시한 곳만 고치고 나머지는 그대로 두어 전체를 다시 내라.\n" + t["fix"]}]
    room, errs, history = None, ["만들지 못했다"], []
    for _ in range(MAX_DRAFTS):
        room = ask(s["maker"], WORKER_PROMPT + LEVEL[s["level"]], msgs, Room, j.m)
        errs = check_room(p, r.id, room, s["level"]) + long_room(room)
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
        runs = list(ex.map(lambda i: play_room(g, s["room"], s["player"], j.m, lambda e: j.w({"type": "act", "room": s["room"], "player": i, **e})), range(PLAYERS)))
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
            tried = [{(w["thing"], w["value"]) for w in r["wrong"]} for r in last[rid]["runs"]]
            same = [w for w in set().union(*tried) if sum(w in x for x in tried) >= PASS]
            if same and n["cause"] == "player":     # 여럿이 같은 오답을 냈으면 실수가 아니라 단서가 그렇게 읽히는 것이다
                n |= {"cause": "clue", "by": "code", "reason": f"{PLAYERS}명 가운데 여럿이 같은 오답({same[0][1]})을 냈다. " + n["reason"],
                      "fix": f"여러 플레이어가 {same[0][1]} 을 답으로 읽었다. 그렇게 읽히는 단서를 고쳐 원래 정답만 남게 하라. 정답은 그대로 둔다."}
        n["redo"] = n["cause"] == "clue" and t["turn"] <= MAX_REDO
        notes.append(n)
        if n["redo"]:
            todo.append({"room": rid, "fix": n["fix"], "old": d["content"], "turn": t["turn"] + 1})
    return {"todo": todo, "reviews": notes, **j.done(reviews=notes)}


POLISH_PROMPT = """너는 방탈출 게임 제작팀의 코디네이터다. 따로 만든 방들을 한 이야기로 묶는다.
- 시작하는 글, 방에 들어서는 글, 끝나는 글만 다시 쓴다. 방에서 방으로 이야기가 이어지게 한다.
- 물체의 글과 퍼즐은 고칠 수 없다. 자물쇠의 정답, 푸는 방법, 마지막 질문의 답을 흘리지 않는다(끝나는 글은 답을 밝혀도 된다). 지금 글의 주인공 혼잣말 말투를 그대로 지키고, 여기가 어디인지, 왜 못 나가는지, 무엇을 찾는지가 story 에 남게 한다. 쉬운 낱말로 쓴다(story 130자, ending 120자, intro 하나에 75자까지). 방에 없는 물체를 있다고 쓰지 않는다."""


def artist(s: dict):
    """방 하나의 도트 그림을 그린다. 실패해도 게임은 이름표로 할 수 있어 멈추지 않는다."""
    j = Job("그림", s["plan_room"]["id"])
    try:
        from art import draw_room
        r = draw_room(s["plan_room"], s["content"], Path(s["art_dir"]) / s["plan_room"]["id"])
    except Exception as e:
        r = {"images": 0, "image_tokens": 0, "missing": ["모두"], "error": type(e).__name__}
    return {"arts": [{"room": s["plan_room"]["id"], **r}], **j.done(art=r)}


def after_review(s: State):
    if s["todo"]:
        return to_workers(s)
    now = latest(s)
    return ["synthesize", *(Send("artist", {"plan_room": r, "content": now[r["id"]]["content"], "art_dir": s["art_dir"]})
                            for r in s["plan"]["rooms"] if s["art_dir"])]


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
    answers = [a for r in g.rooms.values() for t in r.things if t.lock and t.lock.kind in ("number", "word") for a in t.lock.answer if len(a) > 1]
    text = p.story + p.ending + "".join(p.intros)
    if any(a in text for a in answers) or check_game(new) != before:      # 묶다가 정답을 흘리거나 게임이 바뀌면 묶기 전 글로 되돌린다
        new, kept = g, "정답이 새어 묶기 전 글로 되돌림"
    elif too_long(("", "story", p.story), ("", "ending", p.ending), *(("", "intro", t) for t in p.intros)):
        new, kept = g, "글이 길어져 묶기 전 글로 되돌림"
    last = {t["room"]: t for t in s["tests"]}
    stuck = [i for i in (r.id for r in g.plan.rooms) if i not in last or last[i]["turn"] != latest(s)[i]["turn"]
             or (last[i]["solved"] < PASS and [n for n in s["reviews"] if n["room"] == i][-1]["cause"] == "clue")]
    res = check_game(new) | {"synth": kept, "stuck": stuck}      # stuck: 한 번 고치고도 단서 문제가 남은 방
    return {"game": new.model_dump(), "result": res, **j.done(result=res)}


def build():
    b = StateGraph(State)
    for f in (plan, worker, gather, tester, review, artist, synthesize):
        b.add_node(f.__name__, f)
    b.add_edge(START, "plan")
    b.add_conditional_edges("plan", to_workers, ["worker", "synthesize"])
    b.add_edge("worker", "gather")
    b.add_conditional_edges("gather", to_testers, ["tester", "review"])
    b.add_edge("tester", "review")
    b.add_conditional_edges("review", after_review, ["worker", "artist", "synthesize"])
    b.add_edge("artist", END)
    b.add_edge("synthesize", END)
    return b.compile()


def run_team(prompt: str, maker=MAKER, player=PLAYER, on_event=lambda e: None, art_dir="", level="easy", max_calls=MAX_CALLS) -> dict:
    t0, out = time.time(), None
    start = {"prompt": prompt[:200], "level": level, "maker": maker, "player": player, "art_dir": str(art_dir), "arts": [], "drafts": [], "tests": [], "reviews": [], "spans": [], "usage": []}
    for mode, x in build().stream(start, {"configurable": {"run": Meter(limit=max_calls)}}, stream_mode=["custom", "values"]):
        if mode == "custom":
            on_event(x)
        else:
            out = x
    out["seconds"] = round(time.time() - t0, 1)
    out["total"] = {k: sum(u[k] for u in out["usage"]) for k in ("calls", "tokens_in", "tokens_out")}
    return out
