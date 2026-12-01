"""The replay bundle that ships in the repo plays back cleanly with no API key ($0)."""

from agent_verdict.replay import load_bundle, play
from agent_verdict.store import Store


def test_bundle_plays_back_into_a_fresh_store(tmp_path):
    runs = load_bundle()
    streamed = sorted(r["stream_order"] for r in runs if r["stream_order"] is not None)
    assert len(runs) >= 50 and streamed == list(range(len(streamed))) and len(streamed) >= 8  # each arrives once, in order
    assert sum(r["agent"].startswith("browser-use") for r in runs) >= 13                      # another team's agent is in it
    store = Store(tmp_path / "replay.db")
    n = play(store, judging_s=0, gap_s=0, log=lambda m: None)
    assert n == len(runs)
    s = store.summary()
    assert s["judged"] == len(runs) and s["to_review"] >= 1
    live = store.recent(limit=200)
    assert len(live) == len(runs) and all(x["flag"] for x in live)
    # every screenshot the bundle names is on disk, and the review screen can serve it
    for x in live[:10]:
        run = store.run(x["id"])
        assert run["screens"] and all(store.screen_path(run["id"], i).exists() for i in run["screens"])
    # the caught false claims are in it: the agent claimed success, the site's records say it failed, the judge said failed
    caught = [r for r in runs if r["reference"]["success"] is False and r["result"]["verdict"]["claimed_success"]
              and not r["result"]["verdict"]["success"]]
    assert len(caught) >= 3
    assert store.featured() is not None


def test_live_demo_starts_from_every_recorded_run(tmp_path):
    # with a key, `agent-verdict demo` loads all recorded runs first, so no page starts empty; loading again (the next
    # session, same demo database) updates the same runs instead of duplicating them
    from agent_verdict.replay import load
    store = Store(tmp_path / "demo.db")
    n, rest = load(store, everything=True)
    assert n == len(load_bundle()) and rest == []
    assert load(store, everything=True)[0] == n and store.summary()["judged"] == n
    assert store.summary()["to_review"] >= 1 and store.featured() is not None   # the home page's flagged run is there


def test_demo_summary_says_what_is_running():
    from agent_verdict.cli import demo_summary
    replay = " ".join(demo_summary(replay=True, dry_run=False, has_key=False, loaded=62, streaming=10, to_review=3,
                                   tasks=None, max_usd=0.05))
    assert "replay" in replay and "$0" in replay and "10 more" in replay and "3 runs need a person" in replay
    assert "MODEL_API_KEY" in replay
    live = " ".join(demo_summary(replay=False, dry_run=False, has_key=True, loaded=72, streaming=0, to_review=4,
                                 tasks="shop-aa,shop-lamp", max_usd=0.05))
    assert "live" in live and "$0.05" in live and "72 recorded runs" in live and "shop-aa, shop-lamp" in live
    assert "MODEL_API_KEY" not in live


def test_public_files_carry_no_home_folder():
    # browser-use writes its temp workspace (under the user's home folder) into prompts and output; the bundle is public
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    name = re.escape(Path.home().name)
    sep = r"(?:\\+|/)"  # backslashes (raw or JSON-escaped) or a slash
    pat = re.compile(r"(?i)" + sep + "(?:users|home)" + sep + name + r"(?![a-z0-9_])")
    for f in (root / "demo_replay" / "runs.json", root / "examples" / "browser_use_run.json"):
        assert not pat.search(f.read_text(encoding="utf-8")), f
