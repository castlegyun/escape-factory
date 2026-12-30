"""한 문장으로 팀을 한 번 돌리고 기록을 남긴다. 예: python try_team.py "문장" --maker gpt-5.6-luna --out output/x.json"""
import argparse
import json
from pathlib import Path

from llm import MAKER, PLAYER
from team import run_team

a = argparse.ArgumentParser()
a.add_argument("prompt"); a.add_argument("--maker", default=MAKER); a.add_argument("--player", default=PLAYER); a.add_argument("--out", required=True)
a = a.parse_args()


def show(e):
    if e["type"] == "end":
        extra = ""
        if d := e.get("draft"): extra = f"검사 {len(d['history'])}번 {'통과' if not d['errors'] else d['errors']}"
        if t := e.get("test"): extra = f"{t['solved']}/{t['of']}명 풀이, 오답 {[w['value'] for r in t['runs'] for w in r['wrong']]}"
        if r := e.get("reviews"): extra = " | ".join(f"{x['room']}:{x['cause']}({x['by']}) {x['reason'][:90]}" for x in r)
        if r := e.get("result"): extra = str(r)
        if p := e.get("plan"): extra = " / ".join(f"{r['name']}(자물쇠 {r['locks']}, 필요 {r['needs']})" for r in p["rooms"])
        print(f"{e['end'] - e['start']:5.1f}초 {e['who']} {e['room'] or ''} {e['turn']}차 호출 {e['calls']} | {extra}", flush=True)


o = run_team(a.prompt, a.maker, a.player, show)
Path(a.out).parent.mkdir(parents=True, exist_ok=True)
Path(a.out).write_text(json.dumps(o, ensure_ascii=False, indent=1), encoding="utf-8")
print(a.maker, o["seconds"], "초", o["total"])
