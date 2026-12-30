"""도트 그림. 방마다 배경 한 장과 물건 모음 한 장을 그려 받아, 코드가 물건을 오려 낸다.
글자, 시곗바늘, 무늬처럼 틀리면 안 되는 것은 그림에 맡기지 않고 화면이 직접 그린다."""
import base64
import io
import os
import re
import shutil
import subprocess
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

MODEL = os.getenv("IMAGE_MODEL") or "gpt-image-2.6-flare"
DRAWING = threading.Semaphore(6)       # Codex 를 한꺼번에 띄우는 수
STEP = 4            # 받은 그림 4칸을 도트 하나로 줄인다. 1536x1024 → 384x256
COLS = 4

STYLE = "16-bit pixel art for a point-and-click adventure game, large crisp square pixels, limited palette of deep teal, navy and warm amber, no anti-aliasing. "
ROOM = STYLE + ("Side-on view of one EMPTY room. The back wall takes the top two thirds, the floor takes the bottom third, one straight horizontal line where they meet. "
                "{scene} Moody light with one warm glow. Completely bare: no furniture, no objects, no pictures, no clock, no door, no people, no text, no letters.")
MAGENTA = "The whole background is one perfectly flat solid pure magenta #FF00FF, edge to edge, no gradient, no glow, no vignette, no shadows. "
SHEET = MAGENTA + ("16-bit pixel art sprite sheet for a point-and-click adventure game, large crisp square pixels, dark outlines, slightly muted colours with warm amber accents, no anti-aliasing. Exactly {n} separate objects in a strict grid of 4 columns and {rows} rows, filled left to right, top to bottom, each centred in its own cell "
                 "with wide empty margins, nothing crossing cell borders, front view, no grid lines. "
                 "Leave unused cells plain magenta. No text, no letters, no numbers. Objects in order: {items}.")


def cells(room: dict) -> list[tuple[str, str]]:
    """그릴 칸의 (이름, 설명). 잠긴 물체는 열린 모습을 바로 다음 칸에 그린다."""
    out = []
    for t in room["things"]:
        kind = (t["face"] or {}).get("kind")
        look = {"clock": "an old round clock with a completely blank dial: no hands, no marks", "calendar": "an old paper calendar with a completely blank page"}.get(kind, t["art"])
        if t["spot"] == "floor":        # 작은 물건이 바닥에 떠 보이지 않게 한다
            look += " (furniture stands on its own legs; if it is a small item, show it lying on top of a small wooden side table)"
        out.append((t["id"], look))
        if t["lock"]:
            out.append((t["id"] + "_open", f"the same object as the previous cell ({look}), now unlocked and wide open"))
    return out


def paint_codex(prompt: str) -> tuple[Image.Image, int]:
    """이 컴퓨터에 로그인된 Codex 의 그림 도구로 그린다. API 값이 들지 않는다(IMAGE_MODEL=codex)."""
    env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY")}
    with DRAWING, tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        r = subprocess.run([shutil.which("codex"), "exec", "-", "--ephemeral", "--skip-git-repo-check", "-s", "read-only", "--json", "-c", 'model_reasoning_effort="low"'],
                           input="Use the built-in image_gen tool exactly once to make one landscape 1536x1024 image, then stop. Do not copy or open the file. "
                                 "Pass the description below to the tool word for word.\n\n" + prompt,
                           cwd=d, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=400)
    tid = re.search(r'"thread_id":"([0-9a-f-]+)"', r.stdout)
    made = sorted((Path.home() / ".codex" / "generated_images" / tid[1]).glob("*.png")) if tid else []
    if not made:
        raise RuntimeError("codex 가 그림을 남기지 않았다: " + (r.stdout + r.stderr)[-300:])
    return Image.open(made[-1]).convert("RGB").resize((1536, 1024), Image.NEAREST), 0


def paint(prompt: str) -> tuple[Image.Image, int]:
    if MODEL == "codex":
        return paint_codex(prompt)
    from openai import OpenAI
    r = OpenAI(timeout=240, max_retries=2).images.generate(model=MODEL, prompt=prompt, size="1536x1024", quality="medium")
    return Image.open(io.BytesIO(base64.b64decode(r.data[0].b64_json))).convert("RGB"), r.usage.output_tokens if r.usage else 0


