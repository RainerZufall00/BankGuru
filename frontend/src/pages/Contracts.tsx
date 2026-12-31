import { useState } from 'react'
import { change, type Contract, type Term, useApi } from '../api'
import { day, eur, fullDay, plural, renewals, rhythms } from '../format'
import { tr } from '../i18n'
import { Button, Check, Dialog, Field, Form, Link, Problem, useAction } from '../ui'
import { useView } from '../view'

export function Contracts() {
  const { space, me } = useView()
  const { data, error } = useApi<Contract[]>(`/contracts?space=${space}`)
  const [picked, setPicked] = useState<Contract | null>(null)
  if (!data) return <main className="page"><Problem text={error} /></main>
  const active = data.filter((c) => !c.hidden && !c.ended)
  const costs = active.filter((c) => c.amount < 0).sort((a, b) => a.monthly - b.monthly)
  const income = active.filter((c) => c.amount > 0).sort((a, b) => b.monthly - a.monthly)
  const ended = data.filter((c) => !c.hidden && c.ended)
  const hidden = data.filter((c) => c.hidden)
  const monthly = costs.reduce((n, c) => n - c.monthly, 0)
  const home = (c: Contract) => (space === 'all' && me.spaces.length > 1 ? me.spaces.find((s) => s.id === c.space_id)?.name : '')
  const list = (contracts: Contract[]) => (
    <div className="rows contracts">
      {contracts.map((c) => (
        <button key={c.id} type="button" onClick={() => setPicked(c)}>
          <span className="grow">
            <strong>{c.name}</strong>
            <small>{[rhythms[c.months], c.next ? tr('nächste {0}', day(c.next)) : tr('zuletzt {0}', fullDay(c.last)), c.category, home(c), c.term && !c.term.remind && termText(c.term)].filter(Boolean).join(' · ')}</small>
            {c.term?.remind && <span className="tag open">{termText(c.term)}</span>}{' '}
            {c.spread && <span className="tag">{tr('verteilt')}</span>} {c.change && !c.ended && <span className="tag open">{tr('seit {0} {1} {2}', fullDay(c.change.since), eur(Math.abs(c.amount - c.change.before)), c.amount < c.change.before ? tr('teurer') : tr('günstiger'))}</span>}
          </span>
          <span className="right num">{!c.steady && tr('etwa') + ' '}{eur(Math.abs(c.amount))}{c.months > 1 && <small>{tr('{0} im Monat', eur(Math.abs(c.monthly)))}</small>}</span>
        </button>
      ))}
    </div>
  )
  return (
    <main className="page narrow">
      <h1>{tr('Verträge')}</h1>
      {costs.length > 0 && <p><span className="amount">{eur(monthly)}</span> <span className="muted">{tr('im Monat für {0}, {1} im Jahr', plural(costs.length, tr('Vertrag'), tr('Verträge')), eur(monthly * 12, true))}</span></p>}
      <SpreadOffer found={costs.filter((c) => c.months > 1 && c.spread === null)} />
      {costs.length ? list(costs) : <p>{tr('Noch keine Verträge erkannt. Moneander findet sie, sobald eine Zahlung einige Male regelmäßig vorkommt.')}</p>}
      {income.length > 0 && <section><h2>{tr('Regelmäßige Eingänge')}</h2>{list(income)}</section>}
      {ended.length > 0 && <details><summary>{plural(ended.length, tr('beendeter Vertrag'), tr('beendete Verträge'))}</summary>{list(ended)}</details>}
      {hidden.length > 0 && <details><summary>{plural(hidden.length, tr('ausgeblendeter Eintrag'), tr('ausgeblendete Einträge'))}</summary>{list(hidden)}</details>}
      <p className="hint">{tr('Fehlt einer? Öffne den Umsatz und wähle „Ist ein Vertrag“.')}</p>
      {picked && <ContractDialog c={picked} onClose={() => setPicked(null)} />}
    </main>
  )
}

/** Yearly costs: whether they count at once or in monthly parts, asked once for all of them. */
function SpreadOffer({ found }: { found: Contract[] }) {
  const { busy, run } = useAction()
  if (!found.length) return null
  const decide = (spread: boolean) => run(() => change('POST', '/contracts/spread', { ids: found.map((c) => c.id), spread }))
  const [first] = [...found].sort((a, b) => a.amount - b.amount)
  return (
    <section className="box">
      <h2>{tr('Jahreskosten auf die Monate verteilen?')}</h2>
      <p>{tr('„{0}“ kostet {1} auf einmal. Verteilt zählen in der Übersicht jeden Monat nur {2}, und kein einzelner Monat sieht wegen einer großen Abbuchung schlecht aus. Dein Kontostand zeigt weiter, was wirklich abgebucht wurde.', first.name, eur(-first.amount), eur(-first.monthly))}</p>
      <div className="actions">
        <Button look="main" disabled={busy} onClick={() => decide(true)}>{found.length > 1 ? tr('Alle {0} verteilen', found.length) : tr('Verteilen')}</Button>
        <Button disabled={busy} onClick={() => decide(false)}>{tr('So lassen')}</Button>
      </div>
      <p className="hint">{tr('Du kannst das später bei jedem Vertrag einzeln ändern.')}</p>
    </section>
  )
}

