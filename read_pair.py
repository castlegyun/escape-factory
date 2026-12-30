"""비교 한 쌍의 화면 글과 정답을 나란히 읽는다. 예: python read_pair.py locker-2"""
import json
import sys
from pathlib import Path

for w in ("team", "solo"):
    f = Path(__file__).parent / "output/compare" / f"{sys.argv[1]}-{w}.json"
    if not f.exists():
        continue
    o = json.loads(f.read_text(encoding="utf-8")); g = o["game"]; p = g["plan"]
    print(f"\n######## {w} | {p['title']} | {o['seconds']}초 {o['total']}\n{p['story']}")
    for r in p["rooms"]:
        x = g["rooms"].get(r["id"])
        print(f"\n== {r['name']} | {x['intro'] if x else '만들지 못함'}\n   조각: {r['reveals']}")
        for t in x["things"] if x else []:
            print(f" - {t['name']} | {t['look']} {(t['face'] or {}).get('value', '')}")
            if L := t["lock"]:
                print(f"    자물쇠({L['kind']}) {L['question']} {L['options']} → {L['answer']} | 틀리면 {L['wrong']} | 열면 {t['inside']}")
    if p["final"]:
        print("\n마지막 질문", p["final"]["question"], p["final"]["options"], "→", p["final"]["answer"])
    print("결말", p["ending"])
