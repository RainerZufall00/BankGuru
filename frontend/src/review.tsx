import { useState } from 'react'
import { api, change, refresh, type Category, type Tx, useApi } from './api'
import { count as number, day, eur, fullDay, plural, signed } from './format'
import { tr } from './i18n'
import { Button, Link, useAction, useToast } from './ui'

/** chosen: what is selected now; it is offered even when it is hidden, or the field would show another one. */
export function CategoryOptions({ categories, amount, chosen }: { categories: Category[]; amount: number; chosen?: number | null }) {
  // The likelier side first.
  const sides = amount > 0 ? (['income', 'expense', 'saving'] as const) : (['expense', 'saving', 'income'] as const)
  const label = { expense: tr('Ausgaben'), income: tr('Einnahmen'), saving: tr('Sparen') }
  return sides.map((s) => (
    <optgroup key={s} label={label[s]}>
      {categories.filter((c) => c.kind === s && (!c.hidden || c.id === chosen)).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
    </optgroup>
  ))
}

/** The category of a booking in a list, to change it right there. */
export function CategorySelect({ t, all }: { t: Tx; all: Category[] }) {
  const { busy, decide } = useDecide()
  const { busy: sharing, run } = useAction()
  if (t.flow !== 'normal' || t.splits.length) return <span className="tag">{t.flow === 'transfer' ? tr('Umbuchung') : tr('Aufgeteilt')}</span>
  const choose = (id: number) => (t.shared ? run(() => change('PATCH', `/shares/${t.id}`, { category_id: id })) : decide(t, id))
  return (
    <select aria-label={tr('Kategorie für {0}', t.payee || t.purpose)} value={t.category_id ?? ''} disabled={busy || sharing} onChange={(e) => choose(Number(e.target.value))}>
      {t.category_id === null && <option value="">{tr('Bitte wählen')}</option>}
      <CategoryOptions categories={all.filter((c) => c.space_id === t.space_id)} amount={t.amount} chosen={t.category_id} />
    </select>
  )
}

/** Puts a transaction into a category and offers the way back and the way ahead. */
export function useDecide() {
  const toast = useToast()
  const { busy, run } = useAction()
  const always = (t: Tx) => run(async () => {
    const { changed } = await change<{ changed: number }>('POST', `/transactions/${t.id}/always`)
    toast({ text: changed ? tr('Regel gespeichert, {0} eingeordnet.', plural(changed, tr('weiterer Umsatz'), tr('weitere Umsätze'))) : tr('Regel gespeichert.') })
  })
  const undo = (t: Tx) => run(() => change('PATCH', `/transactions/${t.id}`, { category_id: null }))
  const decide = (t: Tx, categoryId: number) => run(async () => {
    const after = await change<Tx>('PATCH', `/transactions/${t.id}`, { category_id: categoryId })
    toast({
      text: `${t.payee || tr('Umsatz')}: ${after.category}`,
      actions: [
        ...(t.payee ? [{ label: tr('Immer so'), run: () => always(after) }] : []),
        { label: tr('Rückgängig'), run: () => undo(t) },
      ],
    })
  })
  return { busy, decide, always }
}

export function DuplicateChoice({ tx, onRemoved }: { tx: Tx; onRemoved?: () => void }) {
  const { busy, run } = useAction()
  const other = tx.duplicate!
  return (
    <div>
      <p>{tr('Das könnte derselbe Umsatz sein wie „{0}“ vom {1}.', other.payee || other.purpose, fullDay(other.date))}</p>
      <div className="chips">
        <Button look="main" disabled={busy} onClick={() => run(async () => { await api('PATCH', `/transactions/${tx.id}`, { duplicate: true }); onRemoved?.(); refresh() })}>{tr('Ist doppelt')}</Button>
        <Button disabled={busy} onClick={() => run(() => change('PATCH', `/transactions/${tx.id}`, { duplicate: false }))}>{tr('Sind zwei')}</Button>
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
        <h2>{tr('Was war das?')}</h2>
        <Link to="/umsaetze?show=open">{tr('noch {0}', number(count))}</Link>
      </div>
      <div className="line">
        <span className="ellipsis">{t.payee || t.purpose || tr('Ohne Namen')} <span className="muted">{day(t.date)}</span></span>
        <span className="num">{t.amount > 0 ? signed(t.amount) : eur(-t.amount)}</span>
      </div>
      {t.duplicate ? (
        <DuplicateChoice key={t.id} tx={t} />
      ) : (
        <div className="chips">
          {t.suggestions.map((s, i) => (
            <Button key={s.id} look={i ? 'plain' : 'main'} disabled={busy} onClick={() => decide(t, s.id)}>{s.name}</Button>
          ))}
          <select aria-label={tr('Andere Kategorie')} className="chip-select" value="" disabled={busy}
            onChange={(e) => e.target.value && decide(t, Number(e.target.value))}>
            <option value="">{tr('Andere …')}</option>
            <CategoryOptions categories={(categories ?? []).filter((c) => c.space_id === t.space_id)} amount={t.amount} />
          </select>
          {items.length > 1 && <button type="button" className="text-button" onClick={() => setSkipped(skipped.length >= items.length - 1 ? [] : [...skipped, t.id])}>{tr('Später')}</button>}
        </div>
      )}
    </section>
  )
}
