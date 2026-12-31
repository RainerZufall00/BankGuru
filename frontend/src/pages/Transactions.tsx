import { useEffect, useState } from 'react'
import { api, change, refresh, type Account, type Category, type Tx, useApi } from '../api'
import { day, eur, euroInput, fullDay, parseEuro, plural, rhythms, signed, today } from '../format'
import { tr } from '../i18n'
import { CategoryOptions, DuplicateChoice, useDecide } from '../review'
import { Button, Check, Confirm, Dialog, Field, Form, go, Link, Problem, useAction, usePhone } from '../ui'
import { SpreadCheck } from './Contracts'
import { useView } from '../view'
import { TagLine } from './Trips'

interface Page { items: Tx[]; total: number; sum: number; open: number }
type Show = 'all' | 'open' | 'income'
const MOST = 1000 // as many as the server sends at once
const when = (iso: string) => (iso.slice(0, 4) === today().slice(0, 4) ? day(iso) : fullDay(iso))

export function Transactions({ query }: { query: URLSearchParams }) {
  const { space } = useView()
  const phone = usePhone()
  const [text, setText] = useState('')
  const [q, setQ] = useState('')
  const [limit, setLimit] = useState(60)
  const [picked, setPicked] = useState<number | null>(Number(query.get('id')) || null)
  const [adding, setAdding] = useState(false)
  const show = (query.get('show') as Show) || 'all'
  const account = query.get('account') ?? ''
  const { data: accounts } = useApi<Account[]>('/accounts')
  const params = new URLSearchParams({ space, show, q, limit: String(limit) })
  if (account) params.set('account', account)
  const { data, error } = useApi<Page>(`/transactions?${params}`)

  useEffect(() => {
    const timer = setTimeout(() => setQ(text.trim()), 250)
    return () => clearTimeout(timer)
  }, [text])
  const filter = (next: Record<string, string>) => {
    const p = new URLSearchParams({ show, account, ...next })
    for (const [k, v] of [...p]) if (!v || v === 'all') p.delete(k)
    setLimit(60)
    setPicked(null)
    go(`/umsaetze${p.size ? `?${p}` : ''}`)
  }
  // On the desktop there is always something in the detail pane.
  const current = picked ?? (phone ? null : (data?.items[0]?.id ?? null))
  const filters: [Show, string][] = [['all', tr('Alle')], ['open', tr('Zu prüfen: {0}', data?.open ?? 0)], ['income', tr('Einnahmen')]]
  return (
    <main className="split-view">
      <div className="page list">
        <div className="line">
          <h1>{tr('Umsätze')}</h1>
          <Button onClick={() => setAdding(true)}>{tr('Eintragen')}</Button>
        </div>
        <div className="toolbar">
          <input type="search" aria-label={tr('Umsätze durchsuchen')} placeholder={tr('Empfänger, Betrag, Kategorie oder Tag')} value={text} onChange={(e) => setText(e.target.value)} />
          <select aria-label={tr('Konto')} value={account} onChange={(e) => filter({ account: e.target.value })}>
            <option value="">{tr('Alle Konten')}</option>
            {accounts?.filter((a) => space === 'all' || String(a.space_id) === space).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
          </select>
          <div className="filters">
            {filters.map(([id, label]) => <button key={id} type="button" aria-pressed={show === id} onClick={() => filter({ show: id })}>{label}</button>)}
          </div>
        </div>
        <Problem text={error} />
        {data && (q || account) && data.total > 0 && <p className="muted">{tr('{0}, zusammen {1}', plural(data.total, tr('Umsatz'), tr('Umsätze')), signed(data.sum))}</p>}
        <table className="table tx">
          <thead><tr><th scope="col">{tr('Datum')}</th><th scope="col">{tr('Empfänger')}</th><th scope="col">{tr('Kategorie')}</th><th scope="col" className="right">{tr('Betrag')}</th></tr></thead>
          <tbody>
            {data?.items.map((t) => (
              <tr key={t.id} className={t.id === current ? 'on' : ''} onClick={() => setPicked(t.id)}>
                <td className="muted">{when(t.date)}</td>
                <th scope="row"><button type="button" onClick={() => setPicked(t.id)}>{title(t)}<small>{phone && `${when(t.date)} · `}{t.shared ? tr('von {0} freigegeben', t.shared.by ?? tr('jemandem')) : t.account}{t.share && ' ' + tr('· für {0}', t.share.space)}{t.tags.map((g) => ` · ${g.name}`)}</small></button></th>
                <td><Tag t={t} /></td>
                <td className={`right num ${t.amount > 0 ? 'plus' : ''}`}>{signed(t.amount)}{phone && <small><Tag t={t} /></small>}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {data && !data.items.length && (
          <p>{show === 'open' && !q ? tr('Alles eingeordnet, hier ist nichts zu tun.') : tr('Keine Umsätze gefunden. Passe die Suche oder den Filter an.')}</p>
        )}
        {data && data.items.length < data.total && <Button onClick={() => setLimit(Math.min(limit + 200, MOST))} disabled={limit >= MOST}>{limit >= MOST ? tr('Grenze die Suche ein, um ältere zu sehen') : tr('Mehr laden')}</Button>}
      </div>
      {current && (phone
        ? <Dialog title={tr('Umsatz')} onClose={() => setPicked(null)}><div className="detail-body"><Detail id={current} close={() => setPicked(null)} /></div></Dialog>
        : <section className="detail" aria-label={tr('Details zum Umsatz')}><Detail key={current} id={current} close={() => setPicked(null)} /></section>)}
      {adding && <AddTx accounts={accounts ?? []} onClose={() => setAdding(false)} />}
    </main>
  )
}

const title = (t: Tx) => (t.flow === 'opening' ? tr('Anfangsbestand') : t.payee || t.purpose || tr('Ohne Namen'))

function categoryText(t: Tx): string {
  if (t.duplicate) return tr('Doppelt?')
  if (t.flow === 'transfer') return tr('Umbuchung')
  if (t.flow === 'opening') return tr('Zählt nicht mit')
  if (t.splits.length) return tr('Aufgeteilt')
  return t.category ?? (t.shared || !t.open ? tr('Ohne Kategorie') : tr('Bitte prüfen'))
}
const Tag = ({ t }: { t: Tx }) => <span className={`tag ${t.open ? 'open' : ''}`}>{categoryText(t)}</span>

const SOURCES: Record<string, string> = {
  manual: tr('Von dir gewählt'), import: tr('Beim Import übernommen'), rule: tr('Deine Regel'), merchant: tr('Bekannter Händler'), model: tr('Vom Modell gelernt'),
}

function Detail({ id, close }: { id: number; close: () => void }) {
  const { data: t, error } = useApi<Tx>(`/transactions/${id}`)
  const { data: all } = useApi<Category[]>('/categories')
  const { busy, decide, always } = useDecide()
  const [dialog, setDialog] = useState<'split' | 'edit' | 'transfer' | 'delete' | 'share' | 'contract' | ''>('')
  const { me } = useView()
  const { run } = useAction()
  if (!t) return <Problem text={error} />
  if (t.shared) return <SharedDetail t={t} categories={(all ?? []).filter((c) => c.space_id === t.space_id)} />
  const categories = (all ?? []).filter((c) => c.space_id === t.space_id)
  const suggestion = t.open && !t.duplicate ? t.suggestions[0] : undefined
  const decided = t.flow === 'normal' && t.category_id !== null
  let why = SOURCES[t.cat_source ?? ''] ?? ''
  let reason = t.cat_reason
  if (t.flow === 'transfer') {
    why = tr('Umbuchung')
    reason = tr('Geld zwischen deinen eigenen Konten zählt nicht als Ausgabe.') + (t.transfer_account ? ' ' + tr('Gegenkonto: {0}.', t.transfer_account) : '')
  } else if (t.open) {
    why = tr('Noch nicht eingeordnet')
    reason = tr('Keine Regel passt, und das Modell auf deinem Server ist sich nicht sicher genug.')
  }
  return (
    <>
      <div>
        <h2>{title(t)}</h2>
        <div className="amount">{signed(t.amount)}</div>
        <div className="muted">{fullDay(t.date)}, {t.account}</div>
      </div>
      {t.duplicate && <div className="box warn"><DuplicateChoice tx={t} onRemoved={close} /></div>}
      {t.flow !== 'opening' && (
        <Field label={tr('Kategorie')}>
          {(fid) => (
            <select id={fid} value={t.flow === 'transfer' ? 'transfer' : (t.category_id ?? (t.splits.length ? 'split' : ''))} disabled={busy}
              onChange={(e) => (e.target.value === 'transfer' ? setDialog('transfer') : decide(t, Number(e.target.value)))}>
              {t.category_id === null && t.flow === 'normal' && !t.splits.length && <option value="">{tr('Bitte wählen')}</option>}
              {t.splits.length > 0 && <option value="split">{tr('Aufgeteilt')}</option>}
              <CategoryOptions categories={categories} amount={t.amount} chosen={t.category_id} />
              <optgroup label={tr('Zählt nicht mit')}><option value="transfer">{tr('Umbuchung')}</option></optgroup>
            </select>
          )}
        </Field>
      )}
      {t.flow === 'normal' && <TagLine t={t} />}
      {t.splits.length > 0 && (
        <div className="rows">{t.splits.map((s, i) => <div key={i}><span className="grow">{s.category ?? tr('Ohne Kategorie')} <span className="muted">{s.note}</span></span><span className="num">{eur(s.amount)}</span></div>)}</div>
      )}
      {why && !t.duplicate && <div className="box"><strong>{why}</strong><p>{reason.replace(/^(Regel|Gelernt): /, '')}</p></div>}
      {typeof t.reserves === 'boolean' && (
        <Check checked={t.reserves} disabled={busy} onChange={(on) => run(() => change('PATCH', `/transactions/${t.id}`, { reserves: on }))}
          label={<>{tr('Nur umgeschichtet')} <small>{t.reserves ? tr('Zählt nicht im Monat, weil das Geld schon vorher da war. Nur dein Kontostand ändert sich.') : tr('Zählt als in diesem Monat gespart. Setze das Häkchen, wenn das Geld schon vorher da war.')}</small></>} />
      )}
      {t.spread && <div className="box"><strong>{tr('Auf {0} Monate verteilt', t.spread)}</strong><p>{tr('In der Übersicht zählen jeden Monat etwa {0}.', eur(Math.abs(t.amount) / t.spread, true))} <Link to="/vertraege">{tr('Beim Vertrag ändern')}</Link></p></div>}
      <div className="stack">
        {suggestion && <Button look="main" disabled={busy} onClick={() => decide(t, suggestion.id)}>{tr('{0} übernehmen', suggestion.name)}</Button>}
        {decided && t.cat_source !== 'rule' && t.payee && <Button look="main" disabled={busy} onClick={() => always(t)}>{tr('Immer so einordnen')}</Button>}
        {t.flow === 'normal' && <Button onClick={() => setDialog('split')}>{tr('Betrag aufteilen')}</Button>}
        {t.flow === 'normal' && !t.share && me.spaces.length > 1 && <Button onClick={() => setDialog('share')}>{tr('Für anderen Bereich freigeben')}</Button>}
        {t.flow === 'normal' && <Button onClick={() => setDialog('contract')}>{tr('Ist ein Vertrag')}</Button>}
        <Button onClick={() => setDialog('edit')}>{tr('Name und Notiz ändern')}</Button>
      </div>
      {t.share && (
        <div className="box">
          <strong>{tr('Zählt in „{0}“', t.share.space)}</strong>
          <p>{tr('Dort als {0}. Hier steht der Betrag als Übertrag in einen anderen Bereich.', t.share.category ?? tr('Ausgabe ohne Kategorie'))}</p>
          <div className="actions">
            <button type="button" className="text-button" onClick={() => setDialog('share')}>{tr('Ändern')}</button>
            <button type="button" className="text-button" onClick={() => run(() => change('DELETE', `/transactions/${t.id}/share`))}>{tr('Nicht mehr freigeben')}</button>
          </div>
        </div>
      )}
      {t.notes && <div><h3>{tr('Notiz')}</h3><p>{t.notes}</p></div>}
      <div>
        <h3>{tr('Text der Bank')}</h3>
        <p className="wrap">{[t.raw_payee, t.purpose, t.booking_text].filter(Boolean).join(' · ') || tr('Kein Text')}</p>
        {t.counter_iban && <p className="muted wrap">{t.counter_iban}</p>}
      </div>
      <button type="button" className="text-button danger" onClick={() => setDialog('delete')}>{tr('Umsatz löschen')}</button>
      {dialog === 'split' && <SplitDialog t={t} categories={categories} onClose={() => setDialog('')} />}
      {dialog === 'share' && <ShareDialog t={t} all={all ?? []} onClose={() => setDialog('')} />}
      {dialog === 'contract' && <ContractDialog t={t} onClose={() => setDialog('')} />}
      {dialog === 'edit' && <EditDialog t={t} onClose={() => setDialog('')} />}
      {dialog === 'transfer' && <TransferDialog t={t} onClose={() => setDialog('')} />}
      {dialog === 'delete' && <Confirm title={tr('Umsatz löschen?')} text={tr('Er verschwindet aus allen Auswertungen und kommt auch beim nächsten Abruf nicht wieder.')} action={tr('Löschen')}
        onYes={async () => { await api('DELETE', `/transactions/${t.id}`); close(); refresh() }} onClose={() => setDialog('')} />}
    </>
  )
}

function SplitDialog({ t, categories, onClose }: { t: Tx; categories: Category[]; onClose: () => void }) {
  const { busy, run } = useAction()
  const sign = t.amount < 0 ? -1 : 1
  const total = Math.abs(t.amount)
  const start = t.splits.length
    ? t.splits.map((s) => ({ category: String(s.category_id ?? ''), amount: euroInput(s.amount * sign), note: s.note }))
    : [{ category: String(t.category_id ?? ''), amount: '', note: '' }, { category: '', amount: '', note: '' }]
  const [parts, setParts] = useState(start)
  const known = parts.map((p) => parseEuro(p.amount))
  const empty = parts.filter((p) => !p.amount.trim()).length
  const rest = total - known.reduce<number>((n, a) => n + (a ?? 0), 0)
  // One empty field simply gets the rest.
  const amounts = known.map((a, i) => (!parts[i].amount.trim() && empty === 1 ? rest : a))
  const ready = parts.every((p) => p.category) && amounts.every((a) => a) && amounts.reduce<number>((n, a) => n + (a ?? 0), 0) === total
  const set = (i: number, value: Partial<(typeof parts)[0]>) => setParts(parts.map((p, n) => (n === i ? { ...p, ...value } : p)))
  const save = () => run(async () => {
    await change('PATCH', `/transactions/${t.id}`, {
      splits: parts.map((p, i) => ({ category_id: Number(p.category), amount: amounts[i]! * sign, note: p.note })),
    })
    onClose()
  })
  return (
    <Dialog title={tr('{0} aufteilen', eur(total))} onClose={onClose}>
      <Form onSubmit={save}>
        {parts.map((p, i) => (
          <fieldset key={i} className="split-row">
            <legend>{tr('Teil {0}', i + 1)}</legend>
            <select aria-label={tr('Kategorie')} value={p.category} onChange={(e) => set(i, { category: e.target.value })}>
              <option value="">{tr('Kategorie wählen')}</option>
              <CategoryOptions categories={categories} amount={t.amount} chosen={Number(p.category)} />
            </select>
            <input aria-label={tr('Betrag in Euro')} inputMode="decimal" placeholder={empty === 1 && rest > 0 ? euroInput(rest) : euroInput(0)} value={p.amount} onChange={(e) => set(i, { amount: e.target.value })} />
            {parts.length > 2 && <button type="button" className="text-button" onClick={() => setParts(parts.filter((_, n) => n !== i))}>{tr('Entfernen')}</button>}
          </fieldset>
        ))}
        <button type="button" className="text-button" onClick={() => setParts([...parts, { category: '', amount: '', note: '' }])}>{tr('Weiterer Teil')}</button>
        <p className="hint" role="status">{rest === 0 || empty === 1 ? tr('Ein leeres Feld bekommt den Rest.') : rest > 0 ? tr('Noch {0} zu verteilen', eur(rest)) : tr('{0} zu viel verteilt', eur(-rest))}</p>
        <Button look="main" type="submit" disabled={!ready || busy}>{tr('Aufteilen')}</Button>
      </Form>
    </Dialog>
  )
}

/** What members of the other space see of a shared booking. */
function SharedDetail({ t, categories }: { t: Tx; categories: Category[] }) {
  const { busy, run } = useAction()
  return (
    <>
      <div><h2>{title(t)}</h2><div className="amount">{signed(t.amount)}</div><div className="muted">{fullDay(t.date)}</div></div>
      <Field label={tr('Kategorie')}>
        {(id) => (
          <select id={id} value={t.category_id ?? ''} disabled={busy} onChange={(e) => run(() => change('PATCH', `/shares/${t.id}`, { category_id: Number(e.target.value) }))}>
            {t.category_id === null && <option value="">{tr('Bitte wählen')}</option>}
            <CategoryOptions categories={categories} amount={t.amount} chosen={t.category_id} />
          </select>
        )}
      </Field>
      <TagLine t={t} />
      <div className="box"><strong>{tr('Freigegeben von {0}', t.shared!.by ?? tr('jemandem'))}</strong><p>{tr('Bezahlt mit einem privaten Konto. Mehr als Name, Tag und Betrag ist hier nicht zu sehen.')}</p></div>
    </>
  )
}

function ShareDialog({ t, all, onClose }: { t: Tx; all: Category[]; onClose: () => void }) {
  const { me } = useView()
  const { busy, run } = useAction()
  const others = me.spaces.filter((s) => s.id !== t.space_id)
  const [target, setTarget] = useState(t.share?.space_id ?? others[0].id)
  const [chosen, setChosen] = useState<number | null>(t.share?.category_id ?? null)
  const categories = all.filter((c) => c.space_id === target)
  const category = categories.find((c) => c.id === chosen) ?? categories.find((c) => c.name === t.category && !c.hidden)
  return (
    <Dialog title={tr('Umsatz freigeben')} onClose={onClose}>
      <Form onSubmit={() => run(async () => { await change('PUT', `/transactions/${t.id}/share`, { space_id: target, category_id: category!.id }); onClose() })}>
        <p>{tr('Der Umsatz zählt dann in dem anderen Bereich mit. Wer dazugehört, sieht Name, Tag und Betrag, aber weder dein Konto noch Verwendungszweck oder Notiz.')}</p>
        <Field label={tr('Bereich')}>{(id) => <select id={id} value={target} onChange={(e) => setTarget(Number(e.target.value))}>{others.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>}</Field>
        <Field label={tr('Kategorie dort')}>{(id) => <select id={id} value={category?.id ?? ''} onChange={(e) => setChosen(Number(e.target.value))}><option value="" disabled>{tr('Bitte wählen')}</option><CategoryOptions categories={categories} amount={t.amount} chosen={category?.id} /></select>}</Field>
        <Button look="main" type="submit" disabled={busy || !category}>{tr('Freigeben')}</Button>
      </Form>
    </Dialog>
  )
}

function ContractDialog({ t, onClose }: { t: Tx; onClose: () => void }) {
  const { busy, run } = useAction()
  const [months, setMonths] = useState('1')
  const [spread, setSpread] = useState(false)
  return (
    <Dialog title={tr('Als Vertrag merken')} onClose={onClose}>
      <Form onSubmit={() => run(async () => { await change('PUT', `/contracts/${t.id}`, { months: Number(months), ...(months === '1' || t.amount > 0 ? {} : { spread }) }); onClose(); go('/vertraege') })}>
        <p>{tr('„{0}“ erscheint dann unter „Verträge“, zusammen mit früheren Zahlungen in ähnlicher Höhe.', title(t))}</p>
        <Field label={tr('Wird gezahlt')}>{(id) => <select id={id} value={months} onChange={(e) => setMonths(e.target.value)}>{Object.entries(rhythms).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>}</Field>
        {t.amount < 0 && <SpreadCheck months={Number(months)} amount={t.amount} on={spread} set={setSpread} />}
        <Button look="main" type="submit" disabled={busy}>{tr('Übernehmen')}</Button>
      </Form>
    </Dialog>
  )
}

function EditDialog({ t, onClose }: { t: Tx; onClose: () => void }) {
  const { busy, run } = useAction()
  const [payee, setPayee] = useState(t.payee)
  const [notes, setNotes] = useState(t.notes)
  return (
    <Dialog title={tr('Name und Notiz')} onClose={onClose}>
      <Form onSubmit={() => run(async () => { await change('PATCH', `/transactions/${t.id}`, { payee: payee.trim() || null, notes }); onClose() })}>
        <Field label={tr('Name')}>{(id) => <input id={id} value={payee} onChange={(e) => setPayee(e.target.value)} />}</Field>
        <Field label={tr('Notiz')}>{(id) => <input id={id} value={notes} onChange={(e) => setNotes(e.target.value)} />}</Field>
        <Button look="main" type="submit" disabled={busy}>{tr('Speichern')}</Button>
      </Form>
    </Dialog>
  )
}

function TransferDialog({ t, onClose }: { t: Tx; onClose: () => void }) {
  const { busy, run } = useAction()
  const { data: accounts } = useApi<Account[]>('/accounts')
  const [other, setOther] = useState('')
  return (
    <Dialog title={tr('Als Umbuchung markieren')} onClose={onClose}>
      <Form onSubmit={() => run(async () => { await change('PATCH', `/transactions/${t.id}`, { transfer: true, transfer_account_id: other ? Number(other) : null }); onClose() })}>
        <p>{tr('Der Betrag zählt dann weder als Ausgabe noch als Einnahme. Geht er auf ein Tagesgeldkonto oder Depot, erscheint er unter „Sparen & Anlegen“. Rücklagen, die schon vorher da waren, zählen nur als umgeschichtet.')}</p>
        <Field label={t.amount < 0 ? tr('Wohin ging das Geld?') : tr('Woher kam das Geld?')}>
          {(id) => (
            <select id={id} value={other} onChange={(e) => setOther(e.target.value)}>
              <option value="">{tr('Konto ist nicht in Moneander')}</option>
              {accounts?.filter((a) => a.id !== t.account_id).map((a) => <option key={a.id} value={a.id}>{a.name} ({a.space})</option>)}
            </select>
          )}
        </Field>
        <Button look="main" type="submit" disabled={busy}>{tr('Übernehmen')}</Button>
      </Form>
    </Dialog>
  )
}

function AddTx({ accounts, onClose }: { accounts: Account[]; onClose: () => void }) {
  const { busy, run } = useAction()
  const { data: all } = useApi<Category[]>('/categories')
  const usable = accounts.filter((a) => !a.closed && a.kind !== 'depot')
  const [account, setAccount] = useState(String((usable.find((a) => a.kind === 'cash') ?? usable[0])?.id ?? ''))
  const [out, setOut] = useState(true)
  const [amount, setAmount] = useState('')
  const [payee, setPayee] = useState('')
  const [date, setDate] = useState(today())
  const [category, setCategory] = useState('')
  const cents = parseEuro(amount)
  const chosen = usable.find((a) => String(a.id) === account)
  const save = () => run(async () => {
    await change('POST', '/transactions', {
      account_id: Number(account), date, payee: payee.trim(), amount: Math.abs(cents!) * (out ? -1 : 1), category_id: category ? Number(category) : null,
    })
    onClose()
  })
  if (!usable.length) return <Dialog title={tr('Umsatz eintragen')} onClose={onClose}><p>{tr('Lege zuerst unter „Konten“ ein Konto an, zum Beispiel für Bargeld.')}</p></Dialog>
  return (
    <Dialog title={tr('Umsatz eintragen')} onClose={onClose}>
      <Form onSubmit={save}>
        <div className="filters">
          <button type="button" aria-pressed={out} onClick={() => setOut(true)}>{tr('Ausgabe')}</button>
          <button type="button" aria-pressed={!out} onClick={() => setOut(false)}>{tr('Einnahme')}</button>
        </div>
        <Field label={tr('Betrag in Euro')}>{(id) => <input id={id} autoFocus inputMode="decimal" placeholder={euroInput(0)} value={amount} onChange={(e) => setAmount(e.target.value)} />}</Field>
        <Field label={out ? tr('Bezahlt an') : tr('Bekommen von')}>{(id) => <input id={id} value={payee} onChange={(e) => setPayee(e.target.value)} />}</Field>
        <Field label={tr('Datum')}>{(id) => <input id={id} type="date" value={date} onChange={(e) => setDate(e.target.value)} />}</Field>
        <Field label={tr('Konto')}>{(id) => <select id={id} value={account} onChange={(e) => { setAccount(e.target.value); setCategory('') }}>{usable.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>}</Field>
        <Field label={tr('Kategorie')}>{(id) => (
          <select id={id} value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">{tr('Automatisch')}</option>
            <CategoryOptions categories={(all ?? []).filter((c) => c.space_id === chosen?.space_id)} amount={out ? -1 : 1} />
          </select>
        )}</Field>
        <Button look="main" type="submit" disabled={busy || !cents || !payee.trim() || !date}>{tr('Eintragen')}</Button>
      </Form>
    </Dialog>
  )
}
