import { useState } from 'react'
import { change, type Contract, useApi } from '../api'
import { day, eur, fullDay, plural, rhythms } from '../format'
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
            <small>{[rhythms[c.months], c.next ? tr('nächste {0}', day(c.next)) : tr('zuletzt {0}', fullDay(c.last)), c.category, home(c)].filter(Boolean).join(' · ')}</small>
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
      {costs.length ? list(costs) : <p>{tr('Noch keine Verträge erkannt. BankGuru findet sie, sobald eine Zahlung einige Male regelmäßig vorkommt.')}</p>}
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

export const SpreadCheck = ({ months, amount, on, set }: { months: number; amount: number; on: boolean; set: (v: boolean) => void }) =>
  months > 1 ? <Check checked={on} onChange={set} label={<>{tr('Auf die Monate verteilen')} <small>{tr('In der Übersicht zählen dann jeden Monat etwa {0}.', eur(Math.abs(amount) / months, true))}</small></>} /> : null

function ContractDialog({ c, onClose }: { c: Contract; onClose: () => void }) {
  const { busy, run } = useAction()
  const [name, setName] = useState(c.name)
  const [months, setMonths] = useState(c.months)
  const [spread, setSpread] = useState(c.spread)
  const save = (hidden: boolean) => run(async () => {
    await change('PUT', `/contracts/${c.id}`, { name: name.trim(), months, hidden, spread })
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
        <div className="actions">
          <Button look="main" type="submit" disabled={busy}>{c.hidden ? tr('Wieder anzeigen') : tr('Speichern')}</Button>
          {!c.hidden && <button type="button" className="text-button" disabled={busy} onClick={() => save(true)}>{tr('Ist kein Vertrag')}</button>}
        </div>
      </Form>
    </Dialog>
  )
}
