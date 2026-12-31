import { useState } from 'react'
import { change, type Account, type Connection, type Kind, useApi } from '../api'
import { ago, count, day, eur, euroInput, fullDay, kinds, parseEuro, parseNumber, plural } from '../format'
import { tr } from '../i18n'
import { useHomes, WhoSees } from '../people'
import { Button, Check, Confirm, Dialog, Field, Form, go, Link, Problem, useAction } from '../ui'
import { useView } from '../view'
import { WealthChart } from '../wealth'
import { RenewDialog } from './Connect'

export function Accounts() {
  const { space, startSync, me } = useView()
  const { data: accounts, error } = useApi<Account[]>('/accounts')
  const { data: connections } = useApi<Connection[]>('/connections')
  const [edit, setEdit] = useState<Account | 'new' | null>(null)
  const [renew, setRenew] = useState<Connection | null>(null)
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
        <div className="line"><h2>{tr('Bankzugänge')}</h2><Button look="main" onClick={() => go('/konten/verbinden')}>{tr('Bank verbinden')}</Button></div>
        {!connections.length && <p>{tr('Noch keine Bank verbunden. Moneander liest nur Umsätze und Kontostände, Überweisungen sind nicht möglich.')}</p>}
        <div className="stack">
          {connections.map((c) => <ConnectionCard key={c.id} c={c} sync={() => startSync(c.id)} renew={() => setRenew(c)} />)}
        </div>
      </section>
      {edit && <AccountDialog account={edit === 'new' ? null : edit} onClose={() => setEdit(null)} />}
      {renew && <RenewDialog renew={renew} onClose={() => setRenew(null)} />}
    </main>
  )
}

function AccountRow({ a, many, edit }: { a: Account; many: boolean; edit: () => void }) {
  const [open, setOpen] = useState(false)
  const [price, setPrice] = useState<Account['holdings'][0] | null>(null)
  const invested = a.holdings.reduce((n, h) => n + h.value, 0)
  const dated = a.kind === 'depot' ? a.balance_at : a.newest
  const positions = plural(a.holdings.length, tr('Position'), tr('Positionen'))
  const facts = [many && a.space, a.iban && `…${a.iban.slice(-4)}`, a.connected ? [a.fetched_by && tr('über {0}', a.fetched_by), ago(a.last_sync)].filter(Boolean).join(', ') : dated && tr('Stand {0}', day(dated)), !a.in_stats && a.kind !== 'depot' && tr('nicht in der Auswertung')]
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
  const homes = useHomes()
  const { space, setSpace } = useView()
  const { busy, run } = useAction()
  const [name, setName] = useState(account?.name ?? '')
  const [kind, setKind] = useState<Kind>(account?.kind ?? 'cash')
  const [home, setHome] = useState(() => homes.start(account?.space_id))
  const [inStats, setInStats] = useState(account?.in_stats ?? true)
  const [closed, setClosed] = useState(account?.closed ?? false)
  const [balance, setBalance] = useState('')
  const [removing, setRemoving] = useState(false)
  const start = balance.trim() ? parseEuro(balance) : 0
  const byHand = account?.kind === 'depot' && kind === 'depot' && !account.connected && !account.from_file
  const save = () => run(async () => {
    const body = { name: name.trim(), kind, ...homes.body(home), in_stats: inStats, closed }
    const { space_id } = await change<{ id?: number; space_id: number }>(account ? 'PUT' : 'POST', account ? `/accounts/${account.id}` : '/accounts', account ? body : { ...body, balance: start })
    if (byHand && balance.trim()) await change('PUT', `/accounts/${account.id}/value`, { value: start })
    // Sharing puts it into another space: go along, or it seems to be gone.
    if (space !== 'all' && space_id !== (account?.space_id ?? Number(space))) setSpace(String(space_id))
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
        {account?.fetched_by
          ? <p className="hint">{tr('{0} ruft dieses Konto bei der Bank ab und bestimmt, wer es sieht.', account.fetched_by)}</p>
          : <WhoSees homes={homes} home={home} onChange={setHome} moving={!!account} />}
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
            <p>{tr('Die PIN wird verschlüsselt auf deinem Server abgelegt. {0}', c.needs_approval === false && tr('Danach ruft Moneander dieses Konto mehrmals am Tag selbst ab.'))}</p>
            <Field label="PIN">{(id) => <input id={id} type="password" autoComplete="off" value={pin} onChange={(e) => setPin(e.target.value)} />}</Field>
            <Button look="main" type="submit" disabled={busy || !pin}>{tr('Speichern')}</Button>
          </Form>
        </Dialog>
      )}
    </article>
  )
}
