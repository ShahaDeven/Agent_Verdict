// Typed client for the Agent Verdict backend (agent_verdict/server.py).

export type Flag = 'yellow' | 'green' | 'red'

export interface Summary {
  judged: number
  to_review: number
  reviewed: number
  overridden: number
  auto_decided: number
  flags: Partial<Record<Flag, number>>
  auto_accuracy_vs_experts: number | null
  auto_runs_with_expert_label: number
  accuracy_with_reviews: number | null
  reviewed_with_expert_label: number
  reviews_matching_experts: number
  looped: number
  looped_by_experts: number
  looping_agreement: number | null
  cost_per_1000_runs: number | null
  judging_enabled: boolean
}

export interface LiveItem {
  id: number
  key: string
  source: string
  agent: string | null
  goal: string
  final_message: string | null
  created_at: string
  flag: Flag | null
  success: number | null
  failure_type: string | null
  looping: number | null
  confidence: 'high' | 'medium' | 'low' | null
  needs_review: number | null
  cost_usd: number | null
  latency_s: number | null
  judged_at: string | null
}

export interface QueueItem {
  id: number
  key: string
  benchmark: string | null
  agent: string | null
  goal: string
  flag: Flag
  success: number | null
  failure_type: string | null
  confidence: 'high' | 'medium' | 'low' | null
  needs_review: number
  review_decision: 'agree' | 'override' | null
  review_success: number | null
}

export interface Step {
  n: number
  url: string
  action: string
  reasoning: string
}

export interface Verdict {
  judge: string
  flag: Flag
  success: number | null
  claimed_success: number | null
  failure_type: string | null
  side_effect: number | null
  side_effect_detail: string | null
  looping: number | null
  evidence_step: number | null
  evidence_screenshot: string | null
  evidence_quote: string | null
  confidence: 'high' | 'medium' | 'low' | null
  needs_review: number
  reasoning: string | null
  frames: string[]
  cost_usd: number | null
  latency_s: number | null
  tokens_in: number | null
  tokens_out: number | null
  reasoning_tokens: number | null
  effort: string | null
  model: string | null
}

export interface Review {
  id: number
  decision: 'agree' | 'override'
  success: number
  note: string | null
  created_at: string
}

export interface Run {
  id: number
  key: string
  source: string
  benchmark: string | null
  agent: string | null
  task: string | null
  goal: string
  steps: Step[]
  n_states: number
  final_message: string | null
  screens: number[]
  ref_success: number | null
  verdict: Verdict | null
  reviews: Review[]
}

async function get<T>(path: string): Promise<T> {
  const r = await fetch(path)
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`)
  return r.json() as Promise<T>
}

export const api = {
  summary: () => get<Summary>('/api/summary'),
  queue: (status: 'to_review' | 'reviewed' | 'auto' | 'all' = 'to_review', limit = 500) =>
    get<{ total: number; items: QueueItem[] }>(`/api/queue?status=${status}&limit=${limit}`),
  run: (id: number) => get<Run>(`/api/runs/${id}`),
  featured: () => get<{ id: number | null; run: Run | null }>('/api/featured'),
  live: () => get<{ items: LiveItem[]; judging_enabled: boolean; replay?: boolean; note?: string | null }>('/api/live'),
  screenUrl: (id: number, state: number) => `/api/runs/${id}/screens/${state}`,
  review: async (id: number, success: boolean, agreesWithJudge: boolean, note?: string) => {
    const r = await fetch(`/api/runs/${id}/review`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ decision: agreesWithJudge ? 'agree' : 'override', success, note: note || null }),
    })
    if (!r.ok) throw new Error(`${r.status} ${await r.text()}`)
    return r.json() as Promise<Review>
  },
}

// ---- Results page (results/summary.json, built by scripts/build_results.py)
export interface Diff { diff: number; lo: number; hi: number; significant: boolean }
export interface JudgeRow {
  judge: string; precision: number; recall: number; f1: number; accuracy: number
  f1_ci: [number, number] | null; accuracy_ci: [number, number] | null
  cost_per_1000: number; self_hosted: boolean
  ember_minus?: { precision: Diff; accuracy: Diff; f1: Diff }
}
export interface EscalationRow { rule: string; reviewed: number; accuracy_auto: number | null; accuracy_overall: number }
export interface LiveAgent {
  agent: string; runs: number; scored: number; agree: number; agent_succeeded: number; declined: number
  false_claims: number; false_claims_caught: number; sent_to_person: number; cost_per_verdict: number | null
  declined_called_not_done?: number
}
export interface BrowserUseRow {
  task: string; goal: string; truth: 'success' | 'failed' | 'declined'; agent_claimed: boolean; steps: number | null
  browser_use_judge: boolean; agent_verdict: boolean; confidence: string | null; sent_to_person: boolean; cost_usd: number
}
export interface BrowserUseSummary {
  runs: number; scored: number; agent_succeeded: number; browser_use_agree: number; agent_verdict_agree: number
  declined: number; browser_use_declined_not_done: number; agent_verdict_declined_not_done: number
  false_claims: number; cost_usd: number; rows: BrowserUseRow[]
}
export interface ResultsSummary {
  generated_at: string
  total_spend_usd: number
  fair: { runs: number; successes: number; judges: JudgeRow[] }
  v2: { runs: number; precision: number; recall: number; accuracy: number; cost_per_1000: number
        by_confidence: Record<string, { runs: number; accuracy: number | null }>; escalation: EscalationRow[] }
  best_attempt: { tasks: number; attempts: number; judge: number; random: number; ceiling: number; best_agent: string
                  agents: Record<string, number>; vs_best_agent: Diff; vs_random: Diff; share_of_gain: number | null
                  judge_says_none: { tasks: number; right: number }
                  by_benchmark: Record<string, { tasks: number; judge: number; best_agent: number; random: number; ceiling: number }> }
  live: { agents: LiveAgent[] }
  browser_use?: BrowserUseSummary | null
}

export const getResults = () => get<ResultsSummary>('/api/results')
