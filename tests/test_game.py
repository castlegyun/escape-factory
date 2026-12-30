"""멀쩡한 게임은 통과하고, 일부러 망가뜨린 게임은 걸리는지 본다."""
import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from game import Game, Play, check_game, solve  # noqa: E402


def T(id, look="평범하다", lock=None, inside="", hidden_in=None, item=None):
    return dict(id=id, name=id, art="a box", spot="floor", face=None, look=look, lock=lock, inside=inside, hidden_in=hidden_in, item=item)


def L(kind="number", answer=("314",), clues=("note",), options=()):
    return dict(kind=kind, question="무엇을 넣을까", options=list(options), answer=list(answer), clues=list(clues), how="풀이", hints=["하나", "둘", "셋"], wrong="덜컥거린다")


BASE = dict(
    plan=dict(pitches=[], chosen="", title="t", story="s", goal="g", ending="끝",
              final=dict(question="누가 했나", options=["고양이", "강아지", "까치"], why="비밀", answer="까치", wrong_ending="문이 다시 잠긴다"),
              items=[dict(id="key", name="열쇠"), dict(id="card", name="카드")],
              rooms=[dict(id="a", name="가", brief="b", needs=[], gives="key", locks=1, reveals="고양이는 자고 있었다", scene="s"),
                     dict(id="b", name="나", brief="b", needs=["key"], gives="card", locks=1, reveals="강아지는 산책 중이었다", scene="s")],
              exit_needs=["card"]),
    rooms=dict(
        a=dict(intro="i", things=[T("note", "사과 셋, 배 하나, 감 넷"), T("box", lock=L(), inside="열쇠가 있다", item="key")]),
        b=dict(intro="i", things=[T("note", "봄 다음에 여름, 그다음 가을"),
                                  T("safe", lock=L("order", ("봄", "여름", "가을"), options=("가을", "봄", "여름")), item="card")])))


def make(f=None):
    d = copy.deepcopy(BASE)
    if f:
        f(d)
    return Game.model_validate(d)


def thing(d, r, i):
    return next(t for t in d["rooms"][r]["things"] if t["id"] == i)


def test_good():
    r = check_game(make())
    assert r["escapable"] and r["errors"] == {} and r["steps"] == 7


BROKEN = {
    "서로의 열쇠를 요구": (lambda d: d["plan"]["rooms"][0].update(needs=["card"]), "plan", "들어갈 수 없는 방"),
    "주지 않는 물건으로 탈출": (lambda d: d["plan"].update(exit_needs=["card", "gem"]), "plan", "gem"),
    "안 풀어도 되는 방": (lambda d: d["plan"].update(exit_needs=["key"]), "plan", "풀지 않아도"),
    "단서가 잠긴 상자 안": (lambda d: thing(d, "a", "note").update(hidden_in="box"), "a", "열 수 없는 자물쇠"),
    "없는 단서": (lambda d: thing(d, "a", "box")["lock"].update(clues=["ghost"]), "a", "ghost"),
    "단서가 자기뿐": (lambda d: thing(d, "a", "box")["lock"].update(clues=["box"]), "a", "단서가 없다"),
    "정답이 적혀 있음": (lambda d: thing(d, "a", "note").update(look="비밀번호는 3-1-4"), "a", "그대로"),
    "약속한 물건을 안 줌": (lambda d: thing(d, "a", "box").update(item=None), "a", "key"),
    "퍼즐 없이 얻음": (lambda d: (thing(d, "a", "box").update(item=None), thing(d, "a", "note").update(item="key")), "a", "풀지 않아도"),
    "보기가 정답 순서": (lambda d: thing(d, "b", "safe")["lock"].update(options=["봄", "여름", "가을"]), "b", "이미 정답"),
    "보기에 없는 정답": (lambda d: thing(d, "b", "safe")["lock"].update(options=["봄", "여름", "겨울"]), "b", "구성"),
    "자물쇠 수가 약속과 다름": (lambda d: d["plan"]["rooms"][0].update(locks=2), "a", "2개여야"),
    "마지막 질문이 없음": (lambda d: d["plan"].update(final=None), "plan", "마지막 질문"),
    "마지막 답이 보기에 없음": (lambda d: d["plan"]["final"].update(answer="참새"), "plan", "보기 3~4개"),
    "없는 시각을 그림": (lambda d: thing(d, "a", "note").update(face=dict(kind="clock", value=["25:10"])), "a", "형식"),
    "시계에 정답이 그대로": (lambda d: (thing(d, "a", "note").update(face=dict(kind="clock", value=["03:14"])), thing(d, "a", "box")["lock"].update(answer=["0314"])), "a", "그대로"),
    "힌트에 정답": (lambda d: thing(d, "a", "box")["lock"].update(hints=["하나", "둘", "답은 314"]), "a", "그대로"),
    "무늬가 순서까지 그대로": (lambda d: (thing(d, "b", "note").update(face=dict(kind="marks", value=["빨강 달", "파랑 별", "노랑 해"])),
                      thing(d, "b", "safe").update(lock=L("marks", ("빨강 달", "파랑 별", "노랑 해"), options=("노랑 해", "빨강 달", "파랑 별", "초록 잎")))), "b", "순서까지"),
    "방이 빠짐": (lambda d: d["rooms"].pop("b"), "b", "만들어지지"),
}


