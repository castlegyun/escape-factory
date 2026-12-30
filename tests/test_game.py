"""멀쩡한 게임은 통과하고, 일부러 망가뜨린 게임은 걸리는지 본다."""
import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from game import Game, Play, check_game, solve  # noqa: E402


def T(id, look="평범하다", lock=None, inside="", hidden_in=None, item=None):
    return dict(id=id, name=id, look=look, lock=lock, inside=inside, hidden_in=hidden_in, item=item)


def L(kind="number", answer=("314",), clues=("note",), options=()):
    return dict(kind=kind, question="무엇을 넣을까", options=list(options), answer=list(answer), clues=list(clues), how="풀이")


BASE = dict(
    plan=dict(title="t", story="s", goal="g", ending="끝",
              items=[dict(id="key", name="열쇠"), dict(id="card", name="카드")],
              rooms=[dict(id="a", name="가", brief="b", needs=[], gives="key", locks=1),
                     dict(id="b", name="나", brief="b", needs=["key"], gives="card", locks=1)],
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
    assert p.answer("a", "box", ["999"]) == "맞지 않습니다." and p.wrong
    assert "열쇠" in p.answer("a", "box", ["3 1 4"])
    assert not p.escaped and "아직" in p.escape()
    solve(p)
    assert p.escaped
