"""browser-use 1.0 messages -> Agent Verdict trace (no browser-use needed: the messages are plain JSON)."""

import base64

from agent_verdict.api import pick_screenshots
from agent_verdict.browser_use_adapter import from_browser_use
from agent_verdict.verdict_v2 import build_messages

PNG = base64.b64encode(b"\x89PNG\r\n\x1a\nfake").decode()


def _run(with_image=False):
    """The shape of a real browser-use 1.0 run (Nov 29): text + a python tool call per step, then finish."""
    ret = ["{'url': 'http://127.0.0.1:5100/shop/cart', 'title': 'Cart'}\nYour cart\n1 x Shore umbrella, style 3"]
    if with_image:
        ret.append({"kind": "binary", "media_type": "image/png", "data": PNG})
    return [
        {"kind": "request", "parts": [{"part_kind": "user-prompt", "content": "Put the red Shore umbrella in my cart."}]},
        {"kind": "response", "parts": [
            {"part_kind": "text", "content": "Opening the shop."},
            {"part_kind": "tool-call", "tool_name": "python", "tool_call_id": "c1",
             "args": {"code": 'new_tab("http://127.0.0.1:5100/shop/")\nprint(page_info())'}}]},
        {"kind": "request", "parts": [{"part_kind": "tool-return", "tool_name": "python", "tool_call_id": "c1",
                                       "content": ["{'url': 'http://127.0.0.1:5100/shop/', 'title': 'Home'}"]}]},
        {"kind": "response", "parts": [
            {"part_kind": "tool-call", "tool_name": "python", "tool_call_id": "c2",
             "args": '{"code": "goto_url(\\"http://127.0.0.1:5100/shop/cart\\")\\nprint(js(\\"document.body.innerText\\"))"}'}]},
        {"kind": "request", "parts": [{"part_kind": "tool-return", "tool_name": "python", "tool_call_id": "c2", "content": ret}]},
        {"kind": "response", "parts": [
            {"part_kind": "tool-call", "tool_name": "finish", "tool_call_id": "c3", "args": {"result": "Added the red umbrella."}}]},
        {"kind": "request", "parts": [{"part_kind": "tool-return", "tool_name": "finish", "tool_call_id": "c3",
                                       "content": "Final result processed."}]},
    ]


def test_cells_become_steps_with_their_output_as_evidence():
    t = from_browser_use(_run(), task="Put the red Shore umbrella in my cart.")
    assert t.goal.startswith("Put the red") and t.n_states == 4          # 2 cells, finish, the final state
    assert t.steps[0].action.startswith("python: new_tab(") and "Opening the shop." in t.steps[0].reasoning
    assert t.steps[1].url == "http://127.0.0.1:5100/shop/cart"             # from goto_url in the code
    assert "What the code printed:" in t.steps[1].reasoning and "style 3" in t.steps[1].reasoning
    assert t.final_message == "Added the red umbrella." and t.steps[-1].action == "None"


def test_screenshots_and_final_page():
    t = from_browser_use(_run(with_image=True), task="x", final_screenshot=b"\xff\xd8jpeg")
    assert t.screenshots[2].startswith("data:image/png;base64,")           # the page after cell 2
    assert t.final_screenshot.startswith("data:image/jpeg;base64,") and t.screenshots[t.n_states - 1] == t.final_screenshot
    msgs = build_messages(t, pick_screenshots(t))
    assert sum(p["type"] == "image_url" for p in msgs[1]["content"]) == 2


def test_url_safe_base64_images():
    # Pydantic writes bytes as URL-safe base64 without padding ("_9j_" for a JPEG); this crashed the Nov 30 comparison
    jpeg = b"\xff\xd8\xff\xe0" + bytes(range(60))
    urlsafe = base64.urlsafe_b64encode(jpeg).decode().rstrip("=")
    run = _run()
    run[4]["parts"][0]["content"].append({"kind": "binary", "media_type": "image/jpeg", "data": urlsafe})
    t = from_browser_use(run, task="x")
    assert base64.b64decode(t.screenshots[2].split(",", 1)[1]) == jpeg


def test_finish_called_inside_a_cell():
    # finish() called from the agent's code arrives as "finish_from_repl" with only a variable name; the answer is
    # result.final_result(). Before Nov 30 this was read as a code cell, so the judge never saw the agent's answer.
    run = _run()
    run[5]["parts"][0].update(tool_name="finish_from_repl", args={"expression": "result_text", "success": True})
    t = from_browser_use(run, task="x", final_result="Added the umbrella.\n- style 2 (red)")
    assert t.final_message == "Added the umbrella.\n- style 2 (red)"            # real newlines, not "\\n"
    assert not any(s.action.startswith("finish_from_repl") for s in t.steps)


def test_text_only_run_still_judgeable():
    t = from_browser_use(_run(), task="x")
    assert t.final_screenshot is None and pick_screenshots(t) == {}
    assert "Step 3" in build_messages(t, {})[1]["content"][0]["text"]


def test_saved_run_files_load_through_the_cli_loader(tmp_path):
    import json

    from agent_verdict import api
    from agent_verdict.browser_use_adapter import FORMAT, is_browser_use
    run = _run()
    # our run file (save_browser_use_run): task, answer and final page travel with the messages
    f = tmp_path / "run.json"
    f.write_text(json.dumps({"format": FORMAT, "task": "Put the red umbrella in my cart.", "final_result": "Done.",
                             "messages": run, "final_screenshot": "data:image/jpeg;base64,/9j/"}), encoding="utf-8")
    t = api.load_trace(f)
    assert t.goal == "Put the red umbrella in my cart." and t.final_message == "Done." and t.final_screenshot
    # a bare list of browser-use messages: the task comes from the first prompt
    g = tmp_path / "messages.json"
    g.write_text(json.dumps(run), encoding="utf-8")
    assert api.load_trace(g).goal == "Put the red Shore umbrella in my cart."
    # AgentRewardBench prompt files are not mistaken for browser-use runs
    assert not is_browser_use([{"role": "user", "content": "x"}]) and not is_browser_use({"goal": "x", "steps": []})


def test_shipped_example_is_judgeable():
    from pathlib import Path

    from agent_verdict import api
    t = api.load_trace(Path(__file__).resolve().parents[1] / "examples" / "browser_use_run.json")
    assert t.goal.startswith("Put the red Shore umbrella") and t.final_message and t.final_screenshot
    assert len(api.pick_screenshots(t)) >= 2