@pytest.mark.parametrize("name", BROKEN)
def test_broken(name):
    f, where, word = BROKEN[name]
    r = check_game(make(f))
    assert any(word in m for m in r["errors"].get(where, [])), r


def test_view_hides_secrets():
    """화면에 정답, 풀이, 안에 든 글, 숨은 물체가 새지 않는다."""
    p = Play(make(lambda d: d["rooms"]["a"]["things"].append(T("secret", hidden_in="box"))))
    out = str(p.view()) + p.look("a", "box") + p.look("a", "secret")
    assert "314" not in out and "풀이" not in out and "열쇠가 있다" not in out and "'secret'" not in out


def test_answer_size_is_shown():
    p = Play(make())
    assert "숫자 3개" in p.look("a", "box") and p.view()["rooms"][0]["things"][1]["size"] == 3


def test_wrong_then_right_and_locked_room():
    p = Play(make())
    assert "보이지" in p.look("b", "note")
    assert p.answer("a", "box", ["999"]) == "맞지 않습니다. 덜컥거린다" and p.wrong
    assert "열쇠" in p.answer("a", "box", ["3 1 4"])
    assert not p.escaped and "아직" in p.escape()
    solve(p)
    assert p.escaped


def test_marks_options_never_show_the_answer():
    def f(d):
        thing(d, "b", "safe")["lock"] = L("marks", ("노랑 해", "빨강 달", "초록 잎"), options=("노랑 해", "빨강 달", "초록 잎", "파랑 별"))
    g = make(f)
    assert check_game(g)["errors"] == {}
    k = g.rooms["b"].things[1].lock
    assert k.options[:3] != k.answer and len(k.options) == 4


def test_marks_lock_and_picture():
    def f(d):
        thing(d, "b", "note")["face"] = dict(kind="marks", value=["노랑 해", "빨강 달", "파랑 별"])
        thing(d, "b", "safe")["lock"] = L("marks", ("빨강 달", "파랑 별", "노랑 해"), options=("노랑 해", "빨강 달", "파랑 별", "초록 잎"))
    g = make(f)
    assert check_game(g)["errors"] == {}
    p = Play(g); p.answer("a", "box", ["314"])
    assert "노랑 해, 빨강 달" in p.look("b", "note") and "다이얼 3개" in p.look("b", "safe")


def test_notebook_final_and_hints():
    p = Play(make())
    assert p.notes() == [] and p.view()["final"] is None
    p.look("a", "box")
    assert p.hint("a", "box") == "하나" and p.hint("a", "box") == "하나\n둘"
    p.look("a", "note"); p.answer("a", "box", ["314"]); p.answer("b", "safe", ["봄", "여름", "가을"])
    assert len(p.notes()) == 2 and p.view()["final"]["options"] and "비밀" not in str(p.view())
    assert p.escape("고양이") == "문이 다시 잠긴다" and not p.escaped
    assert p.escape("까치") == "끝" and p.escaped


