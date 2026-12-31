import { useEffect, useRef, useState } from 'react'
import { type Wealth, useApi } from './api'
import { eur, fullDay, monthName } from './format'
import { tr } from './i18n'
import { useView } from './view'

const HEIGHT = 200
const TOP = 12
const BOTTOM = 26

/** Three or four round values around the data. */
function ticks(low: number, high: number): number[] {
  const span = Math.max(high - low, 10000)
  const raw = span / 3
  const power = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map((n) => n * power).find((s) => s >= raw)!
  const first = Math.floor(low / step)
  const result = []
  for (let n = first; result.length < 2 || result[result.length - 1] < high; n++) result.push(n * step)
  return result
}

export function WealthChart() {
  const { space } = useView()
  const [months, setMonths] = useState('24')
  const { data } = useApi<Wealth>(`/wealth?space=${space}&months=${months}`)
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  const [at, setAt] = useState<number | null>(null)
  const ready = !!data?.points.length
  useEffect(() => {
    if (!box.current) return
    const watch = new ResizeObserver(([e]) => setWidth(e.contentRect.width))
    watch.observe(box.current)
    return () => watch.disconnect()
  }, [ready])
  if (!data?.points.length) return null
  const points = data.points
  const last = points[points.length - 1]
  const lines = ticks(Math.min(...points.map((p) => p.total)), Math.max(...points.map((p) => p.total)))
  const [low, high] = [lines[0], lines[lines.length - 1]]
  const left = 74
  const x = (i: number) => left + (points.length < 2 ? 0 : (i / (points.length - 1)) * (width - left - 8))
  const y = (v: number) => TOP + (1 - (v - low) / (high - low)) * (HEIGHT - TOP - BOTTOM)
  const line = points.map((p, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(p.total).toFixed(1)}`).join('')
  const shown = at === null ? null : points[Math.min(at, points.length - 1)]
  const move = (e: React.PointerEvent) => {
    const px = e.clientX - box.current!.getBoundingClientRect().left
    setAt(Math.max(0, Math.min(points.length - 1, Math.round(((px - left) / (width - left - 8)) * (points.length - 1)))))
  }
  const keys = (e: React.KeyboardEvent) => {
    const by = { ArrowLeft: -1, ArrowRight: 1 }[e.key]
    if (!by) return
    e.preventDefault()
    setAt(Math.max(0, Math.min(points.length - 1, (at ?? points.length - 1) + by)))
  }
  const name = (d: string) => (d === last.date ? tr('Heute') : tr('Ende {0}', monthName(d)))
  // As many month names as fit without touching.
  const every = Math.max(1, Math.ceil(points.length / Math.max(1, Math.floor((width - left) / 120))))
  return (
    <section className="wealth">
      <div className="line">
        <div><h2>{tr('Vermögen')}</h2><div className="amount">{eur(last.total)}</div></div>
        <select className="quiet-select" aria-label={tr('Zeitraum')} value={months} onChange={(e) => { setMonths(e.target.value); setAt(null) }}>
          <option value="12">{tr('12 Monate')}</option><option value="24">{tr('2 Jahre')}</option><option value="60">{tr('5 Jahre')}</option><option value="600">{tr('Alles')}</option>
        </select>
      </div>
      {last.depots !== 0 && last.accounts !== 0 && <p className="muted">{tr('{0} auf Konten, {1} in Depots', eur(last.accounts, true), eur(last.depots, true))}</p>}
      {points.length > 1 && (
        <>
          <div ref={box} className="chart" tabIndex={0} role="img" aria-label={tr('Verlauf von {0} am {1} bis {2} heute. Mit den Pfeiltasten einzelne Monate ansehen.', eur(points[0].total, true), fullDay(points[0].date), eur(last.total, true))}
            onPointerMove={move} onPointerDown={move} onPointerLeave={() => setAt(null)} onKeyDown={keys} onBlur={() => setAt(null)}>
            {width > 0 && (
              <svg width={width} height={HEIGHT} aria-hidden="true">
                {lines.map((v) => <g key={v}><line x1={left} x2={width} y1={y(v)} y2={y(v)} stroke="var(--line)" /><text x={left - 10} y={y(v) + 5} textAnchor="end">{eur(v, true)}</text></g>)}
                {points.map((p, i) => i % every === 0 && i < points.length - 1 && <text key={p.date} x={x(i)} y={HEIGHT - 6}>{monthName(p.date).slice(0, 3)} {p.date.slice(2, 4)}</text>)}
                <path d={line} fill="none" stroke="var(--curve)" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
                {shown && <line x1={x(points.indexOf(shown))} x2={x(points.indexOf(shown))} y1={TOP} y2={HEIGHT - BOTTOM} stroke="var(--field)" />}
                <circle cx={x(shown ? points.indexOf(shown) : points.length - 1)} cy={y((shown ?? last).total)} r="5" fill="var(--curve)" stroke="var(--page)" strokeWidth="2" />
              </svg>
            )}
            {shown && (
              <div className="tip" role="status" style={{ left: Math.max(0, Math.min(width - 190, x(points.indexOf(shown)) - 95)) }}>
                <span>{name(shown.date)}</span><strong>{eur(shown.total)}</strong>
                {shown.depots !== 0 && shown.accounts !== 0 && <small>{tr('{0} Konten, {1} Depots', eur(shown.accounts, true), eur(shown.depots, true))}</small>}
              </div>
            )}
          </div>
          <details>
            <summary>{tr('Als Tabelle')}</summary>
            <table className="table">
              <thead><tr><th scope="col">{tr('Stand')}</th><th scope="col" className="right">{tr('Konten')}</th><th scope="col" className="right">{tr('Depots')}</th><th scope="col" className="right">{tr('Zusammen')}</th></tr></thead>
              <tbody>{[...points].reverse().map((p) => <tr key={p.date}><th scope="row">{name(p.date)}</th><td className="right num">{eur(p.accounts, true)}</td><td className="right num">{eur(p.depots, true)}</td><td className="right num">{eur(p.total, true)}</td></tr>)}</tbody>
            </table>
          </details>
          <p className="hint">{tr('Rückwärts gerechnet aus deinen Umsätzen. Wo noch keine bekannt sind, bleibt der Stand gleich.')}</p>
        </>
      )}
    </section>
  )
}
