import { type ReactNode, useEffect, useState } from 'react'
import { api, change, refresh, type Connection, type Job, useApi } from '../api'
import { tr } from '../i18n'
import { JobSteps, useJob } from '../sync'
import { Button, Check, Chevron, Dialog, Field, Form, go, Link, Problem, useAction } from '../ui'
import { useView } from '../view'

type Way = 'fints' | 'comdirect' | 'enablebanking' | 'traderepublic' | 'file'
/** The first way is the one we recommend; fints is the place in the server's list of FinTS banks. */
interface Bank { id: string; name: string; ways: Way[]; fints: number; about: string }
const BANKS: Bank[] = [
  { id: 'dkb', name: 'DKB', ways: ['fints', 'enablebanking', 'file'], fints: 0, about: tr('Girokonto, Kreditkarte und Depot') },
  { id: 'comdirect', name: 'comdirect', ways: ['comdirect', 'enablebanking', 'file'], fints: 3, about: tr('Girokonto, Tagesgeld und Depot') },
  { id: 'volksbank', name: tr('Volksbank, Raiffeisenbank'), ways: ['fints', 'enablebanking', 'file'], fints: 1, about: tr('Girokonto und Tagesgeld') },
  { id: 'traderepublic', name: 'Trade Republic', ways: ['file', 'traderepublic'], fints: 3, about: tr('Depot') },
  { id: 'zero', name: 'finanzen.net zero', ways: ['file'], fints: 3, about: tr('Depot') },
  { id: 'other', name: tr('Andere Bank'), ways: ['fints', 'enablebanking', 'file'], fints: 3, about: tr('Sparkasse, ING und viele mehr') },
]
const isBroker = (b: Bank) => b.id === 'traderepublic' || b.id === 'zero'

function about(way: Way, bank: Bank, options: Options): { name: string; text: string; good: string[]; bad: string[] } {
  const direct = tr('Deine Umsätze gehen nur von der Bank zu deinem Server.')
  const login = tr('Moneander bekommt deine Zugangsdaten. Die PIN musst du aber nicht speichern.')
  switch (way) {
    case 'fints':
      return {
        name: tr('Direkt über FinTS'), text: tr('Der deutsche Standard, mit dem auch andere Finanzprogramme arbeiten.'),
        good: [direct, tr('Bei manchen Banken kommt auch das Depot mit.')],
        bad: [
          bank.id === 'dkb' ? tr('Die DKB verlangt wahrscheinlich jedes Mal eine Freigabe. Du rufst dann auf Knopfdruck ab.') : tr('Verlangt deine Bank jedes Mal eine Freigabe, rufst du auf Knopfdruck ab.'),
          ...(options.fints_product_id ? [] : [tr('Du brauchst einmalig eine kostenlose Produkt-ID. Das kann einige Wochen dauern.')]), login,
        ],
      }
    case 'comdirect':
      return {
        name: tr('Direkt über comdirect'), text: tr('Die eigene Schnittstelle der Bank.'),
        good: [direct, tr('Mit Depot und aktuellen Kursen.'), tr('Den Zugang schaltest du selbst frei, ohne Wartezeit.')],
        bad: [tr('Jeder Abruf braucht eine Freigabe, er geht also nur auf Knopfdruck.'), login],
      }
    case 'enablebanking':
      return {
        name: tr('Automatisch über Enable Banking'), text: tr('Ein Dienstleister, der die Umsätze bei der Bank abholt und an Moneander weitergibt.'),
        good: [tr('Läuft mehrmals am Tag von selbst im Hintergrund.'), tr('Deine PIN gibst du nur bei der Bank ein.')],
        bad: [tr('Deine Umsätze gehen über diesen Dienstleister.'), tr('Depots sind nicht dabei.'), tr('Die Erlaubnis erneuerst du etwa alle 180 Tage.'), ...(options.enablebanking ? [] : [tr('Du brauchst dort einmalig ein kostenloses Konto.')])],
      }
    case 'traderepublic':
      return {
        name: tr('Automatisch über einen inoffiziellen Zugang'), text: tr('Moneander liest Bestand, Kurse und Guthaben wie die Web-App.'),
        good: [tr('Der Wert deines Depots ist aktuell.'), tr('Nach einer Freigabe läuft es bis zu 24 Stunden von selbst.')],
        bad: [
          tr('Trade Republic bietet dafür keine offizielle Schnittstelle. Der Zugang kann jederzeit ausfallen, und Trade Republic könnte ihn untersagen oder dein Konto deswegen einschränken.'),
          tr('Käufe, Verkäufe und Dividenden kommen weiter aus der Datei.'), login,
        ],
      }
    case 'file':
      return {
        name: tr('Datei importieren'), text: isBroker(bank) ? tr('Du lädst deine Käufe und Verkäufe als CSV-Datei herunter.') : tr('Du lädst deine Umsätze im Onlinebanking als Datei herunter.'),
        good: [tr('Funktioniert sofort und ohne Zugangsdaten.'), tr('Später kannst du trotzdem noch auf einen Abruf umsteigen.')].slice(0, isBroker(bank) ? 1 : 2),
        bad: [tr('Neue Umsätze kommen erst mit der nächsten Datei.'), ...(isBroker(bank) ? [tr('Die Datei enthält keine aktuellen Kurse.')] : [])],
      }
  }
}