def test_long_text_is_reported():
    from game import LONG, long_room
    g = make(lambda d: None)
    r = next(iter(g.rooms.values()))
    r.things[0].look = "가" * (LONG["look"] + 1)
    assert any("자 안으로" in x for x in long_room(r))


def test_empty_inside_is_reported():
    from game import long_room
    r = next(r for r in make(lambda d: None).rooms.values() if any(t.lock for t in r.things))
    next(t for t in r.things if t.lock).inside = ""
    assert any("비어 있다" in x for x in long_room(r))


def test_same_ignores_quotes():
    from game import same
    assert same("내 탈출 훈련을 하려고", "“내 탈출 훈련을 하려고”") and not same("보물을 숨기려고", "나를 벌주려고")


def test_call_limit_holds_when_called_at_once():
    from concurrent.futures import ThreadPoolExecutor
    from llm import CallLimit, Meter
    run = Meter(limit=20)

    def one(_):
        try:
            Meter(run).on_chat_model_start(metadata={"ls_provider": "cli"})
            return True
        except CallLimit:
            return False
    with ThreadPoolExecutor(16) as ex:
        assert sum(ex.map(one, range(200))) == 20
    assert run.calls == 20


def test_error_tells_what_to_do():
    from app import why
    assert "한도" in why(RuntimeError("Your API key has reached its configured spend limit"))
    assert ".env" in why(RuntimeError("Missing credentials. Please pass an `api_key`"))
    assert "한 번 더" in why(RuntimeError("boom"))


def test_only_escapable_games_are_served(monkeypatch, tmp_path):
    """탈출할 수 없으면 저장하지 않고 까닭을 말한다. 탈출은 되지만 단서가 약한 방은 이름을 알린다."""
    import json, time
    from pathlib import Path
    from fastapi.testclient import TestClient
    import app
    game = json.loads((Path(app.ROOT) / "output/games" / app.BEST / "game.json").read_text(encoding="utf-8"))
    (tmp_path / "state").mkdir(); monkeypatch.setattr(app, "ROOT", tmp_path); monkeypatch.setattr(app, "GAMES", tmp_path)
    room = game["plan"]["rooms"][0]

    def last(result):
        monkeypatch.setattr(app, "run_team", lambda *a, **k: {"game": game, "seconds": 1, "total": {"calls": 1}, "result": result})
        c = TestClient(app.app); gid = c.post("/api/make", json={"prompt": "시험"}).json()["game"]
        e = json.loads([x for x in c.get(f"/api/events/{gid}").text.splitlines() if x.startswith("data:")][-1][5:])
        saved = (tmp_path / gid / "game.json").exists(); time.sleep(1.1)      # 게임 번호가 초 단위라 겹치지 않게
        return e, saved
    e, saved = last({"escapable": False, "stuck": [], "errors": {room["id"]: ["열쇠가 없다"]}})
    assert e["type"] == "error" and "탈출할 수 없어" in e["text"] and not saved
    e, saved = last({"escapable": True, "stuck": [room["id"]], "errors": {}})
    assert e["type"] == "done" and e["weak"] == [room["name"]] and saved
    e, saved = last({"escapable": True, "stuck": [], "errors": {}})
    assert e["weak"] == [] and saved


def test_number_split_into_digits_is_right():
    import json
    from pathlib import Path
    from game import Game, Play
    g = Game.model_validate_json((Path(__file__).parent.parent / "output/games/1230-122916/game.json").read_text(encoding="utf-8"))
    t = next(t for t in g.rooms["counter"].things if t.lock)
    assert not Play(g).answer("counter", t.id, list("1116")).startswith("열렸습니다")
    assert Play(g).answer("counter", t.id, list("1117")).startswith("열렸습니다")
