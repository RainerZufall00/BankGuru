import { useState } from 'react'
import { api, change, type Account, type Kind, useApi } from '../api'
import { day, eur, fullDay, kinds, plural } from '../format'
import { TargetSelect } from '../sync'
import { Button, Check, Confirm, Field, Form, Link, useAction } from '../ui'
import { useView } from '../view'

interface Statement { index: number; label: string; iban: string | null; kind: Kind; count: number; trades: number; from: string | null; to: string | null; balance: number | null; suggestion: number | null; sample: { date: string; payee: string; amount: number }[] }
interface ActualAccount { id: string; name: string; kind: Kind; offbudget: boolean; closed: boolean; balance: number; count: number; first: string | null }
interface ActualPreview {
  token: string; accounts: ActualAccount[]; rules: { id: string; text: string; result: string }[]
  refused_rules: { text: string; reason: string }[]; schedules: number; splits: number; broken_splits: number
}
interface Done { new?: number; known?: number; unsure?: number; trades?: number; incomplete?: boolean; transactions?: number; rules?: number; categories?: number; transfers?: number; balances?: { name: string; actual: number; bankguru: number }[] }
interface Past { id: number; source: string; filename: string; created_at: string; undone_at: string | null; summary: Done }

export function Import() {
  const [file, setFile] = useState<{ token: string; statements: Statement[] } | null>(null)
  const [actual, setActual] = useState<ActualPreview | null>(null)
  const [done, setDone] = useState<Done | null>(null)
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
  if (file) return <FileTargets data={file} done={finish} cancel={() => setFile(null)} />
  if (actual) return <ActualTargets data={actual} done={finish} cancel={() => setActual(null)} />
  return (
    <>
      {done && <Report done={done} />}
      <div className="columns">
        <section className="card">
          <h2>Actual Budget</h2>
          <p>Übernimmt Konten, Kategorien, Regeln und die ganze Historie. Öffne in Actual die Einstellungen, exportiere die Daten und wähle hier die ZIP-Datei.</p>
          <FileInput label="Export aus Actual wählen" accept=".zip" busy={busy} pick={(f) => send('/import/actual', f, setActual)} />
        </section>
        <section className="card">
          <h2>Kontoauszug</h2>
          <p>CSV-Dateien von DKB, comdirect und Volksbank sowie CAMT- und MT940-Dateien. Schon vorhandene Umsätze erkennt BankGuru wieder.</p>
          <FileInput label="Datei wählen" accept=".csv,.xml,.zip,.sta,.mta,.txt" busy={busy} pick={(f) => send('/import/file', f, setFile)} />
        </section>
        <section className="card">
          <h2>Depot</h2>
          <p>Die CSV-Datei mit allen Transaktionen von Trade Republic, finanzen.net zero oder einem anderen Broker. Wähle beim Export den ganzen Zeitraum, damit die Bestände stimmen.</p>
          <FileInput label="Depot-Datei wählen" accept=".csv,.txt" busy={busy} pick={(f) => send('/import/file', f, setFile)} />
        </section>
      </div>
      <History />
    </>
  )
}

function FileInput({ label, accept, busy, pick }: { label: string; accept: string; busy: boolean; pick: (f: File | undefined) => void }) {
  return (
    <label className={`button main file ${busy ? 'busy' : ''}`}>
      {busy ? 'Lese die Datei …' : label}
      <input type="file" accept={accept} disabled={busy} onChange={(e) => { pick(e.target.files?.[0]); e.target.value = '' }} />
    </label>
  )
}

