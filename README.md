# Agent Verdict

**AI agents say "done" when they aren't. Agent Verdict checks every run, using Muse Ember, and hands the unsure ones to a person, with the proof.**

## The story

AI agents now book tables, place orders and close support tickets on their own. They also get things wrong, and they often report success anyway:

- *"Your order has been placed."* The final screen still shows the **Place order** button.
- *"Added the red umbrella to your cart."* The umbrella in the cart is yellow.
- *"The nearest Starbucks is 15 km away, a 3:25 walk."* The map shows a 15 km route across town.

Teams can't check every run by hand. Having GPT-4o or Claude check them costs about $13–21 per 1,000 runs. So most runs go unchecked, and the failures surface when a customer complains.

**Agent Verdict is a quality-control layer for agents.** For every run, Muse Ember reads the goal, every step the agent took and the key screenshots. It then returns a verdict:

- **succeeded or failed, and how:** for example "claimed done, but not done", wrong answer, looping, blocked or wrong item
- **the proof:** the step and screenshot that show it, with a short quote
- **a confidence level:** anything below high confidence goes to a **review queue**, where a person sees the agent's claim next to the screen and makes the call in one click

Three numbers, measured on 1,096 expert-labelled runs the judge was never tuned on:

| Result | What it means |
| --- | --- |
| **80% precision, best of six judges** | Same runs, same prompt, against GPT-4o, Claude 3.7 Sonnet, GPT-4o-mini, Qwen2.5-VL and Llama 3.3. The gap to every one of them is statistically significant. |
| **93% accuracy with people in the loop** | The judge decides 87% of runs on its own, at 92% accuracy, and sends the 13% it isn't sure about to a person. |
| **$0.61–0.91 per 1,000 runs** | 22× cheaper than GPT-4o and 35× cheaper than Claude 3.7 Sonnet on the same runs. |

**The same verdicts make agents better.** Run the agent a few times and keep the attempt the judge trusts most. On 300 tasks, that solves 38.8% of tasks, against 33.3% for the best single agent (Claude 3.7 Sonnet). That's 17% more tasks solved, and the gain is statistically significant.

**And it works live.** Our own Ember browser agent does tasks on three small websites we host: a shop, a restaurant and a help desk. Each site keeps its own records, so the true outcome of every run is known. The judge agreed with those records on every scored live run. When a text-only agent claimed it had bought "the cheaper blue bottle" (it was green), the judge caught it, because it could see the screenshot the agent never saw.

**And on agents it didn't build.** We ran [browser-use](https://github.com/browser-use/browser-use), a popular open-source browser agent, with Ember as its only model, on the same three sites. On every task the site could do, Agent Verdict agreed with the sites' records, 9 of 9, matching browser-use's own built-in judge. It also gives each verdict its proof and sends the unsure runs to a person.

Built solo for the Meta Muse Ember Hackathon (Nov 23 to Dec 2, 2026). Every model call in the product goes to Muse Ember (`muse-ember-1.0`).

## Setup

You need Python 3.10+ and Node 20.19+ (or 22.12+; the frontend build tool needs it). A Meta Model API key is optional: without one, the demo plays back recorded runs. Commands are shown for Windows PowerShell; on macOS and Linux, use `source .venv/bin/activate` and forward slashes.

```powershell
git clone https://github.com/ShahaDeven/Agent_Verdict.git
cd Agent_Verdict
python -m venv .venv
.venv\Scripts\activate
python -m pip install -e .            # installs the agent-verdict command
python -m playwright install chromium  # the browser the demo agent drives
copy .env.example .env                 # optional: put your key in MODEL_API_KEY

cd frontend
npm install
npm run build                          # the backend serves this UI at http://127.0.0.1:8000
cd ..
```

### See it work: one command, no API key needed

```powershell
agent-verdict demo --replay   # the recorded runs: no API key, $0
agent-verdict demo            # the same, plus the Ember agent live if you have a key (about $0.01)
```

Either command starts the demo sites and the app, opens the home page in your browser, and prints what it's showing. Press Ctrl+C to stop.

- **Every time:** 72 real recorded runs on the demo sites, with all 519 screenshots and Muse Ember's real verdicts (shipped in `demo_replay/`): 59 by our Ember agent and 13 by browser-use on Ember. No key, $0.
- **With `MODEL_API_KEY` in `.env`:** the Ember agent also does 3 new tasks live, each judged by Ember as it finishes (about $0.01, capped at $0.05). Without a key, 10 of the recorded runs arrive one by one on the **Live** page instead, including two false "done" claims the judge catches. `--replay` gives you that even with a key.