def backdrop(im: Image.Image) -> Image.Image:
    return Image.fromarray(np.asarray(im.convert("RGB").resize((384 * STEP, 256 * STEP), Image.NEAREST))[STEP // 2::STEP, STEP // 2::STEP])


def one_palette(ims: dict[str, Image.Image], colors=112) -> dict[str, Image.Image]:
    """배경과 물건의 색을 한 팔레트로 맞춘다. 따로 그린 그림이 한 게임처럼 보이게 한다."""
    px = [np.asarray(i.convert("RGBA")).reshape(-1, 4) for i in ims.values()]
    flat = np.concatenate([p[p[:, 3] > 0][:, :3] for p in px])
    pal = Image.fromarray(flat[None].astype("uint8")).quantize(colors, method=Image.Quantize.MEDIANCUT, kmeans=4)
    out = {}
    for n, i in ims.items():
        c = i.convert("RGB").quantize(palette=pal, dither=Image.Dither.NONE).convert("RGB")
        if i.mode == "RGBA":
            c.putalpha(i.getchannel("A"))
        out[n] = c
    return out


def sheet(prompt: str, names: list[str], limits: dict) -> tuple[dict, int, int, Image.Image]:
    """물건 모음을 그린다. 바탕색이 틀렸거나 빠진 물건이 있으면 한 번 더 그려 나은 쪽을 쓴다."""
    best, used = ({}, None), 0
    for turn in (1, 2):
        im, n = paint(prompt)
        used += n
        got = cut(im, names, limits=limits) if (key(im)[..., 3] == 0).mean() > .3 else {}
        if len(got) > len(best[0]) or best[1] is None:
            best = got, im
        if len(got) == len(names):
            break
    return best[0], used, turn, best[1]


def key(im: Image.Image) -> np.ndarray:
    """자홍 바탕을 지운다. 분홍 테두리가 남지 않게 바탕에 가까운 색까지 지운다."""
    a = np.asarray(im.convert("RGB")).astype(int)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    solid = ~((np.minimum(r, b) - g > 70) & (abs(r - b) < 90))
    return np.dstack([a, solid * 255]).astype("uint8")


def cut(im: Image.Image, names: list[str], cols=COLS, step=STEP, limits=None) -> dict[str, Image.Image]:
    """덩어리마다 중심이 놓인 칸의 물건으로 친다. 칸을 조금 넘어가도 잘리지 않는다."""
    a = key(im)
    h, w = a.shape[:2]
    rows = -(-len(names) // cols)
    lab, n = ndimage.label(ndimage.binary_dilation(a[..., 3] > 0, iterations=3))
    boxes, size = ndimage.find_objects(lab), ndimage.sum(a[..., 3] > 0, lab, range(1, n + 1))
    own: dict[int, list[int]] = {}
    for i, (bx, z) in enumerate(zip(boxes, size), 1):
        if z < 150:
            continue
        cy, cx = (bx[0].start + bx[0].stop) / 2, (bx[1].start + bx[1].stop) / 2
        own.setdefault(min(int(cy * rows / h), rows - 1) * cols + min(int(cx * cols / w), cols - 1), []).append(i)
    out, used = {}, {}
    for k, name in enumerate(names):
        if k not in own:
            continue
        m = np.isin(lab, own[k]) & (a[..., 3] > 0)
        ys, xs = np.where(m)
        b = a.copy(); b[..., 3] = m * 255
        b = b[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        lim, base = (limits or {}).get(name), name.removesuffix("_open")
        z = used.get(base) or (max(step, int(np.ceil(max(b.shape[0] / lim[1], b.shape[1] / lim[0])))) if lim else step)
        used[base] = z                  # 열린 모습은 닫힌 모습과 같은 배율로 줄인다
        out[name] = Image.fromarray(b[z // 2::z, z // 2::z])
    return out


def draw_room(plan_room: dict, room: dict, folder) -> dict:
    """방 하나의 그림을 그려 folder 에 둔다. 못 그린 물체는 missing 에 적고, 화면은 이름표로 대신한다."""
    folder.mkdir(parents=True, exist_ok=True)
    cs = cells(room)
    items = "; ".join(f"({i + 1}) {d}" for i, (_, d) in enumerate(cs))
    with ThreadPoolExecutor(2) as ex:
        bg = ex.submit(paint, ROOM.format(scene=plan_room["scene"]))
        sh = ex.submit(sheet, SHEET.format(n=len(cs), rows=-(-len(cs) // COLS), items=items), [n for n, _ in cs],
                       {t["id"]: (84, 58) if t["spot"] == "wall" else (72, 82) for t in room["things"]})
        (b, t1), (got, t2, turns, raw) = bg.result(), sh.result()
    raw.save(folder / "sheet-raw.png")
    b.save(folder / "room-raw.png")
    for n, im in one_palette({"room": backdrop(b), **got}).items():
        im.save(folder / f"{n}.png")
    return {"images": 1 + turns, "image_tokens": t1 + t2, "missing": [n for n, _ in cs if n not in got]}