const Out = ({ to, children }: { to: string; children: ReactNode }) => <a href={to} target="_blank" rel="noreferrer">{children}</a>

/** What to have at hand before signing in. */
function preparation(way: Way, bank: Bank, options: Options): ReactNode[] {
  switch (way) {
    case 'fints':
      return [
        ...(options.fints_product_id ? [] : [
          <>{tr('Beantrage die Produkt-ID auf')} <Out to="https://www.fints.org/de/hersteller/produktregistrierung">fints.org</Out>. {tr('Sie gilt für alle Banken und kommt per E-Mail.')}</>,
        ]),
        tr('Lege Anmeldename und PIN deines Onlinebankings bereit.'),
        ...(bank.id === 'dkb' ? [] : [tr('Suche auf der Seite deiner Bank nach „FinTS“ oder „HBCI“. Dort stehen Bankleitzahl und FinTS-Adresse.')]),
        tr('Halte dein Handy bereit, um die Anmeldung in der App deiner Bank zu bestätigen.'),
      ]
    case 'comdirect':
      return [
        <>{tr('Schalte im persönlichen Bereich von comdirect den API-Zugang frei.')} <Out to="https://www.comdirect.de/cms/kontakt-zugaenge-api.html">{tr('Anleitung der Bank')}</Out></>,
        tr('Dort bekommst du eine Client-ID und ein Client-Secret. Kopiere beides.'),
        tr('Lege Zugangsnummer und PIN bereit und halte dein Handy für die Freigabe bereit.'),
      ]
    case 'enablebanking':
      return [
        ...(options.enablebanking ? [] : [
          <>{tr('Lege auf')} <Out to="https://enablebanking.com/">enablebanking.com</Out> {tr('ein kostenloses Konto an.')}</>,
          tr('Lege dort eine Anwendung an. Für deine eigenen Konten genügt der eingeschränkte Zugang.'),
          <>{tr('Trage als Redirect-URL diese Adresse ein:')} <strong className="wrap">{localStorage.getItem('eb-redirect') ?? `${options.public_url || location.origin}/eb`}</strong></>,
          tr('Lade den privaten Schlüssel als .pem-Datei herunter und kopiere die App-ID.'),
        ]),
        tr('Halte die Zugangsdaten deiner Bank bereit. Du gibst sie nur auf der Seite der Bank ein.'),
      ]
    case 'traderepublic':
      return [tr('Lege Handynummer und PIN deines Trade-Republic-Kontos bereit.'), tr('Halte dein Handy bereit, um die Anmeldung in der App zu bestätigen.')]
    case 'file':
      return isBroker(bank)
        ? [tr('Lade bei deinem Anbieter alle Käufe und Verkäufe als CSV-Datei herunter, am besten über den ganzen Zeitraum.'), tr('Wähle die Datei auf der nächsten Seite aus. Moneander zeigt dir, was darin steht, bevor etwas gespeichert wird.')]
        : [
            tr('Melde dich im Onlinebanking an und öffne die Umsätze des Kontos.'),
            tr('Wähle einen möglichst langen Zeitraum und lade die Umsätze als CSV-, CAMT- oder MT940-Datei herunter.'),
            tr('Wähle die Datei auf der nächsten Seite aus. Moneander zeigt dir, was darin steht, bevor etwas gespeichert wird.'),
          ]
  }
}

