"""기록 파일의 방과 퍼즐을 읽기 좋게 찍는다(정답 포함). 예: python show.py output/try/small.json [방 id]"""
import json
import sys

o = json.load(open(sys.argv[1], encoding="utf-8"))
print("#", o["game"]["plan"]["title"], "\n", o["game"]["plan"]["story"])
for d in o["drafts"]:
    if len(sys.argv) > 2 and d["room"] not in sys.argv[2:]:
        continue
    print(f"\n--- {d['room']} {d['turn']}차" + (f"\n  고칠 것: {d['fix']}" if d["fix"] else ""))
    for t in d["content"]["things"]:
        print(f"  · {t['name']}: {t['look']}" + (f" (숨김: {t['hidden_in']})" if t["hidden_in"] else ""))
        if L := t["lock"]:
            print(f"     [{L['kind']}] {L['question']} {L['options'] or ''} => {L['answer']}\n     풀이: {L['how']}\n     안: {t['inside']}")
