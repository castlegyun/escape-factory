"""모델을 만드는 곳. 부른 횟수와 토큰을 세고, 하루 한도를 넘으면 멈춘다."""
import datetime as dt
import os
import threading
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain_core.callbacks import BaseCallbackHandler

ROOT = Path(__file__).parent
load_dotenv(ROOT / ".env")

MAKER = os.getenv("MAKER_MODEL") or "gpt-5.6-terra"      # 코디네이터, 워커, 단일 에이전트가 함께 쓴다
PLAYER = os.getenv("PLAYER_MODEL") or "gpt-5.6-luna"     # 만드는 중에 풀어 보는 플레이어
_lock = threading.Lock()


class DailyLimit(RuntimeError):
    pass


class CallLimit(RuntimeError):
    """한 판에 쓰기로 한 호출 수를 다 썼다."""
    def __init__(self, limit, usage):
        super().__init__(f"게임 한 판에 정한 호출 {limit}번을 다 써서 멈췄습니다")
        self.usage = usage


def _count_today():
    f = ROOT / "state" / f"calls-{dt.date.today()}.log"    # 한 번 부를 때마다 한 글자씩 붙인다. 동시에 돌아도 세어진다
    f.parent.mkdir(exist_ok=True)
    with _lock:
        if f.exists() and f.stat().st_size >= int(os.getenv("DAILY_CALLS") or 500):
            raise DailyLimit("오늘 모델을 부르기로 정한 횟수를 다 썼습니다")
        with f.open("ab") as h:
            h.write(b".")


class Meter(BaseCallbackHandler):
    """이 계량기를 단 호출의 횟수와 토큰을 모은다."""
    raise_error = True      # 한도를 넘으면 조용히 지나가지 않고 멈춘다

    def __init__(self, parent=None, limit=None):
        self.calls = self.tokens_in = self.tokens_out = 0
        self.parent, self.limit = parent, limit

    def _take(self):
        """부르기 직전에 한 번을 센다. 세는 것과 막는 것을 한꺼번에 해서, 동시에 불러도 상한을 넘지 않는다."""
        with _lock:
            chain = [x for x in (self, self.parent) if x]
            for x in chain:
                if x.limit is not None and x.calls >= x.limit:
                    raise CallLimit(x.limit, x.dict())
            for x in chain:
                x.calls += 1

    def _add(self, calls=0, i=0, o=0):
        with _lock:
            self.calls += calls; self.tokens_in += i; self.tokens_out += o
        if self.parent:
            self.parent._add(calls, i, o)

    def on_chat_model_start(self, *a, metadata=None, **k):
        self._take()
        if (metadata or {}).get("ls_provider") != "cli":       # 하루 한도는 돈이 나가는 API 호출만 센다
            _count_today()

    def on_llm_end(self, response, **k):
        u = getattr(response.generations[0][0].message, "usage_metadata", None) or {}
        self._add(i=u.get("input_tokens", 0), o=u.get("output_tokens", 0))

    def dict(self):
        return {"calls": self.calls, "tokens_in": self.tokens_in, "tokens_out": self.tokens_out}


@lru_cache
def model(name: str):
    if name.startswith("claude-cli:"):
        from cli_model import CliChat
        return CliChat(name_=name)
    if name.startswith("claude"):
        return init_chat_model(name, model_provider="anthropic", timeout=300, max_retries=3, max_tokens=16000)
    return init_chat_model(name, model_provider="openai", use_responses_api=True, timeout=180, max_retries=3)


def ask(name: str, system: str, messages: list, schema, meter: Meter):
    """정해 둔 형식(schema)으로 답을 받는다."""
    how = {"method": "json_schema"} if name.startswith("claude-") and ":" not in name else {}      # Claude 는 이 방식이라야 형식이 지켜진다
    return model(name).with_structured_output(schema, **how).invoke(
        [{"role": "system", "content": system}, *messages], config={"callbacks": [meter]})