const Mark = ({ good }: { good: boolean }) => (
  <svg className={good ? 'good' : 'bad'} role="img" aria-label={good ? tr('Vorteil') : tr('Nachteil')} width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="2"><path d={good ? 'm2 9 4 4 8-10' : 'M2 8h12'} /></svg>
)

const STEPS = [tr('Bank'), tr('Weg'), tr('Vorbereiten'), tr('Anmelden'), tr('Konten')]

/** Leads from the bank to the first fetched bookings, one decision per page. */
export function Connect({ query }: { query: URLSearchParams }) {
  const { data: options, error } = useApi<Options>('/bank-options')
  const [bank, setBank] = useState<Bank | null>(null)
  const [way, setWay] = useState<Way | null>(null)
  const [ready, setReady] = useState(false)
  // Enable Banking comes back here from the bank's page, with a fetch that is already running.
  const [job, setJob] = useState(query.get('job'))
  const [finished, setFinished] = useState(false)
  const step = job ? 4 : !bank ? 0 : !way ? 1 : !ready ? 2 : 3
  const back = () => { if (ready) setReady(false); else if (way) setWay(null); else setBank(null); scrollTo(0, 0) }
  const next = (f: () => void) => { f(); scrollTo(0, 0) }
  if (!options) return <main className="page"><Problem text={error} /></main>
  const started = (j: Job) => next(() => setJob(j.id))
  const again = () => next(() => { setBank(null); setWay(null); setReady(false); setJob(null); setFinished(false); go('/konten/verbinden') })
  return (
    <main className="page narrow">
      {!job && (bank ? <button type="button" className="text-button back" onClick={back}><Chevron dir="left" /> {tr('Zurück')}</button> : <Link to="/konten" className="back"><Chevron dir="left" /> {tr('Konten')}</Link>)}
      <h1>{bank && step > 0 ? tr('{0} verbinden', bank.name) : tr('Bank verbinden')}</h1>
      <ol className="steps" aria-label={tr('Schritte')}>
        {STEPS.map((name, i) => <li key={name} className={i < step || finished ? 'done' : ''} aria-current={i === step && !finished ? 'step' : undefined}>{name}</li>)}
      </ol>
      {step === 0 && (
        <>
          <p>{tr('Welche Bank möchtest du verbinden? Moneander liest nur Umsätze und Kontostände, Überweisungen sind nicht möglich.')}</p>
          <div className="starts ways">{BANKS.map((b) => <button key={b.id} type="button" onClick={() => next(() => setBank(b))}><strong>{b.name}</strong><span>{b.about}</span></button>)}</div>
        </>
      )}
      {step === 1 && (
        <>
          <p>{bank!.ways.length > 1 ? tr('Es gibt mehrere Wege. Du kannst später jederzeit wechseln.') : tr('Hier gibt es bisher nur diesen Weg.')}</p>
          {bank!.ways.map((w, i) => {
            const { name, text, good, bad } = about(w, bank!, options)
            const best = i === 0 && bank!.ways.length > 1
            return (
              <section key={w} className={best ? 'way best' : 'way'}>
                <div className="line"><h2>{name}</h2>{best && <span className="tag">{tr('Empfohlen')}</span>}</div>
                <p>{text}</p>
                <ul className="good-bad">
                  {good.map((g) => <li key={g}><Mark good /><span>{g}</span></li>)}
                  {bad.map((b) => <li key={b}><Mark good={false} /><span>{b}</span></li>)}
                </ul>
                <Button look={i ? 'plain' : 'main'} aria-label={tr('{0} wählen', name)} onClick={() => next(() => setWay(w))}>{tr('Diesen Weg wählen')}</Button>
              </section>
            )
          })}
        </>
      )}
      {step === 2 && (
        <>
          <h2>{about(way!, bank!, options).name}</h2>
          <ol className="numbered">{preparation(way!, bank!, options).map((p, i) => <li key={i}>{p}</li>)}</ol>
          {way === 'fints' && !options.fints_product_id && (
            <div className="box"><strong>{tr('Du musst nicht auf die Produkt-ID warten')}</strong><p>{tr('Fange mit einer Datei aus dem Onlinebanking an. Wenn du die Bank später verbindest, erkennt Moneander Umsätze, die schon da sind.')}</p>
              <button type="button" className="text-button" onClick={() => next(() => setWay('file'))}>{tr('Mit einer Datei anfangen')}</button></div>
          )}
          <div className="actions">
            {way === 'file' ? <Button look="main" onClick={() => go('/mehr/import')}>{tr('Datei auswählen')}</Button> : <Button look="main" onClick={() => next(() => setReady(true))}>{tr('Alles bereit, weiter')}</Button>}
          </div>
        </>
      )}
      {step === 3 && (way === 'fints' ? <FintsForm options={options} first={bank!.fints} started={started} />
        : way === 'comdirect' ? <ComdirectForm started={started} />
        : way === 'traderepublic' ? <TradeRepublicForm started={started} />
        : <EnableForm options={options} started={started} />)}
      {job && <Fetch key={job} id={job} done={() => setFinished(true)} again={again} retry={() => next(() => setJob(null))} />}
    </main>
  )
}

