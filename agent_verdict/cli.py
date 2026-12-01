"""The agent-verdict command.

  agent-verdict judge run.json [more.json ...] [--dry-run] [--max-usd 0.05] [--json] [--save]
  agent-verdict seed-arb [--split test]        # load cached benchmark verdicts into the store ($0)
  agent-verdict serve [--allow-spend --max-usd 0.10] [--dry-run]

Judging calls Muse Ember (about $0.001 per run); every call is capped by --max-usd for this command
and by the ledger's $7.00 total cap. --dry-run uses a mock and costs nothing.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ember_core.budget import BudgetExceeded

from . import api

MARK = {"yellow": "[YELLOW] Needs review", "green": "[GREEN]  Succeeded", "red": "[RED]    Failed"}


def _print_verdict(path: Path, trace, res: dict) -> None:
    v = res["verdict"]
    f = api.flag(v)
    print(f"\n{path.name}  {MARK[f]}")
    print(f"  Goal: {trace.goal[:160]}")
    lean = "succeeded" if v["success"] else f"failed ({v['failure_type']})"
    print(f"  Judge: {lean}, confidence {v['confidence']}"
          + (", claimed success" if v.get("claimed_success") else ""))
    if v.get("side_effect"):
        print(f"  Side effect (hint): {v.get('side_effect_detail') or 'yes'}")
    if v.get("looping"):
        print("  Looping: yes")
    print(f"  Evidence: step {v.get('evidence_step')}, screenshot {v.get('evidence_screenshot') or '-'}: "
          f"\"{(v.get('evidence_quote') or '')[:200]}\"")
    print(f"  Reasoning: {v.get('reasoning', '')}")
    print(f"  Cost ${res.get('cost_usd', 0):.5f}, {res.get('latency_s', 0):.1f}s, screenshots {res.get('frames')}")


def cmd_judge(args) -> int:
    client = api.make_client(dry_run=args.dry_run, max_usd=args.max_usd)
    if args.dry_run:
        print("DRY RUN: mock Ember, verdicts are placeholders, $0.")
    store = None
    if args.save:
        from .store import Store
        store = Store(args.db) if args.db else Store()
    out, rc = [], 0
    for p in map(Path, args.files):
        try:
            trace = api.load_trace(p)
            res = api.judge(trace, client=client, effort=args.effort, frames=args.frames, run_key=str(p))
        except BudgetExceeded as e:
            print(f"\nStopped: spend cap reached, nothing sent for {p.name} or later files. {e}", file=sys.stderr)
            return 2
        except (OSError, ValueError) as e:
            print(f"\n{p}: {e}", file=sys.stderr)
            rc = 1
            continue
        if res.get("error"):
            print(f"\n{p.name}: {res['error']}", file=sys.stderr)
            rc = 1
            continue
        if store is not None:
            from .store import save_data_url
            from .server import screens_dir
            key = f"cli/{p.resolve().as_posix()}"
            safe = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in p.stem)
            folder = screens_dir(store) / safe
            screens = {i: save_data_url(u, folder / f"state_{i}") for i, u in trace.screenshots.items()}
            if trace.final_screenshot and trace.n_states - 1 not in screens:
                screens[trace.n_states - 1] = save_data_url(trace.final_screenshot,
                                                            folder / f"state_{trace.n_states - 1}")
            run_id = store.add_run(key, trace, source="generic", screens=screens)
            store.add_verdict(run_id, f"v2-{args.effort}-f{args.frames}" + ("-dryrun" if args.dry_run else ""), res)
        out.append({"file": str(p), "flag": api.flag(res["verdict"]), **res["verdict"],
                    "cost_usd": res.get("cost_usd")})
        if not args.json:
            _print_verdict(p, trace, res)
    if args.json:
        print(json.dumps(out, indent=2))
    led = client.ledger
    print(f"\nSpent ${led.session_spent:.4f} this command; total ${led.total_spent:.4f} of the ${led.cap_usd:.2f} cap.",
          file=sys.stderr)
    return rc


def cmd_seed(args) -> int:
    from .seed_arb import seed
    from .store import Store
    store = Store(args.db) if args.db else Store()
    print("Reading cached runs from disk (about 1 to 5 minutes for the test split; no network, $0)...", flush=True)
    counts = seed(store, split=args.split, variant=args.variant, limit=args.limit, progress=True)
    print(f"Loaded {counts['added']} runs into {store.path} "
          f"(skipped: {counts['no_prompt']} not downloaded, {counts['no_verdict']} without a usable verdict). $0.")
    s = store.summary()
    print(f"Queue: {s['to_review']} need review; {s['auto_decided']} decided by the judge; flags {s['flags']}")
    return 0


def cmd_serve(args) -> int:
    import uvicorn

    from .server import create_app
    from .store import Store
    store = Store(args.db) if args.db else Store()
    app = create_app(store, allow_spend=args.allow_spend, max_usd=args.max_usd, dry_run=args.dry_run)
    mode = ("judging ON (mock, $0)" if args.dry_run else
            f"judging ON, capped at ${args.max_usd:.2f} for this session" if args.allow_spend else
            "judging OFF (read, review and import only, $0)")
    print(f"Agent Verdict on http://{args.host}:{args.port}  ({mode}); API docs at /docs")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


def cmd_demo_sites(args) -> int:
    import uvicorn

    from demo_sites.app import app
    print(f"Demo sites on http://{args.host}:{args.port}: /shop (Lakeshore Supply), /bistro (Harbor Bistro), "
          f"/desk (Northpoint Help Desk). Data resets on restart or POST /_reset.")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


DEMO_TASKS = "shop-aa,shop-lamp,bistro-fri-730"


def demo_summary(*, replay: bool, dry_run: bool, has_key: bool, loaded: int, streaming: int, to_review: int,
                 tasks: str | None, max_usd: float) -> list[str]:
    """What the demo is about to show, in three lines, so nobody has to read the README to know."""
    if replay:
        mode = "Mode: replay of recorded runs (real agent runs, real Muse Ember verdicts), no API key needed, $0"
    elif dry_run:
        mode = "Mode: dry run (mock Ember instead of the real judge), $0"
    else:
        mode = f"Mode: live (API key found): the Ember agent runs now, capped at ${max_usd:.2f}"
    runs = f"{loaded} recorded runs loaded"
    if streaming:
        runs += f"; {streaming} more will arrive one by one on the Live page"
    if tasks:
        runs += f"; new tasks start now ({tasks.replace(',', ', ')}), each judged on the Live page as it finishes"
    queue = f"{to_review} run{'' if to_review == 1 else 's'} need{'s' if to_review == 1 else ''} a person now: open the Review queue."
    if replay:
        queue += (" Run without --replay to also run the agent live." if has_key
                  else " Put MODEL_API_KEY in .env to also run the agent live (about $0.01).")
    return ["", mode, runs + ".", queue, ""]


def cmd_demo(args) -> int:
    """Everything in one terminal: the demo sites, the app, the browser on the home page, and either a few live
    agent runs (needs MODEL_API_KEY) or a replay of recorded runs (no key, $0). Ctrl+C stops it all."""
    import subprocess
    import threading
    import time
    import webbrowser

    import uvicorn

    from demo_sites.app import app as sites_app
    from ember_core.ember import REPO_ROOT

    from ember_core.ember import load_api_key

    from .server import create_app
    from .store import Store

    has_key = bool(load_api_key())
    if not (args.replay or args.dry_run or has_key):
        args.replay = True
    # The demo has its own databases, so it never mixes with your other runs (or the benchmark runs `serve` shows).
    # Every mode starts from the same 72 recorded runs; the live and mock modes then add new agent runs on top.
    app_dir = REPO_ROOT / "data" / "app"
    if args.replay:
        db = app_dir / "replay.db"
        for f in (db, db.with_name("replay.db-wal"), db.with_name("replay.db-shm")):
            f.unlink(missing_ok=True)  # a fresh replay every time
    else:
        db = app_dir / ("dry_run.db" if args.dry_run else "demo.db")  # kept: your live runs and reviews stay
    store = Store(db)

    def start(name, app, port):
        print(f"Starting {name} on port {port}...", flush=True)
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
        threading.Thread(target=server.run, daemon=True).start()
        deadline = time.monotonic() + 60  # a cold first start can take a while on a slow disk
        while time.monotonic() < deadline:
            if server.started:
                return
            time.sleep(0.2)
        raise SystemExit(f"{name} didn't start on port {port} within 60 s: is something else using that port? "
                         "(stop other agent-verdict windows, or pass --port / --sites-port)")

    start("the demo sites", sites_app, args.sites_port)
    note = None if args.replay else ("Recorded runs, plus new runs from the agent (mock Ember, $0)" if args.dry_run
                                     else "Recorded runs, plus new runs from the Ember agent, judged by Muse Ember as they finish")
    start("the app", create_app(store, replay=args.replay, live_note=note), args.port)
    url = f"http://127.0.0.1:{args.port}/"
    print(f"Demo sites: http://127.0.0.1:{args.sites_port}   App: {url}   (Live page: {url}#/live)", flush=True)

    from .replay import load, stream
    loaded, rest = load(store, everything=not args.replay)  # in before the browser opens, so no page starts empty
    run_agent = not args.replay and args.tasks.lower() != "none"
    for line in demo_summary(replay=args.replay, dry_run=args.dry_run, has_key=has_key, loaded=loaded, streaming=len(rest),
                             to_review=store.summary()["to_review"], tasks=args.tasks if run_agent else None,
                             max_usd=args.max_usd):
        print(line, flush=True)
    if rest:
        threading.Thread(target=stream, args=(store, rest), kwargs={"log": lambda m: print(m, flush=True)},
                         daemon=True).start()
    if not args.no_browser:
        webbrowser.open(url)  # the home page: the story first

    if run_agent:
        cmd = [sys.executable, str(REPO_ROOT / "scripts" / "live_demo.py"), "--tasks", args.tasks,
               "--attempts", str(args.attempts), "--max-usd", str(args.max_usd), "--sites", f"http://127.0.0.1:{args.sites_port}",
               "--db", str(db)]
        cmd += ["--text-only"] * args.text_only + ["--headed"] * args.headed + ["--dry-run"] * args.dry_run
        print(f"\nRunning the agent ({'mock Ember, $0' if args.dry_run else f'capped at ${args.max_usd:.2f}'})...\n", flush=True)
        subprocess.run(cmd, check=False)
    print(f"\nRunning: {url} (home), {url}#/review, {url}#/live and {url}#/results. Press Ctrl+C to stop.", flush=True)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("Stopped.")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="agent-verdict", description="Muse Ember judge for AI agent runs")
    sub = ap.add_subparsers(dest="cmd", required=True)

    j = sub.add_parser("judge", help="judge run files (generic JSON or AgentRewardBench prompt)")
    j.add_argument("files", nargs="+")
    j.add_argument("--effort", default=api.DEFAULT_EFFORT)
    j.add_argument("--frames", type=int, default=api.DEFAULT_FRAMES)
    j.add_argument("--max-usd", type=float, default=0.05, help="spend cap for this command (default $0.05)")
    j.add_argument("--dry-run", action="store_true", help="mock Ember, $0")
    j.add_argument("--json", action="store_true", help="print verdicts as JSON")
    j.add_argument("--save", action="store_true", help="also add the runs and verdicts to the review queue")
    j.add_argument("--db")
    j.set_defaults(fn=cmd_judge)

    s = sub.add_parser("seed-arb", help="load cached AgentRewardBench verdicts into the store ($0)")
    s.add_argument("--split", default="test", choices=["dev", "test", "all"])
    s.add_argument("--variant", default="v2-minimal-f4")
    s.add_argument("--limit", type=int)
    s.add_argument("--db")
    s.set_defaults(fn=cmd_seed)

    v = sub.add_parser("serve", help="run the local backend for the review UI")
    v.add_argument("--host", default="127.0.0.1")
    v.add_argument("--port", type=int, default=8000)
    v.add_argument("--allow-spend", action="store_true", help="allow POST /api/runs/{id}/judge to call Ember")
    v.add_argument("--max-usd", type=float, default=0.10, help="spend cap for this server session")
    v.add_argument("--dry-run", action="store_true", help="judge endpoint uses mock Ember ($0)")
    v.add_argument("--db")
    v.set_defaults(fn=cmd_serve)

    d = sub.add_parser("demo-sites", help="run the local demo sites the live agent works on")
    d.add_argument("--host", default="127.0.0.1")
    d.add_argument("--port", type=int, default=5100)
    d.set_defaults(fn=cmd_demo_sites)

    m = sub.add_parser("demo", help="one command: demo sites + app + browser + a few live agent runs")
    m.add_argument("--tasks", default=DEMO_TASKS,
                   help=f"task ids, or all|standard|hard|visual|forms, or none to just browse (default {DEMO_TASKS})")
    m.add_argument("--attempts", type=int, default=1)
    m.add_argument("--max-usd", type=float, default=0.05, help="spend cap for the agent runs (default $0.05)")
    m.add_argument("--text-only", action="store_true", help="the agent setting without screenshots")
    m.add_argument("--headed", action="store_true", help="show the agent's browser")
    m.add_argument("--dry-run", action="store_true", help="mock Ember, $0 (uses a separate database)")
    m.add_argument("--replay", action="store_true",
                   help="play back recorded real runs and verdicts: no API key, $0 (the default when there is no key)")
    m.add_argument("--no-browser", action="store_true")
    m.add_argument("--port", type=int, default=8000)
    m.add_argument("--sites-port", type=int, default=5100)
    m.set_defaults(fn=cmd_demo)

    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
