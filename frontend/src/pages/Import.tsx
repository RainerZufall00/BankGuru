import { useState } from 'react'
import { api, change, type Account, type Kind, useApi } from '../api'
import { day, eur, fullDay, kinds, plural } from '../format'
import { tr } from '../i18n'
import { TargetSelect } from '../sync'
import { Button, Check, Confirm, Field, Form, Link, Problem, useAction } from '../ui'
import { useView } from '../view'

interface Statement { index: number; label: string; iban: string | null; kind: Kind; count: number; trades: number; from: string | null; to: string | null; balance: number | null; suggestion: number | null; categories: number; own_categories: boolean; sample: { date: string; payee: string; amount: number }[] }
interface ActualAccount { id: string; name: string; kind: Kind; offbudget: boolean; closed: boolean; balance: number; count: number; first: string | null }
interface ActualPreview {
  token: string; accounts: ActualAccount[]; rules: { id: string; text: string; result: string }[]
  refused_rules: { text: string; reason: string }[]; schedules: number; splits: number; broken_splits: number
}
interface Done { new?: number; known?: number; unsure?: number; trades?: number; incomplete?: boolean; transactions?: number; rules?: number; categories?: number; transfers?: number; balances?: { name: string; actual: number; moneander: number }[] }
interface Past { id: number; source: string; filename: string; created_at: string; undone_at: string | null; summary: Done }

export function Import() {
  const [file, setFile] = useState<{ token: string; statements: Statement[] } | null>(null)
  const [actual, setActual] = useState<ActualPreview | null>(null)
  const [done, setDone] = useState<Done | null>(null)
  const { data: accounts, error } = useApi<Account[]>('/accounts')
  const { busy, run } = useAction()
  const send = (path: string, picked: File | undefined, use: (data: never) => void) => picked && run(async () => {
    const body = new FormData()
    body.append('file', picked)
    setDone(null)
    use((await api('POST', path, body)) as never)
  })
  const finish = (result: Done) => {
    setFile(null)
    setActual(null)
    setDone(result)
    scrollTo(0, 0)
  }
  // Without the accounts, the select would show a new one where a known one is chosen.
  if ((file || actual) && !accounts) return <Problem text={error} />
  if (file) return <FileTargets data={file} accounts={accounts!} done={finish} cancel={() => setFile(null)} />
  if (actual) return <ActualTargets data={actual} accounts={accounts!} done={finish} cancel={() => setActual(null)} />
  return (
    <>
      {done && <Report done={done} />}
      <div className="columns">
        <section className="card">
          <h2>Actual Budget</h2>
          <p>{tr('Übernimmt Konten, Kategorien, Regeln und die ganze Historie. Öffne in Actual die Einstellungen, exportiere die Daten und wähle hier die ZIP-Datei.')}</p>
          <FileInput label={tr('Export aus Actual wählen')} accept=".zip" busy={busy} pick={(f) => send('/import/actual', f, setActual)} />
        </section>
        <section className="card">
          <h2>{tr('Kontoauszug')}</h2>
          <p>{tr('CSV-Dateien von DKB, comdirect und Volksbank sowie CAMT- und MT940-Dateien. Schon vorhandene Umsätze erkennt Moneander wieder.')}</p>
          <FileInput label={tr('Datei wählen')} accept=".csv,.xml,.zip,.sta,.mta,.txt" busy={busy} pick={(f) => send('/import/file', f, setFile)} />
        </section>
        <section className="card">
          <h2>{tr('Depot')}</h2>
          <p>{tr('Die CSV-Datei mit allen Transaktionen von Trade Republic, finanzen.net zero oder einem anderen Broker. Wähle beim Export den ganzen Zeitraum, damit die Bestände stimmen.')}</p>
          <FileInput label={tr('Depot-Datei wählen')} accept=".csv,.txt" busy={busy} pick={(f) => send('/import/file', f, setFile)} />
        </section>
        <section className="card">
          <h2>{tr('Andere Programme')}</h2>
          <p>{tr('Eine CSV-Datei aus YNAB, einem anderen Moneander oder den meisten anderen Programmen. Mehrere Konten in einer Datei trennt Moneander, und deine Kategorien kannst du mitnehmen.')}</p>
          <FileInput label={tr('CSV-Datei wählen')} accept=".csv,.txt" busy={busy} pick={(f) => send('/import/file', f, setFile)} />
        </section>
      </div>
      <History />
    </>
  )
}

function FileInput({ label, accept, busy, pick }: { label: string; accept: string; busy: boolean; pick: (f: File | undefined) => void }) {
  return (
    <label className={`button main file ${busy ? 'busy' : ''}`}>
      {busy ? tr('Lese die Datei …') : label}
      <input type="file" accept={accept} disabled={busy} onChange={(e) => { pick(e.target.files?.[0]); e.target.value = '' }} />
    </label>
  )
}

