# 한 문장 방탈출

한 문장을 쓰면 LangGraph 에이전트 팀이 브라우저에서 바로 하는 도트 방탈출 게임을 만듭니다. 설계와 비교 결과는 [REPORT.md](REPORT.md)에 있습니다.

**바로 해 보기: https://castlegyun.github.io/escape-factory/** (설치 없이 폰에서도 됩니다)

## 실행

Windows 11, Python 3.14에서 확인했습니다.

```bash
python -m venv .venv
.venv\Scripts\activate          # macOS, Linux: source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

http://127.0.0.1:8130 을 엽니다. **만들어 둔 게임은 API 키 없이 바로 할 수 있습니다.** "만든 과정 보기"에서 워커마다 받은 과제와 돌려준 결과도 볼 수 있습니다.

새 게임을 만들려면 `.env.example`을 `.env`로 복사하고 키를 넣은 뒤 서버를 다시 켭니다. OpenAI와 Anthropic 가운데 하나만 있으면 됩니다. 어느 모델을 쓸지는 그 파일에 적혀 있습니다. 방 3개짜리 한 판에 2~3분, 텍스트 비용은 약 0.35달러(Claude Sonnet 5.6 기준)입니다.

## 파일

| 파일 | 하는 일 |
|---|---|
| `team.py` | 에이전트 팀. 기획, 워커, 시험 플레이, 점검, 종합 노드와 상한 |
| `game.py` | 게임 규칙과 탈출할 수 있는지 확인하는 코드. AI를 부르지 않습니다 |
| `player.py` | 정답을 모르는 AI 플레이어 |
| `baseline.py` | 같은 조건의 단일 에이전트 |
| `compare.py`, `blind.py` | 두 쪽을 견주고, 사람이 가린 채 해 볼 쌍을 만듭니다 |
| `app.py`, `web/` | 데모 화면 |
| `build_pages.py`, `docs/` | 서버 없이 하는 공개 페이지와 그것을 만드는 코드. 게임 규칙은 `web/local.js`로 옮겼고, 서버와 똑같이 답하는지 `tests/pages_browser.py`가 견줍니다 |
| `art.py` | 도트 그림. 실패해도 게임은 이름표로 할 수 있습니다 |
| `llm.py`, `cli_model.py` | 모델 연결, 호출 수 세기와 막기 |
| `data/inputs.json` | 비교 입력과 사람이 나눠 본 분업 |
| `output/` | 만든 게임, 비교 기록, 화면 캡처 |

## 시험과 비교

```bash
pip install pytest
python -m pytest -q                    # AI를 부르지 않습니다
python compare.py school 1 hard        # 저장된 결과를 다시 봅니다. 새 번호를 넣으면 새로 만듭니다(유료)
```

`compare.py`의 평가는 이 컴퓨터에 로그인된 Claude Code로 합니다. 다른 모델을 쓰려면 `JUDGE_MODEL`을 정합니다.
