import { useEffect, useState } from 'react'
import { api, type QueueItem } from '../api'
import { Header } from '../components/Header'
import { agentName } from '../verdict'

const call = (ok: number | null) => (ok ? 'succeeded' : 'failed')

/** #/reviewed: every run a person has decided, newest first, with the judge's call next to theirs. */
export function Reviewed() {
  const [items, setItems] = useState<QueueItem[] | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => {
    api.queue('reviewed').then((q) => setItems([...q.items].sort((a, b) => b.id - a.id)), (e: Error) => setErr(e.message))
  }, [])
  const overrides = items?.filter((x) => x.review_decision === 'override').length ?? 0

  return (
    <div className="flex min-h-screen flex-col">
      <Header>
        <a href="#/review" className="text-[15px] font-semibold">← Back to the queue</a>
      </Header>
      <main className="mx-auto flex w-full max-w-[1280px] flex-col gap-6 px-5 pb-16 pt-10 sm:px-10">
        <div className="flex flex-col gap-2">
          <h1 className="m-0 font-display text-[clamp(36px,5vw,56px)] font-extrabold uppercase leading-[0.95]">Reviewed</h1>
          <p className="m-0 max-w-[820px] text-lg text-ink-2">
            {items == null ? 'Loading…' : items.length === 0
              ? 'Nothing reviewed yet. The runs you decide in the queue are listed here.'
              : `${items.length} run${items.length === 1 ? '' : 's'} decided by a person; ${overrides} overrode the judge. Open one to see it again or change your call.`}
          </p>
          {err ? <p role="alert" className="m-0 border-2 border-ink bg-card p-4">Can't reach the backend ({err}).</p> : null}
        </div>
        {items?.length ? (
          <div className="overflow-x-auto border border-rule bg-card">
            <table className="w-full min-w-[760px] border-collapse text-[15px]">
              <thead><tr>
                {['Run', 'Goal', 'Agent', 'The judge said', 'You said', ''].map((h) => (
                  <th key={h} className="border-b-2 border-ink px-3 py-2 text-left text-[13px] font-semibold text-ink-2">{h}</th>
                ))}
              </tr></thead>
              <tbody>{items.map((x) => {
                const over = x.review_decision === 'override'
                return (
                  <tr key={x.id}>
                    <td className="border-b border-rule px-3 py-2.5 font-mono">#{x.id}</td>
                    <td className="max-w-[420px] border-b border-rule px-3 py-2.5">{x.goal.split('\n')[0]}</td>
                    <td className="border-b border-rule px-3 py-2.5 text-ink-2">{agentName(x.agent)}</td>
                    <td className="border-b border-rule px-3 py-2.5">{call(x.success)} <span className="text-ink-3">({x.confidence})</span></td>
                    <td className="border-b border-rule px-3 py-2.5">
                      <strong>{call(x.review_success)}</strong>{' '}
                      <span className={over ? 'font-semibold underline decoration-2 underline-offset-4' : 'text-ink-3'}>
                        {over ? 'overrode' : 'agreed'}
                      </span>
                    </td>
                    <td className="border-b border-rule px-3 py-2.5"><a href={`#/review/${x.id}`} className="font-semibold">Open →</a></td>
                  </tr>
                )
              })}</tbody>
            </table>
          </div>
        ) : null}
      </main>
    </div>
  )
}
