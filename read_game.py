"""게임의 이야기와 퍼즐을 정답까지 글로 펼친다. 사람이 읽고 고칠 점을 찾을 때 쓴다."""
import json
import sys

o = json.load(open(sys.argv[1], encoding="utf-8")); g = o.get("game", o); p = g["plan"]
print(p["title"], "\n[줄거리 후보]", *p["pitches"], "[고른 것] " + p["chosen"], "[시작] " + p["story"], "[끝] " + p["ending"], sep="\n")
if f := p["final"]:
    print("[마지막 질문]", f["question"], f["options"], "→", f["answer"], "\n  ", f["why"])
for r in p["rooms"]:
    R = g["rooms"][r["id"]]
    print(f"\n== {r['name']} | 조각: {r['reveals']}\n{R['intro']}")
    for t in R["things"]:
        print("-", t["name"], t["face"]["value"] if t["face"] else "", f"(숨음: {t['hidden_in']})" if t["hidden_in"] else "", "|", t["look"])
        if L := t["lock"]:
            print(f"    자물쇠({L['kind']}) {L['question']} {L['options'] or ''} → {L['answer']}\n    풀이: {L['how']}\n    안: {t['inside']}")
