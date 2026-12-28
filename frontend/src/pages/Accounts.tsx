import { useState } from 'react'
import { api, change, refresh, type Account, type Connection, type Job, type Kind, useApi } from '../api'
import { ago, count, day, eur, euroInput, fullDay, kinds, parseEuro, parseNumber, plural } from '../format'
import { tr } from '../i18n'
import { Button, Check, Confirm, Dialog, Field, Form, Link, Problem, useAction } from '../ui'
import { useView } from '../view'
import { WealthChart } from '../wealth'

export function Accounts({ query }: { query: URLSearchParams }) {
  const { space, startSync, me } = useView()
  const { data: accounts, error } = useApi<Account[]>('/accounts')
  const { data: connections } = useApi<Connection[]>('/connections')
  const [edit, setEdit] = useState<Account | 'new' | null>(null)
  const [connect, setConnect] = useState<Connection | boolean>(query.has('neu'))
  if (!accounts || !connections) return <main className="page"><Problem text={error} /></main>
  const mine = accounts.filter((a) => space === 'all' || String(a.space_id) === space)
  const groups: [string, Account[]][] = [
    [tr('Bankkonten'), mine.filter((a) => a.kind !== 'depot' && !a.closed)],
    [tr('Depots'), mine.filter((a) => a.kind === 'depot' && !a.closed)],
    [tr('Geschlossen'), mine.filter((a) => a.closed)],
  ]
  return (
    <main className="page columns">
      <div className="stack wide">
        <div className="line">
          <h1>{tr('Konten')}</h1>
          <Button onClick={() => setEdit('new')}>{tr('Konto anlegen')}</Button>
        </div>
        {mine.length > 0 && <WealthChart />}
        {!mine.length && <p>{tr('Hier ist noch kein Konto. Verbinde eine Bank, importiere einen Kontoauszug oder lege eines von Hand an.')}</p>}
        {groups.map(([title, list]) => list.length > 0 && (
          <section key={title}>
            <div className="line"><h2>{title}</h2><span className="muted">{tr('zusammen {0}', eur(list.reduce((n, a) => n + a.balance, 0), true))}</span></div>
            <div className="rows">
              {list.map((a) => <AccountRow key={a.id} a={a} many={me.spaces.length > 1} edit={() => setEdit(a)} />)}
            </div>
          </section>
        ))}
      </div>
      <section>
        <div className="line"><h2>{tr('Bankzugänge')}</h2><Button look="main" onClick={() => setConnect(true)}>{tr('Bank verbinden')}</Button></div>
        {!connections.length && <p>{tr('Noch keine Bank verbunden. BankGuru liest nur Umsätze und Kontostände, Überweisungen sind nicht möglich.')}</p>}
        <div className="stack">
          {connections.map((c) => <ConnectionCard key={c.id} c={c} sync={() => startSync(c.id)} renew={() => setConnect(c)} />)}
        </div>
      </section>
      {edit && <AccountDialog account={edit === 'new' ? null : edit} onClose={() => setEdit(null)} />}
      {connect && <ConnectDialog renew={typeof connect === 'object' ? connect : null} onClose={() => setConnect(false)} />}
    </main>
  )
}

