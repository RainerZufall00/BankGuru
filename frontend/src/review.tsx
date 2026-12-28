import { useState } from 'react'
import { change, type Category, type Tx, useApi } from './api'
import { day, eur, fullDay, plural, signed } from './format'
import { Button, Link, useAction, useToast } from './ui'

export function CategoryOptions({ categories, amount }: { categories: Category[]; amount: number }) {
  // The likelier side first.
  const sides = amount > 0 ? (['income', 'expense', 'saving'] as const) : (['expense', 'saving', 'income'] as const)
  const label = { expense: 'Ausgaben', income: 'Einnahmen', saving: 'Sparen' }
  return sides.map((s) => (
    <optgroup key={s} label={label[s]}>
      {categories.filter((c) => c.kind === s && !c.hidden).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
    </optgroup>
  ))
}

/** Puts a transaction into a category and offers the way back and the way ahead. */
export function useDecide() {
  const toast = useToast()
  const { busy, run } = useAction()
  const always = (t: Tx) => run(async () => {
    const { changed } = await change<{ changed: number }>('POST', `/transactions/${t.id}/always`)
    toast({ text: changed ? `Regel gespeichert, ${plural(changed, 'weiterer Umsatz', 'weitere Umsätze')} eingeordnet.` : 'Regel gespeichert.' })
  })
  const undo = (t: Tx) => run(() => change('PATCH', `/transactions/${t.id}`, { category_id: null }))
  const decide = (t: Tx, categoryId: number) => run(async () => {
    const after = await change<Tx>('PATCH', `/transactions/${t.id}`, { category_id: categoryId })
    toast({
      text: `${t.payee || 'Umsatz'}: ${after.category}`,
      actions: [
        ...(t.payee ? [{ label: 'Immer so', run: () => always(after) }] : []),
        { label: 'Rückgängig', run: () => undo(t) },
      ],
    })
  })
  return { busy, decide, always }
}

export function DuplicateChoice({ tx }: { tx: Tx }) {
  const { busy, run } = useAction()
  const other = tx.duplicate!
  return (
    <div>
      <p>Das könnte derselbe Umsatz sein wie „{other.payee || other.purpose}“ vom {fullDay(other.date)}.</p>
      <div className="chips">
        <Button look="main" disabled={busy} onClick={() => run(() => change('PATCH', `/transactions/${tx.id}`, { duplicate: true }))}>Ist doppelt</Button>
        <Button disabled={busy} onClick={() => run(() => change('PATCH', `/transactions/${tx.id}`, { duplicate: false }))}>Sind zwei</Button>
      </div>
    </div>
  )
}

/** "Was war das?": one open transaction at a time, answered with one tap. */
export function Review({ items, count }: { items: Tx[]; count: number }) {
  const { busy, decide } = useDecide()
  const [skipped, setSkipped] = useState<number[]>([])
  const { data: categories } = useApi<Category[]>('/categories')
  if (!count) return null
  const t = items.find((x) => !skipped.includes(x.id)) ?? items[0]
  if (!t) return null
  return (
    <section className="review">
      <div className="line">
        <h2>Was war das?</h2>
        <Link to="/umsaetze?show=open">noch {count.toLocaleString('de-DE')}</Link>
      </div>
      <div className="line">
        <span className="ellipsis">{t.payee || t.purpose || 'Ohne Namen'} <span className="muted">{day(t.date)}</span></span>
        <span className="num">{t.amount > 0 ? signed(t.amount) : eur(-t.amount)}</span>
      </div>
      {t.duplicate ? (
        <DuplicateChoice key={t.id} tx={t} />
      ) : (
        <div className="chips">
          {t.suggestions.map((s, i) => (
            <Button key={s.id} look={i ? 'plain' : 'main'} disabled={busy} onClick={() => decide(t, s.id)}>{s.name}</Button>
          ))}
          <select aria-label="Andere Kategorie" className="chip-select" value="" disabled={busy}
            onChange={(e) => e.target.value && decide(t, Number(e.target.value))}>
            <option value="">Andere …</option>
            <CategoryOptions categories={(categories ?? []).filter((c) => c.space_id === t.space_id)} amount={t.amount} />
          </select>
          {items.length > 1 && <button type="button" className="text-button" onClick={() => setSkipped(skipped.length >= items.length - 1 ? [] : [...skipped, t.id])}>Später</button>}
        </div>
      )}
    </section>
  )
}