function Report({ done }: { done: Done }) {
  const wrong = done.balances?.filter((b) => b.actual !== b.moneander) ?? []
  const added = done.transactions ?? done.new ?? 0
  return (
    <section className="box" role="status">
      <strong>{tr('Import fertig')}</strong>
      <p>
        {tr('{0}{1} übernommen{2}{3}{4}.', plural(added, tr('Umsatz'), tr('Umsätze')), !!done.trades && ' ' + tr('und {0}', plural(done.trades, tr('Kauf oder Verkauf'), tr('Käufe und Verkäufe'))), done.rules !== undefined && tr(', dazu {0}', plural(done.rules, tr('Regel'), tr('Regeln'))), done.known ? tr(', {0} kannte Moneander schon', done.known) : '', done.unsure ? tr(', {0} davon möglicherweise doppelt', done.unsure) : '')}
      </p>
      {done.incomplete && <p>{tr('In der Datei stehen mehr Verkäufe als Käufe, der Anfang fehlt also. Exportiere am besten noch einmal den ganzen Zeitraum. Was schon da ist, wird nicht doppelt angelegt.')}</p>}
      {done.balances && (wrong.length
        ? <p>{tr('Bei')}{' '}{wrong.map((b) => tr('{0} (Actual {1}, Moneander {2})', b.name, eur(b.actual), eur(b.moneander))).join(', ')}{' '}{tr('stimmt die Summe nicht überein. Mache den Import am besten rückgängig und melde den Fehler.')}</p>
        : <p>{tr('Alle Kontosummen stimmen mit Actual überein.')}</p>)}
      <Link to="/">{tr('Zur Übersicht')}</Link>
    </section>
  )
}