function AccountRow({ a, many, edit }: { a: Account; many: boolean; edit: () => void }) {
  const [open, setOpen] = useState(false)
  const [price, setPrice] = useState<Account['holdings'][0] | null>(null)
  const invested = a.holdings.reduce((n, h) => n + h.value, 0)
  const dated = a.kind === 'depot' ? a.balance_at : a.newest
  const positions = plural(a.holdings.length, tr('Position'), tr('Positionen'))
  const facts = [many && a.space, a.iban && `…${a.iban.slice(-4)}`, a.connected ? ago(a.last_sync) : dated && tr('Stand {0}', day(dated)), !a.in_stats && a.kind !== 'depot' && tr('nicht in der Auswertung')]
  return (
    <>
      <div>
        <span className="grow">
          <Link to={`/umsaetze?account=${a.id}`}>{a.name}</Link>
          <small>{facts.filter(Boolean).join(' · ')}</small>
        </span>
        <span className="num">{eur(a.balance)}</span>
        <button type="button" className="text-button" aria-label={tr('{0} bearbeiten', a.name)} onClick={edit}>{tr('Bearbeiten')}</button>
      </div>
      {a.holdings.length > 0 && (
        <div className="holdings">
          <button type="button" className="text-button" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? tr('{0} ausblenden', positions) : tr('{0} zeigen', positions)}</button>
          {open && a.holdings.map((h) => (
            <div key={h.isin} className="holding">
              <div className="line"><span className="ellipsis">{h.name}</span><span className="num">{eur(h.value)}</span></div>
              <div className="line">
                <small>{[tr('{0} Stück', count(Number(h.quantity), 4)), h.cost && `${eur(Math.abs(h.value - h.cost))} ${h.value < h.cost ? tr('Verlust') : tr('Gewinn')}`, a.from_file && h.as_of && tr('Kurs vom {0}', day(h.as_of))].filter(Boolean).join(' · ')}</small>
                {a.from_file && <button type="button" className="text-button" aria-label={tr('Kurs für {0} eintragen', h.name)} onClick={() => setPrice(h)}>{tr('Kurs eintragen')}</button>}
              </div>
            </div>
          ))}
          {open && a.from_file && a.balance > invested && <div className="line"><span>{tr('Guthaben im Depot')}</span><span className="num">{eur(a.balance - invested)}</span></div>}
          {open && a.from_file && <p className="hint">{tr('Die Datei enthält keine aktuellen Kurse. Es zählt der Kurs deines letzten Kaufs oder Verkaufs, bis du einen neueren einträgst.')}</p>}
          {price && <PriceDialog account={a.id} holding={price} onClose={() => setPrice(null)} />}
        </div>
      )}
    </>
  )
}

function PriceDialog({ account, holding, onClose }: { account: number; holding: Account['holdings'][0]; onClose: () => void }) {
  const { busy, run } = useAction()
  const [text, setText] = useState('')
  const price = parseNumber(text)
  return (
    <Dialog title={holding.name} onClose={onClose}>
      <Form onSubmit={() => run(async () => { await change('PUT', `/accounts/${account}/holdings/${encodeURIComponent(holding.isin)}`, { price: String(price) }); onClose() })}>
        <Field label={tr('Kurs heute, in Euro je Stück')} hint={price ? tr('Deine Position ist damit {0} wert.', eur(Math.round(price * Number(holding.quantity) * 100))) : `ISIN ${holding.isin}`}>{(id) => <input id={id} inputMode="decimal" value={text} onChange={(e) => setText(e.target.value)} />}</Field>
        <Button look="main" type="submit" disabled={busy || !price}>{tr('Speichern')}</Button>
      </Form>
    </Dialog>
  )
}

