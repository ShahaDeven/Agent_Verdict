"""browser-use 1.0 runs -> Agent Verdict traces, and a one-call hook to judge them.

browser-use 1.0's agent drives the browser by writing Python cells (a "python" tool) and ends with a "finish" tool. Its
result keeps every model message (Pydantic AI messages), but no per-step browser history: screenshots appear only when the
agent takes them, plus the final page its built-in judge looks at. So a step here is one code cell: the action is the code,
and the evidence is the model's own note plus what the cell printed (usually the page text).

    from agent_verdict.browser_use_adapter import judge_browser_use
    result = await agent.run()
    verdict = judge_browser_use(result, task=task)      # {"verdict": {...}, "cost_usd": ...}
    if verdict["verdict"]["needs_review"]: ...          # send it to a person

This module does not import browser-use: it works on the messages as JSON (ModelMessagesTypeAdapter.dump_python(mode="json")),
so saved runs can be judged anywhere.
"""

from __future__ import annotations

import base64
import json
import re
from typing import Any

from .trace import Step, Trace

MAX_OUTPUT_CHARS = 1500   # of what one cell printed, kept as evidence
MAX_CODE_CHARS = 400      # of the code, shown as the action

_URL_IN_CODE = re.compile(r"""(?:new_tab|goto_url|goto|navigate)\(\s*['"]([^'"]+)['"]""")
_URL_IN_OUTPUT = re.compile(r"""['"]url['"]\s*:\s*['"]([^'"]+)['"]""")


def _data_url(item: Any) -> str | None:
    """An image from a message part: Pydantic AI BinaryContent as JSON ({"kind": "binary", "data": <base64>, ...})."""
    if isinstance(item, dict) and item.get("kind") == "binary" and str(item.get("media_type", "")).startswith("image/"):
        data = item.get("data")
        if not data:
            return None
        if isinstance(data, str):  # Pydantic serializes bytes as URL-safe base64 without padding ("_9j_..." for a JPEG)
            data = base64.urlsafe_b64decode(data.replace("+", "-").replace("/", "_") + "=" * (-len(data) % 4))
        return f"data:{item['media_type']};base64," + base64.b64encode(bytes(data)).decode()
    return None


def _split_content(content: Any) -> tuple[str, list[str]]:
    """(text, images) from a tool return or user prompt's content."""
    items = content if isinstance(content, list) else [content]
    texts, images = [], []
    for it in items:
        url = _data_url(it)
        if url:
            images.append(url)
        elif isinstance(it, str):
            texts.append(it)
        elif it is not None:
            texts.append(json.dumps(it, default=str))
    return "\n".join(texts), images


def _short(text: str, limit: int) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[:limit].rstrip() + " …"


def from_browser_use(messages: list[dict], *, task: str, final_result: str | None = None,
                     final_screenshot: bytes | str | None = None) -> Trace:
    """Build a Trace from browser-use's result.messages (as JSON-mode dicts). final_screenshot: the final page (JPEG bytes
    or a data URL), e.g. the one browser-use captured for its judge."""
    calls: list[dict] = []        # tool calls in order, with the note the model wrote before them
    returns: dict[str, tuple[str, list[str]]] = {}
    pending_note: list[str] = []
    for m in messages:
        for p in m.get("parts", []):
            kind = p.get("part_kind")
            if m.get("kind") == "response":
                if kind == "text" and p.get("content"):
                    pending_note.append(str(p["content"]))
                elif kind == "tool-call":
                    args = p.get("args")
                    if isinstance(args, str):
                        try:
                            args = json.loads(args)
                        except ValueError:
                            args = {"code": args}
                    calls.append({"id": p.get("tool_call_id"), "tool": p.get("tool_name"), "args": args or {},
                                  "note": " ".join(pending_note).strip()})
                    pending_note = []
            elif kind == "tool-return":
                returns[p.get("tool_call_id")] = _split_content(p.get("content"))
            elif kind == "user-prompt" and calls:  # images the loop attaches after a cell (screenshots)
                _, imgs = _split_content(p.get("content"))
                if imgs:
                    text, prev = returns.get(calls[-1]["id"], ("", []))
                    returns[calls[-1]["id"]] = (text, prev + imgs)

    steps: list[Step] = []
    shots: dict[int, str] = {}
    url = ""
    final_message = final_result
    for i, c in enumerate(calls):
        out, imgs = returns.get(c["id"], ("", []))
        # "finish" is the tool; "finish_from_repl" is finish() called inside a cell, whose args hold only a variable name
        if c["tool"].startswith("finish"):
            final_message = final_result or str(c["args"].get("result") or c["args"].get("text") or "")
            action = f'send_msg_to_user("{final_message}")'  # kept as written: newlines and quotes intact
            evidence = c["note"]
        else:
            code = str(c["args"].get("code") or json.dumps(c["args"]))
            m = _URL_IN_CODE.findall(code)
            url = m[-1] if m else url
            action = f"{c['tool']}: {_short(code, MAX_CODE_CHARS)}"
            evidence = (c["note"] + "\n" if c["note"] else "") + (f"What the code printed: {_short(out, MAX_OUTPUT_CHARS)}" if out else "")
        steps.append(Step(i + 1, url, action, evidence.strip() or "None"))
        u = _URL_IN_OUTPUT.findall(out)
        url = u[-1] if u else url
        if imgs:
            shots[i + 1] = imgs[-1]  # the page after this cell = the state before the next step
    final_url = None
    if final_screenshot is not None:
        final_url = final_screenshot if isinstance(final_screenshot, str) else \
            "data:image/jpeg;base64," + base64.b64encode(final_screenshot).decode()
    # the final state: the page the user is left with
    steps.append(Step(len(steps) + 1, url, "None", "None"))
    if final_url:
        shots[len(steps) - 1] = final_url
    elif len(steps) - 1 in shots:
        final_url = shots[len(steps) - 1]
    shots = {k: v for k, v in shots.items() if k < len(steps)}
    return Trace(goal=task, steps=steps, final_screenshot=final_url, screenshots=shots)


