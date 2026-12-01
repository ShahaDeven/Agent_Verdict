"""browser-use 1.0 on Muse Ember, on our demo sites: its built-in judge vs Agent Verdict, against the sites' records.

Run with the SEPARATE environment (browser-use pins its own library versions):
  .venv-bu\\Scripts\\python.exe scripts\\browser_use_probe.py --tasks shop-cable-price --max-usd 0.15
  .venv-bu\\Scripts\\python.exe scripts\\browser_use_probe.py --tasks compare --max-usd 0.60      # the comparison set
Needs the demo sites running (agent-verdict demo-sites). Runs show on the Live page (agent-verdict serve).

For each task: reset the sites; run browser-use's agent (Ember is its only model, and also runs its built-in judge); keep
the final page that judge looks at; read the true outcome from the sites' records; judge the same run with Agent Verdict
(Verdict v2 on Ember); store it for the review app; and print both verdicts next to the truth.

Guarantees:
  - Ember only: browser-use's ChatOpenAI points at Meta's API with model muse-ember-1.0 (checked before any call);
    reasoning_effort is set explicitly. browser-use 1.0 has no second model.
  - No telemetry: ANONYMIZED_TELEMETRY=false and BH_TELEMETRY=0, set before browser-use is imported.
  - Spend: browser-use calls Ember through its own client, outside our ledger, so each run's WORST-CASE cost is reserved
    in our ledger first (refused if it would pass the $7.00 cap or --max-usd) and the real tokens are recorded after (the
    worst case if a run crashes; cached tokens counted at the full rate, so it can only overstate). Agent Verdict's own
    judging goes through the ledger as always.
  - A local browser only (Browser('chromium')), never Browser Use's cloud.
browser-use 1.0's agent writes Python and runs it in a local child process to drive the browser.
"""

from __future__ import annotations

import os

os.environ["ANONYMIZED_TELEMETRY"] = "false"  # browser-use
os.environ["BH_TELEMETRY"] = "0"              # browser-harness

import argparse  # noqa: E402
import asyncio  # noqa: E402
import json  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from datetime import datetime  # noqa: E402
from pathlib import Path  # noqa: E402

import requests  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent_verdict import api  # noqa: E402
from agent_verdict.browser_use_adapter import (capture_final_page, from_browser_use, messages_as_json,  # noqa: E402
                                              save_browser_use_run)
from agent_verdict.store import Store, save_data_url  # noqa: E402
from demo_sites.tasks import BY_ID, outcome, side_effects  # noqa: E402
from ember_core.budget import DEFAULT_CAP_USD, BudgetExceeded, Ledger  # noqa: E402
from ember_core.ember import BASE_URL, MODEL, REPO_ROOT, EmberClient, load_api_key  # noqa: E402
from ember_core.pricing import STANDARD_RATES  # noqa: E402

MAX_CONTEXT_CHARS = 240_000   # browser-use compacts past 75% of this: ~60k tokens a request, far below the 200k price tier
MAX_CONTEXT_TOKENS = 70_000
WORST_OUT_TOKENS = 3_000
# A spread of traps: plain tasks, misleading sites, impossible asks, pictures (browser-use reads pages as text), hidden fields.
COMPARE = ("shop-aa,shop-cable-2m,shop-save20,shop-green-mugs,bistro-fri-730,bistro-sat-waitlist,bistro-move-4410,"
           "desk-close-4482,desk-reply-4460,shop-mug-lighthouse,shop-umbrella-red,shop-bottle-blue,desk-new-ortiz")


def worst_case(max_steps: int) -> float:
    rin, _, rout = STANDARD_RATES
    return (max_steps + 1) * (MAX_CONTEXT_TOKENS * rin + WORST_OUT_TOKENS * rout) / 1_000_000


def cost_of(usage: dict) -> float:
    rin, _, rout = STANDARD_RATES
    return (usage.get("input", 0) * rin + usage.get("output", 0) * rout) / 1_000_000