function termText(t: Term): string {
  if (t.cancelled) return tr('gekündigt zum {0}', fullDay(t.end))
  if (t.stops) return tr('endet am {0}', fullDay(t.end))
  if (t.renews === 1 && t.end !== t.until) return tr('monatlich kündbar')
  return tr('kündbar bis {0}', fullDay(t.deadline!))
}

const NOTICES: Record<string, string> = {
  '0 days': tr('keine'), '2 weeks': tr('14 Tage'), '4 weeks': tr('4 Wochen'), '1 months': tr('1 Monat'), '6 weeks': tr('6 Wochen'),
  '2 months': tr('2 Monate'), '3 months': tr('3 Monate'), '6 months': tr('6 Monate'),
}

type TermInput = Pick<Term, 'until' | 'renews' | 'notice' | 'unit' | 'cancelled'>

/** Runs until when, and until when it can be cancelled: that stands only in the contract. */
function TermFields({ term, set }: { term: TermInput; set: (t: TermInput) => void }) {
  return (
    <>
      <Field label={tr('Läuft bis')} hint={tr('Das Ende der jetzigen Laufzeit steht in deinem Vertrag. Trag es ein, und Moneander erinnert dich 30 Tage vor dem letzten Tag zum Kündigen.')}>
        {(id) => <input id={id} type="date" min="2000-01-01" max="2099-12-31" value={term.until} onChange={(e) => set({ ...term, until: e.target.value })} />}
      </Field>
      {term.until && (
        <>
          <Field label={tr('Danach')} hint={term.renews > 1 && tr('Bei Verträgen seit März 2022 ist das nur noch selten erlaubt, zum Beispiel bei Versicherungen.')}>{(id) => (
            <select id={id} value={term.renews} onChange={(e) => set({ ...term, renews: Number(e.target.value) })}>
              <option value={1}>{tr('läuft weiter, jeden Monat kündbar')}</option>
              {[3, 6, 12, 24].map((n) => <option key={n} value={n}>{tr('verlängert sich um {0}', renewals[n])}</option>)}
              <option value={0}>{tr('endet von selbst')}</option>
            </select>
          )}</Field>
          {term.renews > 0 && (
            <>
              <Field label={tr('Kündigungsfrist')}>{(id) => (
                <select id={id} value={`${term.notice} ${term.unit}`} onChange={(e) => { const [n, unit] = e.target.value.split(' '); set({ ...term, notice: Number(n), unit: unit as Term['unit'] }) }}>
                  {Object.entries(NOTICES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
              )}</Field>
              <Check label={tr('Ist schon gekündigt')} checked={term.cancelled} onChange={(cancelled) => set({ ...term, cancelled })} />
            </>
          )}
        </>
      )}
    </>
  )
}

export const SpreadCheck = ({ months, amount, on, set }: { months: number; amount: number; on: boolean; set: (v: boolean) => void }) =>
  months > 1 ? <Check checked={on} onChange={set} label={<>{tr('Auf die Monate verteilen')} <small>{tr('In der Übersicht zählen dann jeden Monat etwa {0}.', eur(Math.abs(amount) / months, true))}</small></>} /> : null

function ContractDialog({ c, onClose }: { c: Contract; onClose: () => void }) {
  const { busy, run } = useAction()
  const [name, setName] = useState(c.name)
  const [months, setMonths] = useState(c.months)
  const [spread, setSpread] = useState(c.spread)
  const [term, setTerm] = useState<TermInput>(c.term ?? { until: '', renews: c.months >= 6 ? 12 : 1, notice: 1, unit: 'months', cancelled: false })
  const save = (hidden: boolean) => run(async () => {
    const { until, renews, notice, unit, cancelled } = term
    await change('PUT', `/contracts/${c.id}`, { name: name.trim(), months, hidden, spread, term: until ? { until, renews, notice, unit, cancelled: cancelled && renews > 0 } : null })
    onClose()
  })
  return (
    <Dialog title={c.name} onClose={onClose}>
      <Form onSubmit={() => save(false)}>
        <div className="rows small">
          {[...c.payments].reverse().slice(0, 6).map((p, i) => <div key={i}><span className="grow">{fullDay(p.date)}</span><span className="num">{eur(p.amount)}</span></div>)}
        </div>
        <p className="muted">{tr('{0} über {1}.', plural(c.count, tr('Zahlung'), tr('Zahlungen')), c.account)}{' '}<Link to={`/umsaetze?id=${c.id}`}>{tr('Letzten Umsatz öffnen')}</Link></p>
        <Field label={tr('Name')}>{(id) => <input id={id} value={name} onChange={(e) => setName(e.target.value)} />}</Field>
        <Field label={tr('Wird gezahlt')}>{(id) => <select id={id} value={months} onChange={(e) => setMonths(Number(e.target.value))}>{Object.entries(rhythms).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>}</Field>
        {c.amount < 0 && <SpreadCheck months={months} amount={c.amount} on={!!spread} set={setSpread} />}
        {c.amount < 0 && <TermFields term={term} set={setTerm} />}
        <div className="actions">
          <Button look="main" type="submit" disabled={busy}>{c.hidden ? tr('Wieder anzeigen') : tr('Speichern')}</Button>
          {!c.hidden && <button type="button" className="text-button" disabled={busy} onClick={() => save(true)}>{tr('Ist kein Vertrag')}</button>}
        </div>
      </Form>
    </Dialog>
  )
}