function Fetch({ id, done, again, retry }: { id: string; done: () => void; again: () => void; retry: () => void }) {
  const state = useJob(() => api<Job>('GET', `/jobs/${id}`))
  const { job, failed, over } = state
  const { data: connections } = useApi<Connection[]>(over ? '/connections' : null)
  const mine = connections?.find((c) => c.id === job?.connection_id)
  const { space, setSpace } = useView()
  useEffect(() => {
    if (job?.state !== 'done') return
    done()
    // What was just fetched should be visible on the next page.
    const homes = job.result.spaces ?? []
    if (space !== 'all' && homes.some((h) => String(h) !== space)) setSpace(homes.length > 1 ? 'all' : String(homes[0]))
  }, [job?.state])
  return (
    <>
      <h2>{failed ? tr('Das hat nicht geklappt') : over ? tr('Geschafft') : tr('Umsätze abrufen')}</h2>
      <JobSteps state={state} />
      {!over && <div className="actions"><Button onClick={() => { state.cancel(); go('/konten') }}>{tr('Abbrechen')}</Button></div>}
      {failed && (
        <>
          <p>{mine ? tr('Der Zugang ist gespeichert. Unter „Konten“ kannst du den Abruf noch einmal starten oder den Zugang entfernen.') : tr('Prüfe deine Angaben und versuche es noch einmal.')}</p>
          <div className="actions">{mine ? <Button look="main" onClick={() => go('/konten')}>{tr('Zu den Konten')}</Button> : <Button look="main" onClick={retry}>{tr('Noch einmal versuchen')}</Button>}</div>
        </>
      )}
      {job?.state === 'done' && (
        <>
          <p>{mine?.auto ? tr('Ab jetzt holt Moneander neue Umsätze von selbst.')
            : mine?.needs_approval === false && mine.provider === 'fints' ? tr('Deine Bank verlangt nicht jedes Mal eine Freigabe. Unter „Konten“ kannst du deshalb „Automatisch abrufen“ einschalten.')
            : tr('Neue Umsätze holst du ab jetzt unter „Konten“ mit „Jetzt abrufen“.')}</p>
          <div className="actions">
            <Button look="main" onClick={() => go('/')}>{tr('Zur Übersicht')}</Button>
            <Button onClick={again}>{tr('Noch eine Bank verbinden')}</Button>
            <Link to="/konten">{tr('Zu den Konten')}</Link>
          </div>
        </>
      )}
    </>
  )
}