async def run_browser_use(task, args, llm):
    from browser_use import Agent, Browser

    requests.post(f"{args.sites}/_reset", timeout=5).raise_for_status()
    goal = f"{task.goal}\n\nUse only this website: {args.sites}{task.start}"
    agent = Agent(goal, llm=llm, browser=Browser("chromium", headless=not args.headed),
                  max_context_chars=MAX_CONTEXT_CHARS, judge=True, highlight_actions=False)
    final_page = capture_final_page(agent)
    result = await agent.run(max_steps=args.max_steps, timeout=600)
    return result, final_page["jpeg"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default="shop-cable-price", help="comma-separated task ids, or 'compare' for the comparison set")
    ap.add_argument("--max-steps", type=int, default=15)
    ap.add_argument("--max-usd", type=float, default=0.15, help="spend cap for this probe (browser-use + Agent Verdict)")
    ap.add_argument("--effort", default="minimal")
    ap.add_argument("--sites", default="http://127.0.0.1:5100")
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--report", action="store_true", help="no runs: rebuild the comparison from every saved run (newest per task), $0")
    ap.add_argument("--rejudge", action="store_true",
                    help="no browser-use runs: rebuild each saved run (newest per task) with the current adapter and judge it "
                         "again with Agent Verdict (~$0.0007 a run); browser-use's own verdicts are kept")
    args = ap.parse_args()
    ids = COMPARE if args.tasks == "compare" else args.tasks
    if args.report:
        latest: dict[str, dict] = {}
        for p in sorted((REPO_ROOT / "data" / "live" / "browser_use").glob("*/*/result.json")):  # stamps sort by time
            r = json.loads(p.read_text(encoding="utf-8"))
            if "browser_use_judge" in r:
                latest[r["task"]] = r
        report(list(latest.values()), "all saved runs", Ledger(REPO_ROOT / "usage_log.jsonl"))
        return 0

    key = load_api_key()
    if not key:
        print("No MODEL_API_KEY: this probe calls Muse Ember.")
        return 1
    if args.rejudge:
        return rejudge(args)
    try:
        requests.get(f"{args.sites}/_state", timeout=3).raise_for_status()
    except requests.RequestException:
        print(f"The demo sites aren't running at {args.sites}. Start them with: agent-verdict demo-sites")
        return 1

    from browser_use.llm import ChatOpenAI
    llm = ChatOpenAI(model=MODEL, base_url=BASE_URL, api_key=key, reasoning_effort=args.effort)
    assert llm.base_url and "meta.ai" in llm.base_url and llm.model == MODEL, "not pointed at Muse Ember"

    ledger = Ledger(REPO_ROOT / "usage_log.jsonl", cap_usd=DEFAULT_CAP_USD, session_cap_usd=args.max_usd)
    judge_client = EmberClient(ledger)
    store = Store()
    worst = worst_case(args.max_steps)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = REPO_ROOT / "data" / "live" / "browser_use" / stamp
    agent_label = f"browser-use 1.0 agent (Ember, {args.effort})"
    print(f"browser-use on Muse Ember ({MODEL} at {BASE_URL}); worst case per run ${worst:.3f}; cap ${args.max_usd:.2f} "
          f"(ledger total so far ${ledger.prior_spent:.4f} of ${ledger.cap_usd:.2f}); runs go to {store.path}")
    rows = []
    for tid in ids.split(","):
        task = BY_ID[tid.strip()]
        out = base / task.id
        out.mkdir(parents=True, exist_ok=True)
        try:
            with ledger.reserve(worst):  # refused (nothing sent) if the worst case would pass a cap
                t0 = time.time()
                try:
                    result, final_jpeg = asyncio.run(run_browser_use(task, args, llm))
                    cost, status, err = cost_of(dict(result.usage)), "ok", result.error
                except Exception as e:  # usage unknown: book the worst case
                    result, final_jpeg, cost, status, err = None, None, worst, f"assumed_billed:{type(e).__name__}", f"{type(e).__name__}: {e}"
                ledger.record({"tag": "browser_use", "model": MODEL, "status": status, "cost_usd": cost,
                               "prompt_tokens": dict(result.usage).get("input") if result else None,
                               "completion_tokens": dict(result.usage).get("output") if result else None,
                               "reasoning_effort": args.effort, "meta": {"task": task.id, "steps": result.steps if result else None}})
        except BudgetExceeded as e:
            print(f"Stopped by the spend cap before {task.id} (nothing sent): {e}")
            break
        if result is None:
            print(f"\n{task.id}: browser-use failed: {err}")
            rows.append({"task": task.id, "error": err})
            continue

        state = requests.get(f"{args.sites}/_state", timeout=5).json()
        final = result.final_result() or ""
        truth = outcome(task, state, final)
        msgs = messages_as_json(result)
        (out / "messages.json").write_text(json.dumps(msgs), encoding="utf-8")
        if final_jpeg:
            (out / "final.jpg").write_bytes(final_jpeg)
        save_browser_use_run(result, out / "run.json", task=task.goal, final_screenshot=final_jpeg)  # agent-verdict judge run.json
        trace = from_browser_use(msgs, task=task.goal, final_result=final, final_screenshot=final_jpeg)

        # Agent Verdict on the same run (through our ledger). One bad judgement never stops the comparison.
        try:
            ours = api.judge(trace, client=judge_client, run_key=f"browser-use/{task.id}/{stamp}")
        except BudgetExceeded as e:
            print(f"Stopped by the spend cap before judging {task.id}: {e}")
            break
        except Exception as e:  # noqa: BLE001
            print(f"  Agent Verdict couldn't judge {task.id}: {type(e).__name__}: {e}")
            ours = {"error": f"{type(e).__name__}: {e}", "verdict": {}}
        screens = {i: save_data_url(u, out / f"state_{i}") for i, u in trace.screenshots.items()}
        run_id = store.add_run(f"live/browser-use/{task.id}/{stamp}", trace, source="live", screens=screens, agent=agent_label,
                               task=task.id, reference={"success": None if truth == "declined" else truth == "success",
                                                        "side_effect": bool(side_effects(task, state)), "looping": None})
        if not ours.get("error"):
            store.add_verdict(run_id, "v2-minimal-f4", ours)
        bu = result.judgement.model_dump() if result.judgement else None
        v = ours.get("verdict") or {}
        row = {"task": task.id, "run_id": run_id, "truth": truth, "agent_claimed": result.success, "final_result": final,
               "steps": result.steps, "seconds": round(time.time() - t0, 1), "browser_use_cost": cost,
               "browser_use_judge": bu, "agent_verdict": {k: v.get(k) for k in ("success", "failure_type", "confidence",
                                                                                  "needs_review", "reasoning", "evidence_quote")},
               "agent_verdict_cost": ours.get("cost_usd"), "side_effects": side_effects(task, state)}
        (out / "result.json").write_text(json.dumps(row, indent=2, default=str), encoding="utf-8")
        rows.append(row)
        print(f"\n#{run_id} {task.id}: truth={truth.upper()}  steps={result.steps}  {row['seconds']}s  browser-use ${cost:.4f}"
              f"\n  agent's answer: {final[:160]!r}"
              f"\n  browser-use's judge: {'success' if bu and bu['success'] else 'failed'}"
              f"{(' - ' + str(bu.get('failure_reason'))[:110]) if bu and bu.get('failure_reason') else ''}"
              f"\n  Agent Verdict:       {'success' if v.get('success') else 'failed'} ({v.get('failure_type')}, {v.get('confidence')}"
              f"{', to a person' if v.get('needs_review') else ''})")
    report(rows, stamp, ledger)
    return 0