function AccountDialog({ account, onClose }: { account: Account | null; onClose: () => void }) {
  const { me, space } = useView()
  const { busy, run } = useAction()
  const [name, setName] = useState(account?.name ?? '')
  const [kind, setKind] = useState<Kind>(account?.kind ?? 'cash')
  const [home, setHome] = useState(String(account?.space_id ?? (space === 'all' ? me.spaces[0].id : space)))
  const [inStats, setInStats] = useState(account?.in_stats ?? true)
  const [closed, setClosed] = useState(account?.closed ?? false)
  const [balance, setBalance] = useState('')
  const [removing, setRemoving] = useState(false)
  const start = balance.trim() ? parseEuro(balance) : 0
  const byHand = account?.kind === 'depot' && kind === 'depot' && !account.connected && !account.from_file
  const save = () => run(async () => {
    const body = { name: name.trim(), kind, space_id: Number(home), in_stats: inStats, closed }
    if (account) {
      await change('PUT', `/accounts/${account.id}`, body)
      if (byHand && balance.trim()) await change('PUT', `/accounts/${account.id}/value`, { value: start })
    }
    else await change('POST', '/accounts', { ...body, balance: start })
    onClose()
  })
  if (removing && account) {
    return <Confirm title={tr('„{0}“ löschen?', account.name)} action={tr('Endgültig löschen')} onClose={onClose}
      text={tr('Alle Umsätze dieses Kontos werden mit gelöscht. Willst du sie behalten, schließe das Konto stattdessen.')}
      onYes={() => change('DELETE', `/accounts/${account.id}`)} />
  }
  return (
    <Dialog title={account ? tr('Konto bearbeiten') : tr('Konto anlegen')} onClose={onClose}>
      <Form onSubmit={save}>
        <Field label={tr('Name')}>{(id) => <input id={id} value={name} onChange={(e) => setName(e.target.value)} />}</Field>
        <Field label={tr('Art')}>{(id) => <select id={id} value={kind} onChange={(e) => { setKind(e.target.value as Kind); setInStats(e.target.value !== 'depot') }}>{Object.entries(kinds).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>}</Field>
        {me.spaces.length > 1 && (
          <Field label={tr('Bereich')} hint={account ? tr('Beim Verschieben ziehen alle Umsätze mit um.') : undefined}>
            {(id) => <select id={id} value={home} onChange={(e) => setHome(e.target.value)}>{me.spaces.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>}
          </Field>
        )}
        {(!account || byHand) && <Field label={tr('Stand heute in Euro')}>{(id) => <input id={id} inputMode="decimal" placeholder={euroInput(account?.balance ?? 0)} value={balance} onChange={(e) => setBalance(e.target.value)} />}</Field>}
        <Check label={tr('Umsätze in der Übersicht mitzählen')} checked={inStats} onChange={setInStats} />
        {account && <Check label={tr('Konto ist geschlossen')} checked={closed} onChange={setClosed} />}
        <div className="actions">
          <Button look="main" type="submit" disabled={busy || !name.trim() || start === undefined}>{tr('Speichern')}</Button>
          {account && <button type="button" className="text-button danger" onClick={() => setRemoving(true)}>{tr('Löschen')}</button>}
        </div>
      </Form>
    </Dialog>
  )
}

const PROVIDERS = { fints: 'FinTS', comdirect: tr('comdirect-Schnittstelle'), enablebanking: 'Enable Banking', traderepublic: tr('inoffizieller Zugang') }

function ConnectionCard({ c, sync, renew }: { c: Connection; sync: () => void; renew: () => void }) {
  const { busy, run } = useAction()
  const [dialog, setDialog] = useState<'pin' | 'delete' | ''>('')
  const [pin, setPin] = useState('')
  const expiring = c.days_left !== null && c.days_left < 14
  const mode = c.provider === 'traderepublic' ? tr('auf Knopfdruck mit Freigabe, danach bis zu 24 Stunden von selbst') : c.auto ? tr('wird automatisch abgerufen') : c.needs_approval || c.provider === 'comdirect' ? tr('nur auf Knopfdruck, mit Freigabe') : tr('nur auf Knopfdruck')
  return (
    <article className="card">
      <div className="line"><h3>{c.name}</h3><span className="muted">{ago(c.last_sync)}</span></div>
      <p className="muted">{PROVIDERS[c.provider]}, {mode}</p>
      {c.error && <Problem text={c.error} />}
      {expiring && <p className="box warn">{tr('{0} Erneuere sie, damit der Abruf weitergeht.', c.days_left! < 0 ? tr('Die Erlaubnis ist abgelaufen.') : tr('Die Erlaubnis endet am {0}.', fullDay(c.valid_until!)))}</p>}
      <div className="actions">
        <Button look={expiring ? 'plain' : 'accent'} onClick={sync}>{tr('Jetzt abrufen')}</Button>
        {c.provider === 'enablebanking' && <Button look={expiring ? 'accent' : 'plain'} onClick={renew}>{tr('Erlaubnis erneuern')}</Button>}
      </div>
      {(c.provider === 'fints' || c.provider === 'enablebanking') && c.needs_approval === false && (
        <Check label={tr('Automatisch abrufen')} checked={c.auto} disabled={busy} onChange={(auto) => run(() => (auto && c.provider === 'fints' && !c.has_pin ? Promise.resolve(setDialog('pin')) : change('PATCH', `/connections/${c.id}`, { auto })))} />
      )}
      <details>
        <summary>{tr('Verwalten')}</summary>
        {c.accounts.map((a) => (
          <div key={a.external_id} className="line">
            <span className="ellipsis">{a.name} <span className="muted">→ {a.account ?? tr('nicht übernommen')}</span></span>
            <button type="button" className="text-button" onClick={() => run(() => change('DELETE', `/connections/${c.id}/accounts/${encodeURIComponent(a.external_id)}`))}>{tr('Neu zuordnen')}</button>
          </div>
        ))}
        {c.provider !== 'enablebanking' && (c.has_pin
          ? <button type="button" className="text-button" onClick={() => run(() => change('PATCH', `/connections/${c.id}`, { pin: '' }))}>{tr('Gespeicherte PIN löschen')}</button>
          : <button type="button" className="text-button" onClick={() => setDialog('pin')}>{tr('PIN speichern')}</button>)}
        <button type="button" className="text-button danger" onClick={() => setDialog('delete')}>{tr('Zugang entfernen')}</button>
      </details>
      {dialog === 'delete' && <Confirm title={tr('„{0}“ entfernen?', c.name)} text={tr('Die Zugangsdaten werden gelöscht. Konten und Umsätze bleiben.')} action={tr('Entfernen')} onYes={() => change('DELETE', `/connections/${c.id}`)} onClose={() => setDialog('')} />}
      {dialog === 'pin' && (
        <Dialog title={tr('PIN speichern')} onClose={() => setDialog('')}>
          <Form onSubmit={() => run(async () => { await change('PATCH', `/connections/${c.id}`, { pin, ...(c.needs_approval === false && c.provider === 'fints' ? { auto: true } : {}) }); setPin(''); setDialog('') })}>
            <p>{tr('Die PIN wird verschlüsselt auf deinem Server abgelegt. {0}', c.needs_approval === false && tr('Danach ruft BankGuru dieses Konto mehrmals am Tag selbst ab.'))}</p>
            <Field label="PIN">{(id) => <input id={id} type="password" autoComplete="off" value={pin} onChange={(e) => setPin(e.target.value)} />}</Field>
            <Button look="main" type="submit" disabled={busy || !pin}>{tr('Speichern')}</Button>
          </Form>
        </Dialog>
      )}
    </article>
  )
}

// --- connecting a bank --------------------------------------------------------------------

interface Options { fints_banks: { name: string; blz: string; url: string }[]; fints_product_id: boolean; enablebanking: string | null; public_url: string }

function ConnectDialog({ renew, onClose }: { renew: Connection | null; onClose: () => void }) {
  const { data: options } = useApi<Options>('/bank-options')
  const [way, setWay] = useState<'' | 'fints' | 'comdirect' | 'enablebanking' | 'traderepublic'>(renew ? 'enablebanking' : '')
  return (
    <Dialog title={renew ? tr('Erlaubnis erneuern') : tr('Bank verbinden')} onClose={onClose}>
      {!options ? <p className="waiting">{tr('Einen Moment …')}</p> : way === '' ? (
        <div className="stack ways">
          <button type="button" onClick={() => setWay('fints')}><strong>{tr('DKB, Volksbank und andere')}</strong><span>{tr('Direkt mit der Bank über FinTS. Umsätze, Kontostand und bei manchen Banken das Depot.')}</span></button>
          <button type="button" onClick={() => setWay('comdirect')}><strong>comdirect</strong><span>{tr('Direkt über die Schnittstelle der Bank, mit Depot. Jeder Abruf braucht eine Freigabe.')}</span></button>
          <button type="button" onClick={() => setWay('traderepublic')}><strong>Trade Republic</strong><span>{tr('Depot mit aktuellen Kursen, über einen inoffiziellen Zugang.')}</span></button>
          <button type="button" onClick={() => setWay('enablebanking')}><strong>Enable Banking</strong><span>{tr('Läuft automatisch im Hintergrund, ohne Depot. Deine Umsätze gehen dabei über diesen Dienstleister.')}</span></button>
        </div>
      ) : way === 'fints' ? <FintsForm options={options} onClose={onClose} />
        : way === 'comdirect' ? <ComdirectForm onClose={onClose} />
        : way === 'traderepublic' ? <TradeRepublicForm onClose={onClose} />
        : <EnableForm options={options} renew={renew} onClose={onClose} />}
    </Dialog>
  )
}

function useConnect(onClose: () => void) {
  const { showJob } = useView()
  const { busy, run } = useAction()
  const connect = (body: object) => run(async () => {
    const { job } = await api<{ job: Job }>('POST', '/connections', body)
    refresh()
    onClose()
    showJob(job.id)
  })
  return { busy, connect }
}

const KeepPin = ({ on, set }: { on: boolean; set: (v: boolean) => void }) => (
  <Check checked={on} onChange={set} label={<>{tr('PIN verschlüsselt speichern')}{' '}<small>{tr('Ohne Häkchen fragt BankGuru bei jedem Abruf danach.')}</small></>} />
)

function FintsForm({ options, onClose }: { options: Options; onClose: () => void }) {
  const { me } = useView()
  const { busy, connect } = useConnect(onClose)
  const { busy: saving, run } = useAction()
  const [bank, setBank] = useState(0)
  const [f, setF] = useState({ blz: options.fints_banks[0].blz, url: options.fints_banks[0].url, login: '', pin: '' })
  const [keep, setKeep] = useState(false)
  const [product, setProduct] = useState('')
  if (!options.fints_product_id) {
    return (
      <Form onSubmit={() => run(() => change('PUT', '/settings/fints-product-id', { value: product.trim() }))}>
        <p>{tr('Für FinTS braucht jede Software eine kostenlose Produkt-ID der Deutschen Kreditwirtschaft. Du beantragst sie auf')}{' '}<a href="https://www.fints.org/de/hersteller/produktregistrierung" target="_blank" rel="noreferrer">fints.org</a>{tr(', das kann einige Wochen dauern.')}</p>
        {me.is_admin ? (
          <>
            <Field label={tr('Produkt-ID')}>{(id) => <input id={id} autoComplete="off" value={product} onChange={(e) => setProduct(e.target.value)} />}</Field>
            <Button look="main" type="submit" disabled={saving || !product.trim()}>{tr('Weiter')}</Button>
          </>
        ) : <p>{tr('Eintragen kann sie, wer BankGuru verwaltet.')}</p>}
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

function ComdirectForm({ onClose }: { onClose: () => void }) {
  const { busy, connect } = useConnect(onClose)
  const [f, setF] = useState({ login: '', pin: '', client_id: '', client_secret: '' })
  const [keep, setKeep] = useState(false)
  const input = (key: keyof typeof f, label: string, secret = false, hint?: string) => (
    <Field label={label} hint={hint}>{(id) => <input id={id} type={secret ? 'password' : 'text'} autoComplete="off" value={f[key]} onChange={(e) => setF({ ...f, [key]: e.target.value })} />}</Field>
  )
  return (
    <Form onSubmit={() => connect({ provider: 'comdirect', name: 'comdirect', ...f, save_pin: keep })}>
      <p>{tr('Schalte zuerst im persönlichen Bereich von comdirect den API-Zugang frei. Dort bekommst du Client-ID und Client-Secret.')}</p>
      {input('client_id', 'Client-ID')}
      {input('client_secret', 'Client-Secret', true)}
      {input('login', tr('Zugangsnummer'))}
      {input('pin', 'PIN', true)}
      <KeepPin on={keep} set={setKeep} />
      <Button look="main" type="submit" disabled={busy || Object.values(f).some((v) => !v.trim())}>{tr('Verbinden')}</Button>
    </Form>
  )
}

function TradeRepublicForm({ onClose }: { onClose: () => void }) {
  const { busy, connect } = useConnect(onClose)
  const [f, setF] = useState({ login: '', pin: '' })
  const [keep, setKeep] = useState(false)
  return (
    <Form onSubmit={() => connect({ provider: 'traderepublic', name: 'Trade Republic', ...f, save_pin: keep })}>
      <p>{tr('BankGuru liest Bestand, Kurse und Guthaben. Käufe, Verkäufe und Dividenden kommen weiter aus der CSV-Datei.')}</p>
      <p className="box warn">{tr('Trade Republic bietet dafür keine offizielle Schnittstelle. Der Zugang kann jederzeit ausfallen, und Trade Republic könnte ihn untersagen oder dein Konto deswegen einschränken.')}</p>
      <Field label={tr('Handynummer')}>{(id) => <input id={id} type="tel" autoComplete="off" value={f.login} onChange={(e) => setF({ ...f, login: e.target.value })} />}</Field>
      <Field label="PIN">{(id) => <input id={id} type="password" inputMode="numeric" autoComplete="off" value={f.pin} onChange={(e) => setF({ ...f, pin: e.target.value })} />}</Field>
      <KeepPin on={keep} set={setKeep} />
      <Button look="main" type="submit" disabled={busy || !f.login.trim() || !f.pin}>{tr('Verbinden')}</Button>
    </Form>
  )
}

function EnableForm({ options, renew, onClose }: { options: Options; renew: Connection | null; onClose: () => void }) {
  const { showJob } = useView()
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
        <p>{tr('Lege auf')}{' '}<a href="https://enablebanking.com/" target="_blank" rel="noreferrer">enablebanking.com</a>{' '}{tr('ein kostenloses Konto und darin eine Anwendung an. Für deine eigenen Konten genügt der eingeschränkte Zugang.')}</p>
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
      <Form onSubmit={() => run(async () => { const job = await finishEnable(pasted); onClose(); showJob(job.id) })}>
        <p>{tr('Melde dich jetzt bei deiner Bank an und erlaube den Lesezugriff. Danach landest du wieder bei BankGuru.')}</p>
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