function Report({ done }: { done: Done }) {
  const wrong = done.balances?.filter((b) => b.actual !== b.bankguru) ?? []
  const added = done.transactions ?? done.new ?? 0
  return (
    <section className="box" role="status">
      <strong>Import fertig</strong>
      <p>
        {plural(added, 'Umsatz', 'Umsätze')}{!!done.trades && ` und ${plural(done.trades, 'Kauf oder Verkauf', 'Käufe und Verkäufe')}`} übernommen
        {done.rules !== undefined && `, dazu ${plural(done.rules, 'Regel', 'Regeln')}`}
        {done.known ? `, ${done.known} kannte BankGuru schon` : ''}
        {done.unsure ? `, ${done.unsure} davon möglicherweise doppelt` : ''}.
      </p>
      {done.incomplete && <p>In der Datei stehen mehr Verkäufe als Käufe, der Anfang fehlt also. Exportiere am besten noch einmal den ganzen Zeitraum. Was schon da ist, wird nicht doppelt angelegt.</p>}
      {done.balances && (wrong.length
        ? <p>Bei {wrong.map((b) => `${b.name} (Actual ${eur(b.actual)}, BankGuru ${eur(b.bankguru)})`).join(', ')} stimmt die Summe nicht überein. Mache den Import am besten rückgängig und melde den Fehler.</p>
        : <p>Alle Kontosummen stimmen mit Actual überein.</p>)}
      <Link to="/">Zur Übersicht</Link>
    </section>
  )
}

