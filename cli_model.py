"""API 키 대신 이 컴퓨터에 로그인된 Claude Code 로 모델을 부른다. LangChain 모델처럼 쓴다.
이름 앞에 claude-cli: 를 붙이면 이쪽으로 온다. 완성된 게임을 평가할 때만 쓴다."""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import uuid
from pathlib import Path

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda
from langchain_core.utils.function_calling import convert_to_openai_tool
from openai.lib._pydantic import _ensure_strict_json_schema

SLOTS = threading.Semaphore(6)      # 한꺼번에 띄우는 수
ENV = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY") and not k.startswith(("CLAUDECODE", "CLAUDE_CODE_"))}


def strict(s: dict) -> dict:
    return _ensure_strict_json_schema(json.loads(json.dumps(s)), path=(), root=s)


def reply_schema(tools: list[dict]) -> dict:
    """도구를 쓸 수 있을 때의 답: 할 말과 부를 도구들."""
    one = [{"type": "object", "properties": {"name": {"type": "string", "enum": [t["function"]["name"]]}, "args": t["function"]["parameters"]}} for t in tools]
    defs = {}
    for t in one:       # 도구마다 딸린 정의를 맨 위로 올려야 가리키는 곳이 맞는다
        defs |= t["properties"]["args"].pop("$defs", {})
    return {"type": "object", "properties": {"say": {"type": "string"}, "calls": {"type": "array", "items": {"anyOf": one}}}, "$defs": defs}


def flat(messages) -> tuple[str, str]:
    """대화를 지침과 글 하나로 편다."""
    system, out = [], []
    for m in messages:
        if m.type == "system":
            system.append(m.text)
        elif m.type == "tool":
            out.append(f"[도구 결과 {m.name}]\n{m.text}")
        elif m.type == "ai":
            out.append("[너의 앞선 답]\n" + "\n".join([m.text, *(f"도구 {c['name']} {json.dumps(c['args'], ensure_ascii=False)}" for c in m.tool_calls)]).strip())
        else:
            out.append(f"[사용자]\n{m.text}")
    return "\n\n".join(system), "\n\n".join(out)


def claude(model, system, text, schema, d: Path) -> tuple[str, int, int]:
    r = subprocess.run([shutil.which("claude"), "-p", "--model", model, "--system-prompt", system, "--tools", "", "--strict-mcp-config", "--setting-sources", "",
                        "--no-session-persistence", "--output-format", "json", "--json-schema", json.dumps(schema, ensure_ascii=False)],
                       input=text, cwd=d, env=ENV, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    try:
        o = json.loads(r.stdout)
        u = o["usage"]
        return json.dumps(o["structured_output"], ensure_ascii=False), sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")), u["output_tokens"]
    except (ValueError, KeyError):
        raise RuntimeError("claude: " + (r.stdout + r.stderr)[-500:])


class CliChat(BaseChatModel):
    name_: str      # claude-cli:claude-…

    @property
    def _llm_type(self):
        return "cli"

    def _get_ls_params(self, stop=None, **k):
        return {"ls_provider": "cli", "ls_model_name": self.name_, "ls_model_type": "chat"}

    def bind_tools(self, tools, **k):
        return self.bind(tools=[convert_to_openai_tool(t) for t in tools])

    def with_structured_output(self, schema, **k):
        return self.bind(schema=schema.model_json_schema()) | RunnableLambda(lambda m: schema.model_validate_json(m.text))

    def _generate(self, messages, stop=None, run_manager=None, tools=None, schema=None, **k):
        model = self.name_.split(":", 1)[1]
        system, text = flat(messages)
        if tools:
            system += "\n\n[답하는 꼴] 도구를 쓰려면 calls 에 적는다. 결과는 다음 차례에 온다. 도구를 더 쓰지 않고 끝내려면 calls 를 비우고 say 에 마지막 말을 적는다.\n" + "\n".join(
                f"- {t['function']['name']}: {t['function']['description']}" for t in tools)
        want = strict(reply_schema(json.loads(json.dumps(tools))) if tools else schema or {"type": "object", "properties": {"say": {"type": "string"}}})
        for turn in (1, 2):
            try:
                with SLOTS, tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
                    out, i, o = claude(model, system, text, want, Path(d))
                break
            except (RuntimeError, subprocess.TimeoutExpired):
                if turn == 2:
                    raise
        calls = []
        if not schema:
            x = json.loads(out)
            out, calls = x["say"], [{"name": c["name"], "args": c["args"], "id": uuid.uuid4().hex} for c in x.get("calls", [])]
        m = AIMessage(content=out, tool_calls=calls, usage_metadata={"input_tokens": i, "output_tokens": o, "total_tokens": i + o})
        return ChatResult(generations=[ChatGeneration(message=m)])