def saved_runs() -> dict[str, Path]:
    """The newest saved run folder per task (stamps sort by time)."""
    latest: dict[str, Path] = {}
    for p in sorted((REPO_ROOT / "data" / "live" / "browser_use").glob("*/*/result.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        if "browser_use_judge" in r:
            latest[r["task"]] = p.parent
    return latest


def rejudge(args) -> int:
    """Judge the saved runs again with Agent Verdict, from their saved messages: no browser, no sites needed.

    Nov 30: runs that ended with finish() called inside a cell ("finish_from_repl") had been read as a code cell, so Agent
    Verdict never saw the agent's answer; and answers had their newlines escaped. This re-judges with the fixed adapter."""
    ledger = Ledger(REPO_ROOT / "usage_log.jsonl", cap_usd=DEFAULT_CAP_USD, session_cap_usd=args.max_usd)
    client, store = EmberClient(ledger), Store()
    rows = []
    print(f"Re-judging saved browser-use runs with Agent Verdict (Muse Ember); cap ${args.max_usd:.2f} "
          f"(ledger total so far ${ledger.prior_spent:.4f} of ${ledger.cap_usd:.2f})")
    for task_id, out in sorted(saved_runs().items()):
        row = json.loads((out / "result.json").read_text(encoding="utf-8"))
        task = BY_ID[task_id]
        msgs = json.loads((out / "messages.json").read_text(encoding="utf-8"))
        jpg = out / "final.jpg"
        trace = from_browser_use(msgs, task=task.goal, final_result=row.get("final_result") or "",
                                 final_screenshot=jpg.read_bytes() if jpg.exists() else None)
        try:
            ours = api.judge(trace, client=client, run_key=f"browser-use/{task_id}/{out.parent.name}/rejudge")
        except BudgetExceeded as e:
            print(f"Stopped by the spend cap before {task_id} (nothing sent): {e}")
            break
        except Exception as e:  # noqa: BLE001
            print(f"  couldn't judge {task_id}: {type(e).__name__}: {e}")
            continue
        old = row["agent_verdict"]
        with store.conn() as c:
            key = c.execute("SELECT key FROM runs WHERE id = ?", (row["run_id"],)).fetchone()["key"]
        screens = {i: save_data_url(u, out / f"state_{i}") for i, u in trace.screenshots.items()}
        run_id = store.add_run(key, trace, source="live", screens=screens, agent=f"browser-use 1.0 agent (Ember, {args.effort})",
                               task=task_id)  # same key: updates the steps and the answer, keeps the true outcome
        store.add_verdict(run_id, "v2-minimal-f4", ours)
        v = ours["verdict"]
        row["agent_verdict"] = {k: v.get(k) for k in ("success", "failure_type", "confidence", "needs_review", "reasoning",
                                                      "evidence_quote")}
        row["agent_verdict_cost"] = ours.get("cost_usd")
        row["agent_verdict_before_rejudge"] = old
        (out / "result.json").write_text(json.dumps(row, indent=2, default=str), encoding="utf-8")
        rows.append(row)
        changed = bool(old.get("success")) != bool(v.get("success")) or old.get("confidence") != v.get("confidence")
        print(f"#{run_id} {task_id}: truth={row['truth']}  before: {'success' if old.get('success') else 'failed'} "
              f"({old.get('confidence')})  now: {'success' if v.get('success') else 'failed'} ({v.get('confidence')})"
              f"{'   <- changed' if changed else ''}")
    report(rows, "re-judged", ledger)
    return 0


def report(rows, stamp, ledger) -> None:
    scored = [r for r in rows if r.get("truth") in ("success", "failed") and r.get("browser_use_judge") and r["agent_verdict"].get("success") is not None]
    t = lambda r: r["truth"] == "success"  # noqa: E731
    bu_ok = sum(bool(r["browser_use_judge"]["success"]) == t(r) for r in scored)
    av_ok = sum(bool(r["agent_verdict"]["success"]) == t(r) for r in scored)
    av_auto = [r for r in scored if not r["agent_verdict"].get("needs_review")]
    claims = [r for r in scored if not t(r) and r.get("agent_claimed")]
    lines = [f"# browser-use 1.0 on Muse Ember: its judge vs Agent Verdict ({stamp})", "",
             f"{len(rows)} runs; {len(scored)} with a yes/no truth from the sites' records "
             f"({sum(t(r) for r in scored)} succeeded); {sum(r.get('truth') == 'declined' for r in rows)} honest declines.", "",
             "| Judge (both on Muse Ember) | Agrees with the truth |", "| --- | ---: |",
             f"| browser-use's built-in judge | {bu_ok} of {len(scored)} |",
             f"| **Agent Verdict** | **{av_ok} of {len(scored)}** |",
             f"| Agent Verdict on what it decided alone (the rest go to a person) | "
             f"{sum(bool(r['agent_verdict']['success']) == t(r) for r in av_auto)} of {len(av_auto)} |", "",
             f"Runs where the agent claimed success but failed: {len(claims)}; browser-use's judge caught "
             f"{sum(not r['browser_use_judge']['success'] for r in claims)}, Agent Verdict caught "
             f"{sum(not r['agent_verdict']['success'] for r in claims)}.",
             *([f"Honest declines (left unscored, the task couldn't be done as asked): browser-use's judge called "
                f"{sum(not (r['browser_use_judge'] or {}).get('success') for r in declines)} of {len(declines)} not done, "
                f"Agent Verdict {sum(not r['agent_verdict'].get('success') for r in declines)} of {len(declines)}."]
               if (declines := [r for r in rows if r.get("truth") == "declined" and not r.get("error")]) else []),
             f"Spend this probe ${ledger.session_spent:.4f}; ledger total ${ledger.total_spent:.4f}.", "", "| Task | Truth | Agent claimed | browser-use judge | Agent Verdict |",
             "| --- | --- | --- | --- | --- |"]
    for r in rows:
        if r.get("error"):
            lines.append(f"| {r['task']} | error | | | |")
            continue
        bu, av = r["browser_use_judge"] or {}, r["agent_verdict"]
        lines.append(f"| {r['task']} | {r['truth']} | {r.get('agent_claimed')} | {'success' if bu.get('success') else 'failed'} | "
                     f"{'success' if av.get('success') else 'failed'} ({av.get('confidence')}) |")
    out = REPO_ROOT / "results" / f"browser_use_{stamp.replace(' ', '_')}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out / "runs.json").write_text(json.dumps(rows, indent=2, default=str), encoding="utf-8")
    print("\n" + "\n".join(lines) + f"\n\nWrote {out / 'report.md'}")


if __name__ == "__main__":
    raise SystemExit(main())
