"""서버 없이 노는 공개 페이지를 docs/ 에 만든다. GitHub Pages 가 이 폴더를 그대로 보여 준다. 화면은 web/index.html 하나를 같이 쓴다."""
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).parent
GAMES = ["1230-122916", "1230-124855", "1230-123828"]
URL, REPO = "https://castlegyun.github.io/escape-factory/", "https://github.com/castlegyun/escape-factory"
out = ROOT / "docs"
if out.exists():
    shutil.rmtree(out)
(out / "data").mkdir(parents=True)
shutil.copytree(ROOT / "web/hero", out / "hero")
shutil.copy(ROOT / "output/captures/6-room.png", out / "og.png")
shutil.copy(ROOT / "web/local.js", out / "local.js")
(out / ".nojekyll").touch()

shelf = []
for gid in GAMES:
    src = ROOT / "output/games" / gid
    g, r = (json.loads((src / f"{n}.json").read_text(encoding="utf-8")) for n in ("game", "record"))
    (out / "data" / f"{gid}-record.json").write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
    for f in src.glob("*/*.png"):
        if not f.name.endswith("-raw.png"):
            (out / "art" / gid / f.parent.name).mkdir(parents=True, exist_ok=True)
            shutil.copy(f, out / "art" / gid / f.parent.name / f.name)
    g["pics"] = sorted(f.relative_to(out / "art" / gid).as_posix() for f in (out / "art" / gid).glob("*/*.png"))      # 시작할 때 모두 받아 두어 방을 옮길 때 기다리지 않는다
    (out / "data" / f"{gid}.json").write_text(json.dumps(g, ensure_ascii=False), encoding="utf-8")
    shelf.append({"id": gid, "title": g["plan"]["title"], "prompt": r["prompt"], "rooms": [{"id": x["id"], "name": x["name"]} for x in g["plan"]["rooms"]], "record": True})
(out / "data/games.json").write_text(json.dumps(shelf, ensure_ascii=False), encoding="utf-8")

s = (ROOT / "web/index.html").read_text(encoding="utf-8")


def sub(a, b, n=1):
    global s
    s, k = re.subn(a, lambda m: b, s, flags=re.S)
    assert k == n, (a, k)       # 화면이 바뀌어 고칠 곳을 못 찾으면 조용히 넘어가지 않는다


sub(r"<title>.*?</title>", f'''<title>한 문장 방탈출</title><meta name="description" content="AI 팀이 한 문장으로 만든 도트 방탈출. 바로 해 볼 수 있습니다.">
<meta property="og:title" content="한 문장 방탈출"><meta property="og:description" content="AI 팀이 한 문장으로 만든 도트 방탈출. 바로 해 볼 수 있습니다."><meta property="og:image" content="{URL}og.png"><meta property="og:url" content="{URL}"><meta property="og:type" content="website">''')
sub(r'<h1>한 문장을 쓰면.*?</form>', f'''<h1>한 문장으로 만든 방탈출</h1>
 <p style="margin-bottom:32px">AI 팀이 방을 하나씩 나눠 만들고, 정답을 모르는 AI 셋이 먼저 갇혀 봤습니다. 게임을 골라 바로 시작하세요.</p>''')
sub(r'<div class="egs"></div><div id="shelf"></div>', f'<div id="shelf"></div>\n <p style="margin-top:32px">다른 문장으로 만들어 보려면 <a style="color:var(--lamp)" href="{REPO}">코드를 내려받아</a> 실행하세요.</p>')
sub(r"const EG=\[.*?\n(?=async function home)", "")
sub(r"\$\('#ask'\)\.onsubmit=.*?\n", "")
sub(r"const api=async.*?return j\};", "const api=localApi;")
sub(r"<script>\nconst \$=", '<script src="local.js"></script>\n<script>\nconst $=')
sub(r"<span style=\"color:var\(--dim\)\">방 \$\{x\.rooms\.length\}개</span>", '<span style="color:var(--dim)">“${esc(x.prompt)}”<br>방 ${x.rooms.length}개</span>')
sub(r"replaceState\(0,'','/'\)", "replaceState(0,'','./')")
sub(r"replaceState\(0,'','/\?play='", "replaceState(0,'','./?play='")
s = re.sub(r"(?<=[\"'`])/(?=(hero|art)/)", "", s)
assert not re.search(r"[\"'`]/(hero|art)/", s)
(out / "index.html").write_text(s, encoding="utf-8", newline="\n")
print("파일", sum(f.is_file() for f in out.rglob("*")), "크기", round(sum(f.stat().st_size for f in out.rglob("*") if f.is_file()) / 1e6, 1), "MB")