/** Where a new account goes; the space select also offers existing accounts. */
function useTargets(start: Record<string, string>) {
  const { data: accounts } = useApi<Account[]>('/accounts')
  const [targets, setTargets] = useState(start)
  const [names, setNames] = useState<Record<string, string>>({})
  const [types, setTypes] = useState<Record<string, Kind>>({})
  const existing = (accounts ?? []).map((a) => ({ id: a.id, name: a.name, space: a.space }))
  const target = (key: string, name: string, kind: Kind) => {
    const [action, id] = targets[key].split(':')
    if (action === 'link') return { action, account_id: Number(id) }
    if (action === 'new') return { action: 'create', space_id: Number(id), name: names[key] ?? name, kind: types[key] ?? kind }
    return { action: 'skip' }
  }
  const fields = (key: string, name: string, kind: Kind) => (
    <>
      <TargetSelect label={`Ziel für ${name}`} value={targets[key]} existing={existing} onChange={(v) => setTargets({ ...targets, [key]: v })} />
      {targets[key].startsWith('new') && (
        <div className="pair">
          <input aria-label={`Name für ${name}`} value={names[key] ?? name} onChange={(e) => setNames({ ...names, [key]: e.target.value })} />
          <select aria-label={`Art von ${name}`} value={types[key] ?? kind} onChange={(e) => setTypes({ ...types, [key]: e.target.value as Kind })}>{Object.entries(kinds).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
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

function FileTargets({ data, done, cancel }: { data: { token: string; statements: Statement[] }; done: (d: Done) => void; cancel: () => void }) {
  const home = useHome()
  const { busy, run } = useAction()
  const { target, fields, any } = useTargets(Object.fromEntries(data.statements.map((s) => [s.index, s.suggestion ? `link:${s.suggestion}` : `new:${home}`])))
  const nameOf = (s: Statement) => s.label.replace(/ \(CSV\)$/, '')
  const save = () => run(async () => done(await change<Done>('POST', '/import/file/commit', {
    token: data.token, targets: data.statements.map((s) => ({ index: s.index, ...target(String(s.index), nameOf(s), s.kind) })),
  })))
  return (
    <Form onSubmit={save}>
      {data.statements.map((s) => (
        <fieldset key={s.index} className="card">
          <legend>{s.label}{s.iban && ` …${s.iban.slice(-4)}`}</legend>
          <p>{[s.trades > 0 && plural(s.trades, 'Kauf oder Verkauf', 'Käufe und Verkäufe'), (s.count > 0 || !s.trades) && plural(s.count, 'Umsatz', 'Umsätze')].filter(Boolean).join(', ')}{s.from && ` vom ${fullDay(s.from)} bis ${fullDay(s.to!)}`}{s.balance !== null && `, Kontostand ${eur(s.balance)}`}</p>
          <div className="rows small">{s.sample.map((b, i) => <div key={i}><span className="muted">{day(b.date)}</span><span className="grow ellipsis">{b.payee}</span><span className="num">{eur(b.amount)}</span></div>)}</div>
          {fields(String(s.index), nameOf(s), s.kind)}
        </fieldset>
      ))}
      <div className="actions"><Button look="main" type="submit" disabled={busy || !any}>{busy ? 'Importiere …' : 'Importieren'}</Button><Button onClick={cancel}>Abbrechen</Button></div>
    </Form>
  )
}

function ActualTargets({ data, done, cancel }: { data: ActualPreview; done: (d: Done) => void; cancel: () => void }) {
  const home = useHome()
  const { busy, run } = useAction()
  const { target, fields, any } = useTargets(Object.fromEntries(data.accounts.map((a) => [a.id, `new:${home}`])))
  const [off, setOff] = useState<string[]>([])
  const [cutoff, setCutoff] = useState('')
  const save = () => run(async () => done(await change<Done>('POST', '/import/actual/commit', {
    token: data.token, cutoff: cutoff || null, rules: data.rules.map((r) => r.id).filter((id) => !off.includes(id)),
    accounts: data.accounts.map((a) => ({ id: a.id, ...target(a.id, a.name, a.kind) })),
  })))
  return (
    <Form onSubmit={save}>
      <h2>Konten</h2>
      {data.accounts.map((a) => (
        <fieldset key={a.id} className="card">
          <legend>{a.name}</legend>
          <p>{plural(a.count, 'Umsatz', 'Umsätze')}{a.first && ` seit ${fullDay(a.first)}`}, Stand {eur(a.balance)}{a.closed && ', geschlossen'}</p>
          {fields(a.id, a.name, a.kind)}
        </fieldset>
      ))}
      <h2>Regeln</h2>
      <p>{plural(data.rules.length - off.length, 'Regel wird', 'Regeln werden')} übernommen.</p>
      <details>
        <summary>Regeln ansehen und auswählen</summary>
        {data.rules.map((r) => <Check key={r.id} checked={!off.includes(r.id)} onChange={(on) => setOff(on ? off.filter((x) => x !== r.id) : [...off, r.id])} label={<>{r.text}<small>→ {r.result}</small></>} />)}
      </details>
      {data.refused_rules.length > 0 && (
        <details>
          <summary>{plural(data.refused_rules.length, 'Regel lässt', 'Regeln lassen')} sich nicht übernehmen</summary>
          <div className="rows small">{data.refused_rules.map((r, i) => <div key={i}><span className="grow wrap">{r.text}<small>{r.reason}</small></span></div>)}</div>
        </details>
      )}
      {(data.schedules > 0 || data.broken_splits > 0) && (
        <p className="hint">
          {data.schedules > 0 && `${plural(data.schedules, 'geplante Buchung bleibt', 'geplante Buchungen bleiben')} in Actual, BankGuru kennt noch keine. `}
          {data.broken_splits > 0 && `${plural(data.broken_splits, 'unvollständige Aufteilung wird', 'unvollständige Aufteilungen werden')} als ganzer Betrag übernommen.`}
        </p>
      )}
      <Field label="Nur Umsätze bis (freiwillig)" hint="Nützlich, wenn du ab einem bestimmten Tag alles direkt von der Bank holen willst.">{(id) => <input id={id} type="date" value={cutoff} onChange={(e) => setCutoff(e.target.value)} />}</Field>
      <div className="actions"><Button look="main" type="submit" disabled={busy || !any}>{busy ? 'Importiere …' : 'Importieren'}</Button><Button onClick={cancel}>Abbrechen</Button></div>
    </Form>
  )
}

function History() {
  const { data } = useApi<Past[]>('/imports')
  const [undo, setUndo] = useState<Past | null>(null)
  if (!data?.length) return null
  return (
    <section>
      <h2>Bisherige Importe</h2>
      <div className="rows">
        {data.map((i) => (
          <div key={i.id} className={i.undone_at ? 'off' : ''}>
            <span className="grow">{i.filename || 'Datei'}<small>{fullDay(i.created_at)}, {i.undone_at ? 'rückgängig gemacht' : plural((i.summary.transactions ?? i.summary.new ?? 0) + (i.summary.trades ?? 0), 'Umsatz', 'Umsätze')}</small></span>
            {!i.undone_at && <button type="button" className="text-button" onClick={() => setUndo(i)}>Rückgängig machen</button>}
          </div>
        ))}
      </div>
      {undo && <Confirm title="Import rückgängig machen?" text="Die importierten Umsätze, Regeln und leeren Konten werden entfernt, auch deine Änderungen daran. Was die Bank inzwischen selbst geliefert hat, bleibt." action="Rückgängig machen" onYes={() => change('DELETE', `/imports/${undo.id}`)} onClose={() => setUndo(null)} />}
    </section>
  )
}