export function RenewDialog({ renew, onClose }: { renew: Connection; onClose: () => void }) {
  const { showJob } = useView()
  const { data: options } = useApi<Options>('/bank-options')
  return (
    <Dialog title={tr('Erlaubnis erneuern')} onClose={onClose}>
      {options ? <EnableForm options={options} renew={renew} started={(job) => { onClose(); showJob(job.id) }} /> : <p className="waiting">{tr('Einen Moment …')}</p>}
    </Dialog>
  )
}

// --- signing in, one form per way ---------------------------------------------------------

interface Options { fints_banks: { name: string; blz: string; url: string }[]; fints_product_id: boolean; enablebanking: string | null; public_url: string }

type Started = (job: Job) => void
function useConnect(started: Started) {
  const { busy, run } = useAction()
  const connect = (body: object) => run(async () => {
    const { job } = await api<{ job: Job }>('POST', '/connections', body)
    refresh()
    started(job)
  })
  return { busy, connect }
}

const KeepPin = ({ on, set }: { on: boolean; set: (v: boolean) => void }) => (
  <Check checked={on} onChange={set} label={<>{tr('PIN verschlüsselt speichern')}{' '}<small>{tr('Ohne Häkchen fragt Moneander bei jedem Abruf danach.')}</small></>} />
)

function FintsForm({ options, first, started }: { options: Options; first: number; started: Started }) {
  const { me } = useView()
  const { busy, connect } = useConnect(started)
  const { busy: saving, run } = useAction()
  const [bank, setBank] = useState(first)
  const [f, setF] = useState({ blz: options.fints_banks[first].blz, url: options.fints_banks[first].url, login: '', pin: '' })
  const [keep, setKeep] = useState(false)
  const [product, setProduct] = useState('')
  if (!options.fints_product_id) {
    return (
      <Form onSubmit={() => run(() => change('PUT', '/settings/fints-product-id', { value: product.trim() }))}>
        <p>{tr('Trage zuerst die Produkt-ID ein, die du per E-Mail bekommen hast. Das ist nur einmal nötig.')}</p>
        {me.is_admin ? (
          <>
            <Field label={tr('Produkt-ID')}>{(id) => <input id={id} autoComplete="off" value={product} onChange={(e) => setProduct(e.target.value)} />}</Field>
            <Button look="main" type="submit" disabled={saving || !product.trim()}>{tr('Weiter')}</Button>
          </>
        ) : <p>{tr('Eintragen kann sie, wer Moneander verwaltet.')}</p>}
      </Form>
    )
  }
  const choose = (i: number) => {
    setBank(i)
    setF({ ...f, blz: options.fints_banks[i].blz, url: options.fints_banks[i].url })
  }
  const name = options.fints_banks[bank].name
  return (
    <Form onSubmit={() => connect({ provider: 'fints', name: name.replace(/ (\/|\().*/, ''), ...f, save_pin: keep })}>
      <Field label={tr('Bank')}>{(id) => <select id={id} value={bank} onChange={(e) => choose(Number(e.target.value))}>{options.fints_banks.map((b, i) => <option key={b.name} value={i}>{b.name}</option>)}</select>}</Field>
      {name !== 'DKB' && (
        <>
          <Field label={tr('Bankleitzahl')}>{(id) => <input id={id} inputMode="numeric" maxLength={8} value={f.blz} onChange={(e) => setF({ ...f, blz: e.target.value })} />}</Field>
          <Field label={tr('FinTS-Adresse')} hint={tr('Steht bei den Hinweisen deiner Bank zu FinTS oder HBCI.')}>{(id) => <input id={id} value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} />}</Field>
        </>
      )}
      <Field label={tr('Anmeldename')}>{(id) => <input id={id} autoComplete="off" value={f.login} onChange={(e) => setF({ ...f, login: e.target.value })} />}</Field>
      <Field label={tr('PIN oder Passwort')}>{(id) => <input id={id} type="password" autoComplete="off" value={f.pin} onChange={(e) => setF({ ...f, pin: e.target.value })} />}</Field>
      <KeepPin on={keep} set={setKeep} />
      <Button look="main" type="submit" disabled={busy || !f.login || !f.pin || f.blz.length !== 8}>{tr('Verbinden')}</Button>
    </Form>
  )
}