/** Where a new account goes; the space select also offers existing accounts. */
function useTargets(start: Record<string, string>, accounts: Account[]) {
  const [targets, setTargets] = useState(start)
  const [names, setNames] = useState<Record<string, string>>({})
  const [types, setTypes] = useState<Record<string, Kind>>({})
  const existing = accounts.map((a) => ({ id: a.id, name: a.name, space: a.space }))
  const target = (key: string, name: string, kind: Kind) => {
    const [action, id] = targets[key].split(':')
    if (action === 'link') return { action, account_id: Number(id) }
    if (action === 'new') return { action: 'create', space_id: Number(id), name: names[key] ?? name, kind: types[key] ?? kind }
    return { action: 'skip' }
  }
  const fields = (key: string, name: string, kind: Kind) => (
    <>
      <TargetSelect label={tr('Ziel für {0}', name)} value={targets[key]} existing={existing} onChange={(v) => setTargets({ ...targets, [key]: v })} />
      {targets[key].startsWith('new') && (
        <div className="pair">
          <input aria-label={tr('Name für {0}', name)} value={names[key] ?? name} onChange={(e) => setNames({ ...names, [key]: e.target.value })} />
          <select aria-label={tr('Art von {0}', name)} value={types[key] ?? kind} onChange={(e) => setTypes({ ...types, [key]: e.target.value as Kind })}>{Object.entries(kinds).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        </div>
      )}
    </>
  )
  const any = Object.values(targets).some((t) => !t.startsWith('skip'))
  return { target, fields, any }
}

function useHome() {
  const { me, space } = useView()
  return space === 'all' ? me.spaces[0].id : Number(space)
}

function FileTargets({ data, accounts, done, cancel }: { data: { token: string; statements: Statement[] }; accounts: Account[]; done: (d: Done) => void; cancel: () => void }) {
  const home = useHome()
  const { busy, run } = useAction()
  const { target, fields, any } = useTargets(Object.fromEntries(data.statements.map((s) => [s.index, s.suggestion ? `link:${s.suggestion}` : `new:${home}`])), accounts)
  const known = data.statements.reduce((n, s) => n + s.categories, 0)
  const [sort, setSort] = useState(data.statements.some((s) => s.categories > 0 && s.own_categories))
  const nameOf = (s: Statement) => s.label.replace(/ \(CSV\)$/, '')
  const save = () => run(async () => done(await change<Done>('POST', '/import/file/commit', {
    token: data.token, categories: sort, targets: data.statements.map((s) => ({ index: s.index, ...target(String(s.index), nameOf(s), s.kind) })),
  })))
  return (
    <Form onSubmit={save}>
      {data.statements.map((s) => (
        <fieldset key={s.index} className="card">
          <legend>{s.label}{s.iban && ` …${s.iban.slice(-4)}`}</legend>
          <p>{[s.trades > 0 && plural(s.trades, tr('Kauf oder Verkauf'), tr('Käufe und Verkäufe')), (s.count > 0 || !s.trades) && plural(s.count, tr('Umsatz'), tr('Umsätze'))].filter(Boolean).join(', ')}{s.from && ' ' + tr('vom {0} bis {1}', fullDay(s.from), fullDay(s.to!))}{s.balance !== null && tr(', Kontostand {0}', eur(s.balance))}</p>
          <div className="rows small">{s.sample.map((b, i) => <div key={i}><span className="muted">{day(b.date)}</span><span className="grow ellipsis">{b.payee}</span><span className="num">{eur(b.amount)}</span></div>)}</div>
          {fields(String(s.index), nameOf(s), s.kind)}
        </fieldset>
      ))}
      {known > 0 && <Check checked={sort} onChange={setSort} label={<>{tr('Kategorien aus der Datei übernehmen')} <small>{tr('Fehlende legt Moneander an. Ohne Häkchen ordnet es alles selbst ein.')}</small></>} />}
      <div className="actions"><Button look="main" type="submit" disabled={busy || !any}>{busy ? tr('Importiere …') : tr('Importieren')}</Button><Button onClick={cancel}>{tr('Abbrechen')}</Button></div>
    </Form>
  )
}

function ActualTargets({ data, accounts, done, cancel }: { data: ActualPreview; accounts: Account[]; done: (d: Done) => void; cancel: () => void }) {
  const home = useHome()
  const { busy, run } = useAction()
  const { target, fields, any } = useTargets(Object.fromEntries(data.accounts.map((a) => [a.id, `new:${home}`])), accounts)
  const [off, setOff] = useState<string[]>([])
  const [cutoff, setCutoff] = useState('')
  const save = () => run(async () => done(await change<Done>('POST', '/import/actual/commit', {
    token: data.token, cutoff: cutoff || null, rules: data.rules.map((r) => r.id).filter((id) => !off.includes(id)),
    accounts: data.accounts.map((a) => ({ id: a.id, ...target(a.id, a.name, a.kind) })),
  })))
  return (
    <Form onSubmit={save}>
      <h2>{tr('Konten')}</h2>
      {data.accounts.map((a) => (
        <fieldset key={a.id} className="card">
          <legend>{a.name}</legend>
          <p>{tr('{0}{1}, Stand {2}{3}', plural(a.count, tr('Umsatz'), tr('Umsätze')), a.first && ' ' + tr('seit {0}', fullDay(a.first)), eur(a.balance), a.closed && tr(', geschlossen'))}</p>
          {fields(a.id, a.name, a.kind)}
        </fieldset>
      ))}
      <h2>{tr('Regeln')}</h2>
      <p>{tr('{0} übernommen.', plural(data.rules.length - off.length, tr('Regel wird'), tr('Regeln werden')))}</p>
      <details>
        <summary>{tr('Regeln ansehen und auswählen')}</summary>
        {data.rules.map((r) => <Check key={r.id} checked={!off.includes(r.id)} onChange={(on) => setOff(on ? off.filter((x) => x !== r.id) : [...off, r.id])} label={<>{r.text}<small>→ {r.result}</small></>} />)}
      </details>
      {data.refused_rules.length > 0 && (
        <details>
          <summary>{tr('{0} sich nicht übernehmen', plural(data.refused_rules.length, tr('Regel lässt'), tr('Regeln lassen')))}</summary>
          <div className="rows small">{data.refused_rules.map((r, i) => <div key={i}><span className="grow wrap">{r.text}<small>{r.reason}</small></span></div>)}</div>
        </details>
      )}
      {(data.schedules > 0 || data.broken_splits > 0) && (
        <p className="hint">
          {data.schedules > 0 && tr('{0} in Actual, Moneander kennt noch keine.', plural(data.schedules, tr('geplante Buchung bleibt'), tr('geplante Buchungen bleiben'))) + ' '}
          {data.broken_splits > 0 && tr('{0} als ganzer Betrag übernommen.', plural(data.broken_splits, tr('unvollständige Aufteilung wird'), tr('unvollständige Aufteilungen werden')))}
        </p>
      )}
      <Field label={tr('Nur Umsätze bis (freiwillig)')} hint={tr('Nützlich, wenn du ab einem bestimmten Tag alles direkt von der Bank holen willst.')}>{(id) => <input id={id} type="date" value={cutoff} onChange={(e) => setCutoff(e.target.value)} />}</Field>
      <div className="actions"><Button look="main" type="submit" disabled={busy || !any}>{busy ? tr('Importiere …') : tr('Importieren')}</Button><Button onClick={cancel}>{tr('Abbrechen')}</Button></div>
    </Form>
  )
}

function History() {
  const { data } = useApi<Past[]>('/imports')
  const [undo, setUndo] = useState<Past | null>(null)
  if (!data?.length) return null
  return (
    <section>
      <h2>{tr('Bisherige Importe')}</h2>
      <div className="rows">
        {data.map((i) => (
          <div key={i.id} className={i.undone_at ? 'off' : ''}>
            <span className="grow">{i.filename || tr('Datei')}<small>{fullDay(i.created_at)}, {i.undone_at ? tr('rückgängig gemacht') : plural((i.summary.transactions ?? i.summary.new ?? 0) + (i.summary.trades ?? 0), tr('Umsatz'), tr('Umsätze'))}</small></span>
            {!i.undone_at && <button type="button" className="text-button" onClick={() => setUndo(i)}>{tr('Rückgängig machen')}</button>}
          </div>
        ))}
      </div>
      {undo && <Confirm title={tr('Import rückgängig machen?')} text={tr('Die importierten Umsätze, Regeln und leeren Konten werden entfernt, auch deine Änderungen daran. Was die Bank inzwischen selbst geliefert hat, bleibt.')} action={tr('Rückgängig machen')} onYes={() => change('DELETE', `/imports/${undo.id}`)} onClose={() => setUndo(null)} />}
    </section>
  )
}