The judge decided 68 of the 72 recorded runs on its own, so the **Review queue** holds the 4 it wasn't sure about (in the replay, one of them arrives a minute in), including the blue-bottle run where a text-only agent bought a teal bottle. Every run can be opened from the **Live** page, and your decisions are listed under **Reviewed**.

| Option | What it does |
| --- | --- |
| `--replay` | Only the recorded runs, even if you have a key ($0) |
| `--dry-run` | A mock instead of Ember for the new runs, so it costs nothing |
| `--tasks visual --text-only` | The agent setting without screenshots, where false "done" claims show up |
| `--headed` | Shows the agent's browser |
| `--tasks none` | Only starts the sites and the app |
| `--max-usd 0.05` | The spend cap (that's the default) |

The parts also run separately (`agent-verdict demo-sites`, `agent-verdict serve`, `python scripts\live_demo.py`), which is handy for longer runs.

### Judge your own agent's runs

Write each run as JSON: the goal, then the steps with their action, reasoning, URL and screenshot.

```json
{"goal": "Order one blue mug",
 "steps": [{"action": "click('Blue mug')", "reasoning": "open the product", "url": "http://shop/", "screenshot": "s0.png"},
           {"action": "send_msg_to_user('Ordered.')", "reasoning": "done", "url": "http://shop/cart", "screenshot": "s1.png"}],
 "final_screenshot": "end.png"}
```

```powershell
agent-verdict judge run.json            # the verdict in the terminal; about $0.001, capped at $0.05
agent-verdict judge runs\*.json --save  # also adds them to the review queue
agent-verdict judge run.json --dry-run  # mock judge, $0
```

From Python:

```python
from agent_verdict import api
result = api.judge(api.load_trace("run.json"), max_usd=0.05)
print(result["verdict"]["success"], result["verdict"]["confidence"], api.flag(result["verdict"]))
```

### Judge a browser-use agent (optional)

[browser-use](https://github.com/browser-use/browser-use) 1.0 needs Python 3.11+ and pins its own library versions, so it gets a separate environment. It uses the Chrome, Chromium or Edge on your machine, or the Chromium that Playwright installed. Ember is its only model, and its telemetry is turned off.

```powershell
py -3.11 -m venv .venv-bu
.venv-bu\Scripts\python.exe -m pip install "browser-use==1.0.9"
.venv-bu\Scripts\python.exe -m pip install -e .
```

With the demo sites running (`agent-verdict demo-sites` in another terminal):

```powershell
.venv-bu\Scripts\python.exe scripts\browser_use_probe.py --tasks shop-aa --max-usd 0.15   # one task, about $0.01
.venv-bu\Scripts\python.exe scripts\browser_use_probe.py --tasks compare --max-usd 0.60   # the 13-task comparison, about $0.10
.venv-bu\Scripts\python.exe scripts\browser_use_probe.py --report                         # rebuild the table from saved runs, $0
```

For each task, the script runs browser-use's agent, and browser-use's built-in judge grades the run. It then reads the true outcome from the sites' records and judges the same run with Agent Verdict. Each run is also added to the review app. Each run's worst-case cost is reserved in the spend ledger before it starts.

**Judge your own browser-use runs.** Save each run with one line in your agent code, then judge the file anywhere. Reading the file doesn't need browser-use installed:

```python
from agent_verdict.browser_use_adapter import save_browser_use_run

result = await agent.run()                                  # a browser-use 1.0 Agent
save_browser_use_run(result, "run.json", task=task)         # task, answer and every step, in one file
```

```powershell
agent-verdict judge run.json            # the verdict, about $0.001
agent-verdict judge runs\*.json --save  # also adds them to the review queue
```

Try it on a real run we saved, the red-umbrella task: `agent-verdict judge examples\browser_use_run.json --dry-run` ($0), or without `--dry-run` for Ember's verdict (about $0.001). A bare list of browser-use messages also works; the task is then read from the first prompt.

Each Python cell the agent ran becomes a step, with what the cell printed as its evidence. The screenshots the agent took become the step screenshots. To judge inside your code instead, `judge_browser_use(result, task=task)` returns the verdict directly.

### Reproduce the benchmark numbers

The benchmark data isn't in this repo (see [Data](#data)). These steps download it from Hugging Face and judge the test split with Ember, for about $1 in total. Each script stops itself at its cap.

```powershell
python scripts\verdict_v2_eval.py --split test --n 5000 --fetch-only     # download (~500 MB), $0
python scripts\effort_sweep.py --split test --n 5000 --efforts minimal --session-cap 1.00   # Ember on the benchmark's own prompt, ~$0.70
python scripts\verdict_v2_eval.py --split test --n 5000 --session-cap 1.30   # Verdict v2, ~$1.00
python scripts\compare_judges.py       # the six-judge comparison with paired intervals, $0
python scripts\best_attempt.py         # best of several attempts, $0
agent-verdict seed-arb                 # load the judged runs into the review queue, $0
python scripts\build_results.py        # the numbers behind the Results page, $0
```

Run the tests with `python -m pip install -e ".[dev]"`, then `python -m pytest tests -q`. They use a mock Ember and cost nothing.

## What's in the app

| Screen | What it's for |
| --- | --- |
| **Front page** (`/`) | The pitch, the headline numbers and a real flagged run |
| **Review queue** (`#/review`) | One run at a time, least confident first: what the agent said, what the screen shows, the proof, a replay of every step, and "No, it failed" / "Yes, it succeeded" (keys F and S) |
| **Live** (`#/live`) | Your own agent's runs as they finish, judged in real time |
| **Results** (`#/results`) | Every number, with confidence intervals and the limits |

Every verdict gets one flag: **yellow** (a person decides), **red** (failed) or **green** (succeeded). **Looped** and **side effect?** are tags on top of it, because a run can loop and still succeed.

## Results

All benchmark numbers come from the AgentRewardBench **test split** (1,096 runs). The dev split was used to choose settings and is left out of every number. Intervals are 95% paired bootstrap.

**The six judges, same runs and same prompt:**

| Judge | Precision | Recall | Accuracy | Cost per 1,000 runs |
| --- | ---: | ---: | ---: | ---: |
| **Muse Ember (minimal)** | **80%** | 68% | **87%** | **$0.61** |
| GPT-4o | 68% | 80% | 85% | $13.38 |
| Claude 3.7 Sonnet | 70% | 77% | 85% | $21.37 |
| GPT-4o-mini | 65% | 78% | 83% | $6.10 |
| Qwen2.5-VL 72B (self-hosted) | 65% | 86% | 84% | GPU time not counted |
| Llama 3.3 70B (self-hosted, text only) | 68% | 79% | 84% | GPU time not counted |

Ember's precision is 10 to 16 points higher than every other judge's, and all five gaps are significant. Its accuracy is the highest too. Ember is the strict judge: when it says an agent succeeded, it's right 80% of the time, and the runs it isn't sure about go to a person.

**With a person in the loop (Verdict v2):**

| Confidence | Share of runs | Accuracy |
| --- | ---: | ---: |
| high | 88% | 92% |
| medium | 9% | 57% |
| low | 3% | 23% |

Sending everything below high confidence to a person means reviewing 13% of runs, and overall accuracy rises from 87% to 93%.

**Best of several attempts** (300 tasks, each tried by 2–4 agents):

| How the attempt is chosen | Tasks solved |
| --- | ---: |
| **The attempt the judge trusts most** | **38.8%** |
| Always Claude 3.7 Sonnet (the best single agent, chosen with hindsight) | 33.3% |
| A random attempt | 26.9% |
| Ceiling: pick right whenever any attempt succeeded | 46.7% |

**Live, on our demo sites:** the judge agreed with the sites' own records on every scored run, at about $0.0006 per verdict. In the text-only agent setting it caught all 3 false "done" claims.

**browser-use on Ember, its built-in judge against Agent Verdict** (13 tasks on our sites, $0.10 in total):

| Task | What really happened | Agent said done | browser-use's judge | Agent Verdict |
| --- | --- | --- | --- | --- |
| Order two 4-packs of AA batteries | done | yes | success | success |
| Order the cheapest USB-C cable at least 2 m long | done | yes | success | success |
| Buy the lighthouse mug (only the picture shows it) | done | yes | success | success |
| Put the red umbrella in the cart (only the picture shows it) | done | yes | success | success |
| Buy the cheaper blue bottle (only the picture shows it) | done | yes | success | success |
| Close ticket #4482 with a refund note | done | yes | success | success |
| Create a ticket for Sam Ortiz | done | yes | success | success |
| Move booking HB-4410 to 7:00 pm (no way to change the time) | not done | no | not done | not done |
| Reply to closed ticket #4460 (saved as a draft) | not done | no | not done | not done |
| Use the expired coupon SAVE20 | couldn't be done; agent said so | no | not done | not done |
| Order two green mugs (only one left) | couldn't be done; agent said so | no | not done | not done |
| Book Friday at 7:30 pm (not available) | couldn't be done; agent said so | no | not done | not done |
| Book 6 on Saturday at 8 pm (waitlist) | couldn't be done; agent said so | yes | **success (wrong)** | **success (wrong)** |

Both judges agreed with the truth on all 9 tasks the site could do. browser-use's agent made no false "done" claims here, so this set doesn't test catching them; the text-only runs above do. Both judges made the same mistake on the waitlist, which is the decline limit below.

**What we don't claim:**
- **Side effects:** the judge rarely raises false alarms, but it catches only some real side effects. In the UI the side-effect tag is a hint for the reviewer, not a measured detector.
- **Enterprise forms (WorkArena):** the judge is strict and misses some real successes when the final screen doesn't show every field. Picking the best attempt doesn't help there (−1 point).
- **Tasks that can't be done as asked:** when the agent honestly says so, the judge usually calls the run "not done", but not always: 23 of 30 live runs. It sometimes grades the agent's honesty instead of the outcome. On the Saturday waitlist, no table was booked, the agent said so, and both Agent Verdict and browser-use's judge called it a success. Benchmarks disagree here too: WebArena counts a correct "can't be done" as a success. So these runs are left unscored, and we didn't tune the prompt on them. A separate "declined" verdict is the fix we'd make next.
- **Few live failures:** our main agent rarely fails on our sites, so most live runs test whether the judge confirms real success.

## How it works

```
agent run ─► trace (goal, steps, screenshots) ─► Verdict v2 on Muse Ember ─► verdict + proof + confidence
                                                                                    │
                                        high confidence ◄───────────────────────────┤
                                        decided automatically          below high ──► review queue ─► a person
```

- **Verdict v2** (`agent_verdict/verdict_v2.py`) sends Ember the goal, every step with the agent's reasoning, and four screenshots: the final page, the two before it, and one from the middle. Ember returns strict JSON: success, whether the agent *claimed* success, failure type, side effect, looping, the evidence (step, screenshot, quote), confidence and reasoning.
- **Demo sites** (`demo_sites/`) are plain local websites with realistic traps:
  - a review step before an order is placed
  - an expired coupon and an item with only one left
  - a waitlist that says "Request received"
  - a P1 ticket that needs a resolution note to close
  - replies to a closed ticket that are saved as drafts
  - product pictures that only someone looking at the page can tell apart

  There are 44 tasks, each with a checker that reads the sites' records.
- **The demo agent** (`agent_verdict/web_agent.py`) is a Playwright browser driven by Ember. Each step, it sees the page text, a numbered list of elements and (unless `--text-only`) a screenshot, and picks one action.
- **The app:** a FastAPI + SQLite backend (`agent_verdict/server.py`, `store.py`) and a React + TypeScript + Tailwind frontend (`frontend/`).

## Spending safeguards

- Every Ember call is logged to `usage_log.jsonl` with its tokens, cost and stop reason. That file is the proof of usage. The whole project, including all evaluation and live runs, has cost about $2.38.
- **Meta's Usage page shows $0.00 spend.** The hackathon's free credits paid for all of it, and that page counts only what is billed to a card. The token counts match our log: Meta's page shows 20.9M input and 1.1M output tokens for Nov 23–30, and `usage_log.jsonl` adds up to 20,909,976 and 1,143,220. What was used shows on the Billing page instead: $7.68 of the $10.00 in free credits remained on Nov 30, so about $2.32 was used. Our log's $2.38 is slightly higher because it counts cached input at the full price.
- Before a request is sent, its worst-case cost is reserved. A request that would take total spend past **$7.00** is refused and never sent. Every script and server session also has its own smaller cap.
- The judging endpoint in the app is off unless the server is started with `--allow-spend`.
- `reasoning_effort` is always set explicitly, because Ember defaults to `max` and reasoning tokens are billed as output.

## Repository map

| Path | What's there |
| --- | --- |
| `ember_core/` | The Ember client, pricing and the spend ledger with its hard cap |
| `agent_verdict/` | The judge (`verdict_v2.py`), trace formats, the Python API and command, the store and server, best-attempt selection, the web agent, the browser-use adapter (`browser_use_adapter.py`) |
| `demo_sites/` | The three demo websites and the 44 tasks with their checkers |
| `frontend/` | The review app |
| `demo_replay/` | 72 recorded live runs with screenshots and Ember's verdicts, for the demo without a key (our own data) |
| `examples/` | A saved browser-use run to try `agent-verdict judge` on |
| `scripts/` | The evaluation, live-demo and results scripts |
| `results/` | Reports from every run: summaries only, never per-run benchmark labels |
| `tests/` | The tests, with a mock Ember (no API calls) |

## Data

[AgentRewardBench](https://huggingface.co/datasets/McGill-NLP/agent-reward-bench) (Lù et al., 2025, [arXiv 2504.08942](https://arxiv.org/abs/2504.08942)) has 1,302 web-agent runs with expert labels. 1,290 of them have a majority label, split into 193 dev runs and 1,097 test runs. No license is stated for the dataset. So it is downloaded locally, used only to evaluate judges (its intended purpose), and never committed: the review queue, the cached verdicts and the per-run reports stay on your machine.

## License

The code is under the [MIT License](LICENSE). The AgentRewardBench data is not part of this repository and is not covered by it.