function ComdirectForm({ started }: { started: Started }) {
  const { busy, connect } = useConnect(started)
  const [f, setF] = useState({ login: '', pin: '', client_id: '', client_secret: '' })
  const [keep, setKeep] = useState(false)
  const input = (key: keyof typeof f, label: string, secret = false, hint?: string) => (
    <Field label={label} hint={hint}>{(id) => <input id={id} type={secret ? 'password' : 'text'} autoComplete="off" value={f[key]} onChange={(e) => setF({ ...f, [key]: e.target.value })} />}</Field>
  )
  return (
    <Form onSubmit={() => connect({ provider: 'comdirect', name: 'comdirect', ...f, save_pin: keep })}>
      {input('client_id', 'Client-ID')}
      {input('client_secret', 'Client-Secret', true)}
      {input('login', tr('Zugangsnummer'))}
      {input('pin', 'PIN', true)}
      <KeepPin on={keep} set={setKeep} />
      <Button look="main" type="submit" disabled={busy || Object.values(f).some((v) => !v.trim())}>{tr('Verbinden')}</Button>
    </Form>
  )
}

function TradeRepublicForm({ started }: { started: Started }) {
  const { busy, connect } = useConnect(started)
  const [f, setF] = useState({ login: '', pin: '' })
  const [keep, setKeep] = useState(false)
  return (
    <Form onSubmit={() => connect({ provider: 'traderepublic', name: 'Trade Republic', ...f, save_pin: keep })}>
      <Field label={tr('Handynummer')}>{(id) => <input id={id} type="tel" autoComplete="off" value={f.login} onChange={(e) => setF({ ...f, login: e.target.value })} />}</Field>
      <Field label="PIN">{(id) => <input id={id} type="password" inputMode="numeric" autoComplete="off" value={f.pin} onChange={(e) => setF({ ...f, pin: e.target.value })} />}</Field>
      <KeepPin on={keep} set={setKeep} />
      <Button look="main" type="submit" disabled={busy || !f.login.trim() || !f.pin}>{tr('Verbinden')}</Button>
    </Form>
  )
}