def messages_as_json(result: Any) -> list[dict]:
    """browser-use's result.messages as plain JSON-mode dicts (needs pydantic-ai, which browser-use brings)."""
    from pydantic_ai.messages import ModelMessagesTypeAdapter
    return ModelMessagesTypeAdapter.dump_python(result.messages, mode="json")


def capture_final_page(agent: Any) -> dict:
    """Keep the final page browser-use captures for its own judge (it clears it after judging), so Agent Verdict sees the
    same screen. Call before agent.run(); read box["jpeg"] after. Needs Agent(..., judge=True)."""
    box: dict = {"jpeg": None}
    original = agent._judge

    async def keep_then_judge(result):
        page = getattr(agent, "_final_page", None)
        box["jpeg"] = getattr(page, "data", None)
        return await original(result)

    agent._judge = keep_then_judge
    return box


FORMAT = "browser-use-run/1"


def save_browser_use_run(result: Any, path: Any, *, task: str, final_screenshot: bytes | None = None) -> None:
    """Save a finished browser-use run as one JSON file that `agent-verdict judge <file>` can judge later, anywhere
    (no browser-use needed to read it). final_screenshot: the final page as JPEG bytes (see capture_final_page)."""
    from pathlib import Path
    data = {"format": FORMAT, "task": task, "final_result": result.final_result(), "messages": messages_as_json(result)}
    if final_screenshot:
        data["final_screenshot"] = "data:image/jpeg;base64," + base64.b64encode(final_screenshot).decode()
    Path(path).write_text(json.dumps(data), encoding="utf-8")


def is_browser_use(data: Any) -> bool:
    """A saved browser-use run: our run file, or a bare list of its (Pydantic AI) messages."""
    if isinstance(data, dict):
        return data.get("format") == FORMAT or (isinstance(data.get("messages"), list) and is_browser_use(data["messages"]))
    return (isinstance(data, list) and bool(data) and all(isinstance(m, dict) for m in data)
            and all(m.get("kind") in ("request", "response") and isinstance(m.get("parts"), list) for m in data))


def _first_prompt(messages: list[dict]) -> str:
    for m in messages:
        for p in m.get("parts", []):
            if p.get("part_kind") == "user-prompt":
                return _split_content(p.get("content"))[0].strip()
    return ""


def load_browser_use(data: Any, base_dir: Any = None) -> Trace:
    """A Trace from a saved browser-use run (see is_browser_use). From a bare message list, the task is the first user
    prompt, and the answer is only known if the agent passed it to its finish tool, so prefer save_browser_use_run."""
    from pathlib import Path
    messages = data["messages"] if isinstance(data, dict) else data
    task = (data.get("task") if isinstance(data, dict) else None) or _first_prompt(messages)
    if not task:
        raise ValueError("browser-use run has no task: save it with save_browser_use_run(..., task=...)")
    final = data.get("final_screenshot") if isinstance(data, dict) else None
    if isinstance(final, str) and not final.startswith("data:"):  # a path, relative to the run file
        p = Path(base_dir or ".") / final
        final = p.read_bytes() if p.exists() else None
    return from_browser_use(messages, task=task, final_result=data.get("final_result") if isinstance(data, dict) else None,
                            final_screenshot=final)


def judge_browser_use(result: Any, *, task: str, final_screenshot: bytes | None = None, client: Any = None,
                      **judge_kwargs: Any) -> dict:
    """Judge a finished browser-use run with Verdict v2 on Muse Ember. Returns the judge result (see api.judge)."""
    from . import api
    trace = from_browser_use(messages_as_json(result), task=task, final_result=result.final_result(),
                             final_screenshot=final_screenshot)
    return api.judge(trace, client=client, **judge_kwargs)