function EnableForm({ options, renew, started }: { options: Options; renew?: Connection; started: Started }) {
  const { busy, run } = useAction()
  const [redirect, setRedirect] = useState(() => localStorage.getItem('eb-redirect') ?? `${options.public_url || location.origin}/eb`)
  const [app, setApp] = useState({ app_id: '', private_key: '' })
  const { data: banks, error } = useApi<{ name: string; max_seconds: number }[]>(options.enablebanking ? '/enablebanking/banks' : null)
  const [bank, setBank] = useState(renew?.config.bank ?? '')
  const [url, setUrl] = useState('')
  const [pasted, setPasted] = useState('')
  const [change_, setChange] = useState(false)
  const back = (
    <Field label={tr('Adresse für den Rücksprung')} hint={tr('Trage genau diese Adresse bei Enable Banking als Redirect-URL ein. Ist dein Server nur ohne https erreichbar, geht auch https://localhost/eb. Dann kopierst du die Adresse am Ende von Hand.')}>
      {(id) => <input id={id} value={redirect} onChange={(e) => { setRedirect(e.target.value); localStorage.setItem('eb-redirect', e.target.value) }} />}
    </Field>
  )
  if (!options.enablebanking || change_) {
    return (
      <Form onSubmit={() => run(async () => { await change('PUT', '/enablebanking', app); setChange(false) })}>
        {back}
        <Field label="App-ID">{(id) => <input id={id} autoComplete="off" value={app.app_id} onChange={(e) => setApp({ ...app, app_id: e.target.value })} />}</Field>
        <Field label={tr('Privater Schlüssel (.pem-Datei)')} hint={tr('Er wird verschlüsselt auf deinem Server gespeichert.')}>
          {(id) => <input id={id} type="file" accept=".pem,.key,text/plain" onChange={async (e) => { const file = e.target.files?.[0]; if (file) { const text = await file.text(); setApp((a) => ({ ...a, private_key: text })) } }} />}
        </Field>
        <Button look="main" type="submit" disabled={busy || !app.app_id || !app.private_key}>{tr('Weiter')}</Button>
      </Form>
    )
  }
  if (url) {
    return (
      <Form onSubmit={() => run(async () => started(await finishEnable(pasted)))}>
        <p>{tr('Melde dich jetzt bei deiner Bank an und erlaube den Lesezugriff. Danach landest du wieder bei Moneander.')}</p>
        <a className="button accent" href={url} target="_blank" rel="noreferrer">{tr('Zur Anmeldung bei der Bank')}</a>
        <Field label={tr('Du siehst danach eine Fehlerseite?')} hint={tr('Kopiere die vollständige Adresse aus der Adresszeile des Browsers hierher.')}>
          {(id) => <input id={id} placeholder="https://…/eb?code=…" value={pasted} onChange={(e) => setPasted(e.target.value)} />}
        </Field>
        <Button type="submit" disabled={busy || !pasted.includes('code=')}>{tr('Mit dieser Adresse verbinden')}</Button>
      </Form>
    )
  }
  const start = () => run(async () => {
    const chosen = banks?.find((b) => b.name === bank)
    const answer = await api<{ url: string }>('POST', '/enablebanking/start', { bank, max_seconds: chosen?.max_seconds, redirect_url: redirect, connection_id: renew?.id })
    setUrl(answer.url)
  })
  return (
    <Form onSubmit={start}>
      <Problem text={error} />
      <Field label={tr('Bank')}>
        {(id) => <select id={id} value={bank} disabled={!banks || !!renew} onChange={(e) => setBank(e.target.value)}><option value="">{banks ? tr('Bitte wählen') : tr('Lade Banken …')}</option>{banks?.map((b) => <option key={b.name}>{b.name}</option>)}</select>}
      </Field>
      {back}
      <div className="actions">
        <Button look="main" type="submit" disabled={busy || !bank}>{tr('Weiter')}</Button>
        <button type="button" className="text-button" onClick={() => setChange(true)}>{tr('App-ID oder Schlüssel ändern')}</button>
      </div>
    </Form>
  )
}

export async function finishEnable(address: string): Promise<Job> {
  const params = new URLSearchParams(address.slice(address.indexOf('?') + 1))
  const code = params.get('code')
  const state = params.get('state')
  if (!code || !state) throw new Error(params.get('error_description') ?? tr('Die Bank hat den Zugriff nicht erlaubt.'))
  const job = await api<Job>('POST', '/enablebanking/finish', { code, state })
  refresh()
  return job
}
