import { type TouchEvent, useEffect, useMemo, useRef, useState } from 'react'
import { type Account, type Category, change, type Group, type Overview as Data, type Side, type TripDetail, type Tx, useApi } from '../api'
import { ago, day, eur, fullDay, monthName, plural, renewals, shiftMonth, signed, today } from '../format'
import { tr } from '../i18n'
import { CategorySelect, Review } from '../review'
import { Button, Chevron, Close, Link, Problem, useAction, useModal, usePhone, useSideways } from '../ui'
import { useView } from '../view'

/** Besides the categories: what is left or still due, and the money that did not come in this month. */
interface Item extends Group { side: Side | 'left' | 'due' | 'savings' | 'balance' }

// A trip may be named like a category, and an income like an expense.
const keyOf = (g: Item) => `${g.side}:${g.tag ?? g.name}`
const plain = (side: Item['side'], name: string, amount: number): Item => ({ side, name, amount, normal: null, above: false, open: false, tag: null })

function sources(d: Data): Item[] {
  const all = d.income.map((g): Item => ({ ...g, side: 'income' }))
  if (d.from_savings) all.push(plain('savings', tr('Vom Ersparten'), d.from_savings))
  if (d.from_balance) all.push(plain('balance', tr('Vom Kontostand'), d.from_balance))
  return all.sort((a, b) => b.amount - a.amount)
}

/** The bookings behind an entry; of a trip all of them, whatever the month. */
function useBookings(g: Item) {
  const { space, month } = useView()
  const own = ['income', 'expense', 'saving'].includes(g.side) && !g.tag
  const { data } = useApi<Tx[]>(own ? `/overview/group?space=${space}&month=${month}&side=${g.side}&name=${encodeURIComponent(g.name)}` : null)
  const { data: trip } = useApi<TripDetail>(g.tag ? `/tags/${g.tag}` : null)
  return { items: trip?.items ?? data, trip }
}
const amountOf = (t: Tx) => t.shown_amount ?? t.amount
/** "Teil von 1.200,00 €" where only one part of a payment counts in this month. */
const partOf = (t: Tx) => (t.spread && amountOf(t) !== t.amount ? tr('Teil von {0}', eur(Math.abs(t.amount))) : '')

export function Overview() {
  const { me, space, month } = useView()
  const { data, error } = useApi<Data>(`/overview?space=${space}&month=${month}`)
  const { data: accounts } = useApi<Account[]>('/accounts')
  const phone = usePhone()
  const sideways = useSideways()
  // Whoever turns the phone wants to see the flow, however far down the page was. The browser first restores the old place.
  useEffect(() => {
    if (!sideways) return
    const timer = setTimeout(() => scrollTo(0, 0), 100)
    return () => clearTimeout(timer)
  }, [sideways])
  if (!data || !accounts) return <main className="page"><Problem text={error} /></main>
  if (!accounts.length) return <Welcome />
  const mine = accounts.filter((a) => !a.closed && (space === 'all' || String(a.space_id) === space))
  return (
    <>
      {me.backup_failed && <p className="problem banner">{tr('Die automatische Sicherung klappt gerade nicht.')} <Link to="/mehr/daten">{tr('Ansehen')}</Link></p>}
      {phone && !sideways ? <Small data={data} accounts={mine} /> : <Large data={data} accounts={mine} sideways={sideways} />}
    </>
  )
}

function Welcome() {
  return (
    <main>
      <div className="hero"><h1>{tr('Schön, dass du da bist')}</h1><p className="hero-text">{tr('Womit möchtest du anfangen?')}</p></div>
      <div className="page starts">
        <Link to="/mehr/import"><strong>{tr('Aus Actual Budget umziehen')}</strong><span>{tr('Konten, Kategorien, Regeln und deine ganze Historie')}</span></Link>
        <Link to="/konten/verbinden"><strong>{tr('Bank verbinden')}</strong><span>{tr('DKB, comdirect, Volksbank und andere')}</span></Link>
        <Link to="/mehr/import"><strong>{tr('Kontoauszug importieren')}</strong><span>{tr('CSV-, CAMT- oder MT940-Datei aus dem Onlinebanking')}</span></Link>
      </div>
    </main>
  )
}

function headline(d: Data): string {
  const whole = (n: number) => eur(n, true)
  if (d.forecast) return d.forecast.free < 0 ? tr('Bis Monatsende fehlen voraussichtlich {0}', whole(-d.forecast.free)) : tr('Bis Monatsende sind noch {0} frei', whole(d.forecast.free))
  if (!d.earned && !d.spent && !d.saved) return tr('Keine Umsätze im {0}', monthName(d.month))
  if (!d.earned) return tr('{0} ausgegeben, noch nichts eingenommen', whole(d.spent))
  if (d.from_savings) return tr('{0} ausgegeben, davon {1} vom Ersparten', whole(d.spent), whole(d.from_savings))
  if (d.left < 0) return tr('{0} mehr ausgegeben, als hereinkam', whole(-d.left))
  if (!d.left && d.from_balance) return tr('{0} mehr ausgegeben und gespart, als hereinkam', whole(d.from_balance))
  return tr('Von {0} bleiben {1}{2}', whole(d.earned), d.saved > 0 ? tr('nach Sparplänen') + ' ' : '', whole(d.left))
}

/** How the forecast comes about. */
function forecastText(d: Data): string {
  if (!d.forecast) return ''
  const { now, income, costs } = d.forecast
  const [a, b, c] = [now, income, costs].map((n) => eur(n, true))
  if (!income) return tr('Stand heute {0}, es gehen noch etwa {1} ab.', a, c)
  return costs ? tr('Stand heute {0}, es kommen noch etwa {1} dazu und etwa {2} gehen ab.', a, b, c) : tr('Stand heute {0}, es kommen noch etwa {1} dazu.', a, b)
}

function compare(g: Item): string {
  if (g.side === 'due') return tr('Verträge und Daueraufträge')
  if (g.side === 'left') return tr('nach Ausgaben und Sparen')
  if (g.side === 'savings') return tr('zurückgeholt, weil die Einnahmen nicht reichten')
  if (g.side === 'balance') return tr('war vorher schon auf dem Konto')
  if (g.tag) return tr('zählt extra, nicht zum normalen Monat')
  if (g.normal === null || g.open) return ''
  if (!g.normal) return tr('kommt in einem normalen Monat nicht vor')
  const diff = g.amount - g.normal
  if (Math.abs(diff) < Math.max(100, g.normal * 0.02)) return tr('wie in einem normalen Monat')
  return tr('{0} {1} als in einem normalen Monat', eur(Math.abs(diff), true), diff > 0 ? tr('mehr') : tr('weniger'))
}

/** What is on the accounts, beside what is left of the month. */
function balanceText(d: Data): string {
  if (d.balance === null || d.balance_before === null) return ''
  const now = d.month === today().slice(0, 7)
  const diff = d.balance - d.balance_before
  const change = Math.abs(diff) < 50 ? tr('so viel wie am Monatsanfang') : tr('{0} {1} als am Monatsanfang', eur(Math.abs(diff), true), diff > 0 ? tr('mehr') : tr('weniger'))
  return now ? tr('Auf deinen Alltagskonten sind jetzt {0}, {1}.', eur(d.balance, true), change) : tr('Am Monatsende waren {0} auf deinen Alltagskonten, {1}.', eur(d.balance, true), change)
}

/** The last months side by side: what each one left over, and where the accounts stood. */
function WhatWasLeft({ data }: { data: Data }) {
  const { month, setMonth } = useView()
  const rows = data.history.slice(-6).reverse()
  if (rows.length < 2) return null
  const low = Math.min(0, ...rows.map((r) => r.left))
  const span = Math.max(1, ...rows.map((r) => r.left)) - low
  const at = (value: number) => `${(value / span) * 100}%`
  return (
    <section>
      <h2>{tr('Was übrig blieb')}</h2>
      <div className="balance">
        {rows.map((r) => (
          <button key={r.month} type="button" aria-current={r.month === month ? 'true' : undefined} onClick={() => { setMonth(r.month); scrollTo(0, 0) }}>
            <span><strong>{monthName(r.month)}</strong><small>{r.month === today().slice(0, 7) ? tr('bisher') : r.balance !== null && tr('Konten danach {0}', eur(r.balance, true))}</small></span>
            <span className="both" aria-hidden="true">
              <b style={{ left: at(-low) }} />
              {r.left > 0 && <i style={{ left: at(-low), width: at(r.left) }} />}
              {r.left < 0 && <i className="minus" style={{ left: at(r.left - low), width: at(-r.left) }} />}
            </span>
            <span className="right num"><strong>{eur(r.left, true)}</strong>{r.saved > 0 && <small>{tr('{0} gespart', eur(r.saved, true))}</small>}</span>
          </button>
        ))}
      </div>
      <p className="hint">{tr('Was übrig bleibt, liegt auf deinen Alltagskonten, also Girokonto, Kreditkarte und Bargeld. Gespartes ist schon abgezogen.')}</p>
    </section>
  )
}

/** Reserves that moved: they change the balance, not the month. */
function Shifted({ data }: { data: Data }) {
  if (!data.shifted.length && !data.returned) return null
  return (
    <section>
      <h2>{tr('Umgeschichtet')}</h2>
      <p>{tr('Das ändert nur, wo dein Geld liegt. Im Monat zählt es weder als Ausgabe noch als gespart.')}</p>
      <div className="rows small">
        {data.shifted.map((t) => <div key={t.id}><span className="muted">{day(t.date)}</span><span className="grow ellipsis"><Link to={`/umsaetze?id=${t.id}`}>{t.transfer_account ? `${t.account} → ${t.transfer_account}` : t.payee || t.purpose}</Link></span><span className="num">{eur(Math.abs(t.amount))}</span></div>)}
      </div>
      {data.returned > 0 && <p className="hint">{tr('{0} vom Ersparten kamen zurück, wurden diesen Monat aber nicht gebraucht.', eur(data.returned, true))}</p>}
    </section>
  )
}

export function SpaceSelect({ strong }: { strong?: boolean }) {
  const { me, space, setSpace } = useView()
  return (
    <select className={strong ? 'quiet-select strong' : 'quiet-select'} aria-label={tr('Bereich')} value={space} onChange={(e) => setSpace(e.target.value)}>
      {me.spaces.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
      {me.spaces.length > 1 && <option value="all">{tr('Alles')}</option>}
    </select>
  )
}

/** Swiping goes through the months, too. At the edges of the screen it belongs to the browser. */
function useSwipe({ first_month: first, last_month: last }: Data, turned = false) {
  const { month, setMonth } = useView()
  const from = useRef<{ x: number; y: number } | null>(null)
  return {
    onTouchStart: (e: TouchEvent) => {
      const { clientX: x, clientY: y } = e.touches[0]
      const [at, end] = turned ? [y, innerHeight] : [x, innerWidth]
      from.current = e.touches.length === 1 && at > 24 && at < end - 24 ? { x, y } : null
    },
    onTouchEnd: (e: TouchEvent) => {
      if (!from.current) return
      const right = e.changedTouches[0].clientX - from.current.x
      const down = e.changedTouches[0].clientY - from.current.y
      const [x, y] = turned ? [down, right] : [right, down]
      from.current = null
      const next = shiftMonth(month, x < 0 ? 1 : -1)
      if (Math.abs(x) > 60 && Math.abs(x) > 2 * Math.abs(y) && next >= first && next <= last) setMonth(next)
    },
  }
}

function MonthPicker({ first, last, plain }: { first: string; last: string; plain?: boolean }) {
  const { month, setMonth } = useView()
  return (
    <div className="months">
      <button type="button" className="round" aria-label={tr('Vorheriger Monat')} disabled={month <= first} onClick={() => setMonth(shiftMonth(month, -1))}><Chevron dir="left" /></button>
      {plain ? <span className="month">{monthName(month)}</span> : <MonthSelect first={first} last={last} />}
      <button type="button" className="round" aria-label={tr('Nächster Monat')} disabled={month >= last} onClick={() => setMonth(shiftMonth(month, 1))}><Chevron dir="right" /></button>
    </div>
  )
}

function MonthSelect({ first, last }: { first: string; last: string }) {
  const { month, setMonth } = useView()
  const all = useMemo(() => {
    const list = []
    const start = month < first ? month : first
    for (let m = month > last ? month : last; m >= start && list.length < 600; m = shiftMonth(m, -1)) list.push(m)
    return list
  }, [first, last, month])
  return (
    <select className="quiet-select" aria-label={tr('Monat')} value={month} onChange={(e) => setMonth(e.target.value)}>
      {all.map((m) => <option key={m} value={m}>{monthName(m)}</option>)}
    </select>
  )
}

/** A limit warns, it does not block anything. */
function Limits({ data }: { data: Data }) {
  const { me, space } = useView()
  if (!data.limits.length) return null
  return (
    <section>
      <h2>{tr('Monatslimits')}</h2>
      {data.limits.map((l) => {
        const over = l.spent > l.limit
        const home = space === 'all' ? me.spaces.find((s) => s.id === l.space_id)?.name : ''
        return (
          <div key={`${l.space_id}-${l.category_id}`} className="limit">
            <div className="line"><strong>{l.name ?? tr('Alle Ausgaben')}{home && <span className="muted"> {home}</span>}</strong><span className="num">{tr('{0} von {1}', eur(l.spent, true), eur(l.limit, true))}</span></div>
            <span className="track" aria-hidden="true"><span className={over ? 'above' : ''} style={{ width: `${Math.min(100, (l.spent / l.limit) * 100)}%` }} /></span>
            <small>{over ? tr('{0} über dem Limit', eur(l.spent - l.limit, true)) : tr('noch {0}', eur(l.limit - l.spent, true))}</small>
          </div>
        )
      })}
    </section>
  )
}

/** During a holiday and shortly after: bookings that may belong to it. */
function Waiting({ data }: { data: Data }) {
  return data.trips.map((t) => (
    <section key={t.id} className="box">
      <strong>{t.name}</strong>
      <p>{tr('{0} aus dieser Zeit {1} noch nicht zugeordnet.', plural(t.count, tr('Ausgabe'), tr('Ausgaben')), t.count === 1 ? tr('ist') : tr('sind'))}</p>
      <Link to={`/mehr/urlaube/${t.id}`}>{tr('Ansehen und zuordnen')}</Link>
    </section>
  ))
}

function ComingRows({ items }: { items: Data['coming'] }) {
  return (
    <div className="rows small">
      {items.map((c) => (
        <div key={`${c.id}-${c.next}`}>
          <span className="muted">{day(c.next)}</span>
          <span className="grow ellipsis">{c.transfer ? tr('Übertrag: {0}', c.name) : c.name}</span>
          <span className="right num">{!c.steady && tr('etwa') + ' '}{signed(c.amount)}{c.counts !== c.amount && <small>{tr('zählt mit {0}', eur(Math.abs(c.counts)))}</small>}</span>
        </div>
      ))}
    </div>
  )
}

function Coming({ data }: { data: Data }) {
  if (!data.coming.length) return null
  return (
    <section>
      <h2>{tr('Kommt noch diesen Monat')}</h2>
      <ComingRows items={data.coming} />
      <Link to="/vertraege">{tr('Alle Verträge')}</Link>
    </section>
  )
}

/** What the user should decide soon: contracts to cancel, and banks that do not deliver any more. */
function Attention({ data }: { data: Data }) {
  const { startSync } = useView()
  const { busy, run } = useAction()
  const decide = (id: number, cancelled: boolean) => run(() => change('POST', `/contracts/${id}/decision`, { cancelled }))
  const bankText = (b: Data['banks'][number]) => {
    const days = plural(b.days, tr('Tag'), tr('Tagen'))
    if (b.kind === 'expired') return tr('Die Erlaubnis bei „{0}“ ist abgelaufen. Seitdem kommen keine neuen Umsätze.', b.name)
    if (b.kind === 'expiring') return b.days ? tr('Die Erlaubnis bei „{0}“ endet in {1}. Danach kommen keine neuen Umsätze mehr.', b.name, days) : tr('Die Erlaubnis bei „{0}“ endet heute. Danach kommen keine neuen Umsätze mehr.', b.name)
    if (b.kind === 'failing') return tr('Der automatische Abruf bei „{0}“ klappt seit {1} nicht.', b.name, days)
    return tr('„{0}“ wurde seit {1} nicht abgerufen.', b.name, days)
  }
  if (!data.banks.length && !data.deadlines.length) return null
  return (
    <section className="box warn attention">
      {data.banks.map((b) => (
        <div key={`bank-${b.id}`}>
          <p>{bankText(b)}</p>
          {b.kind === 'forgotten' ? <div className="actions"><Button onClick={() => startSync(b.id)}>{tr('Jetzt abrufen')}</Button></div> : <p><Link to="/konten">{b.kind === 'failing' ? tr('Ansehen') : tr('Erneuern')}</Link></p>}
        </div>
      ))}
      {data.deadlines.map((d) => (
        <div key={d.id}>
          <strong>{d.name}</strong>
          <p>{d.renews === 1
            ? tr('Bis {0} kannst du zum {1} kündigen. Danach läuft der Vertrag weiter und ist jeden Monat kündbar.', fullDay(d.deadline), fullDay(d.end))
            : tr('Bis {0} kannst du kündigen, sonst verlängert sich der Vertrag am {1} um {2}.', fullDay(d.deadline), fullDay(d.end), renewals[d.renews])}</p>
          <div className="actions">
            <Button disabled={busy} onClick={() => decide(d.id, true)}>{tr('Ich habe gekündigt')}</Button>
            <Button disabled={busy} onClick={() => decide(d.id, false)}>{tr('Weiterlaufen lassen')}</Button>
          </div>
        </div>
      ))}
    </section>
  )
}

// --- desktop ------------------------------------------------------------------------------

const MANY = 11
/** The flow on a phone held sideways is drawn this high, and then stretched to the screen. */
const LOW = 280
const REST = tr('Weitere Kategorien')
const MORE = tr('Weitere Eingänge')

/** What the flow is made of, and what is chosen in it. */
function useFlow(data: Data) {
  const [picked, setPicked] = useState('')
  const [all, setAll] = useState<string[]>([])
  const items: Item[] = [
    ...data.expense.map((g) => ({ ...g, side: 'expense' as const })),
    ...data.saving.filter((g) => g.amount > 0).map((g) => ({ ...g, side: 'saving' as const })),
  ]
  // With an income still to come, what is left now says little about what is free.
  const due = data.forecast && !data.forecast.income && data.forecast.costs <= data.left ? data.forecast.costs : 0
  if (due) items.push(plain('due', tr('Geht noch ab'), due))
  if (data.left > due) items.push(plain('left', due ? tr('Noch frei') : tr('Noch übrig'), data.left - due))
  const from = sources(data)
  const selected = [...items, ...from].find((i) => keyOf(i) === picked) ?? items[0] ?? from[0]
  return { items, from, all, selected, unfold: (name: string) => setAll([...all, name]), choose: (g: Item) => setPicked(keyOf(g)) }
}

/** Also for a phone held sideways: there the flow fills the screen, and everything else follows below. */
function Large({ data, accounts, sideways }: { data: Data; accounts: Account[]; sideways: boolean }) {
  const { month } = useView()
  const swipe = useSwipe(data)
  const details = useRef<HTMLElement>(null)
  const { items, from, all, selected, unfold, choose } = useFlow(data)
  const pick = (g: Item) => {
    if (g.name === REST || g.name === MORE) return unfold(g.name)
    choose(g)
    if (sideways) details.current?.scrollIntoView({ behavior: 'smooth' })
  }
  const picker = <MonthPicker first={data.first_month} last={data.last_month} />
  return (
    <main>
      <div className={sideways ? 'hero wide' : 'hero'} {...(sideways && swipe)}>
        {sideways ? <div className="hero-line"><SpaceSelect strong />{picker}<h1>{headline(data)}</h1></div> : (
          <div className="hero-line">
            <div><h1>{headline(data)}</h1>{data.forecast && <p className="hero-text">{forecastText(data)}</p>}<p className="hero-text">{balanceText(data)}</p></div>
            {picker}
          </div>
        )}
        {items.length > 0 && <Flow data={data} items={items} from={from} selected={keyOf(selected)} all={all} pick={pick} low={sideways} />}
      </div>
      <div className="page columns">
        {selected && (
          <section ref={details}>
            <div className="line"><h2>{selected.name}</h2><span className="muted">{compare(selected)}</span></div>
            {selected.side === 'due' ? <ComingRows items={data.coming} /> : selected.side === 'left' ? <p>{tr('Das ist im {0} noch nicht ausgegeben oder gespart.', monthName(month))}</p> : <GroupTable key={keyOf(selected)} group={selected} />}
          </section>
        )}
        <div className="stack wide">
          <Attention data={data} />
          <Review items={data.review} count={data.review_count} />
          <Waiting data={data} />
          <Shifted data={data} />
          <Limits data={data} />
          <Coming data={data} />
          <WhatWasLeft data={data} />
          <AccountList accounts={accounts} />
        </div>
      </div>
    </main>
  )
}

// The diagram lies on the dark head of the page, in both views.
const BASE: Record<Item['side'], string> = { expense: '#8fc4c2', income: '#5f8f93', savings: '#5f8f93', balance: '#5f8f93', saving: '#3f7f86', due: '#bfdad8', left: '#f2fbf9' }
const CHOSEN = '#ffb088'

function Flow({ data, items, from, selected, all, pick, low }: { data: Data; items: Item[]; from: Item[]; selected: string; all: string[]; pick: (g: Item) => void; low: boolean }) {
  const many = low ? 8 : MANY
  let shown = items
  if (!all.includes(REST) && items.length > many) {
    // Small categories would only be hairlines: fold them into one entry.
    const expenses = items.filter((i) => i.side === 'expense')
    const others = items.filter((i) => i.side !== 'expense')
    const keep = Math.max(many - 1 - others.length, 0)
    const rest = expenses.slice(keep)
    const sum = rest.reduce((n, g) => n + g.amount, 0)
    shown = [...expenses.slice(0, keep), plain('expense', REST, sum), ...others]
  }
  const incoming = [...from]
  if (!all.includes(MORE) && incoming.length > 4) {
    const rest = incoming.splice(3)
    incoming.push(plain('income', MORE, rest.reduce((n, g) => n + g.amount, 0)))
  }
  const total = incoming.reduce((n, s) => n + s.amount, 0)
  const scale = (k: number) => {
    const place = (g: Item, least: number) => ({ ...g, h: g.amount * k, slot: Math.max(g.amount * k + (low ? 5 : 8), least) })
    const right = shown.map((g) => place(g, low ? 30 : 32))
    const left = incoming.map((g) => place(g, low ? 48 : 56))
    const sum = (list: { slot: number }[]) => list.reduce((n, g) => n + g.slot, 0)
    return { right, left, rightSum: sum(right), leftSum: sum(left), height: Math.max(sum(right), sum(left)), body: total * k }
  }
  let sized = scale((low ? LOW : 310) / total)
  if (low) {
    // Smaller until it fits; with every category unfolded it may become higher than the screen.
    while (sized.height > LOW && sized.body > 90) sized = scale((sized.body * 0.97) / total)
    sized.height = Math.max(sized.height, LOW)
  }
  const { right, left, rightSum, leftSum, height, body } = sized
  const trunkTop = (height - body) / 2
  const part = (y: number) => `${(y / height) * 100}%`
  const ribbon = (x0: number, a: number, x1: number, b: number, h: number) => {
    const m = (x0 + x1) / 2
    return `M${x0} ${a}C${m} ${a} ${m} ${b} ${x1} ${b}V${b + h}C${m} ${b + h} ${m} ${a + h} ${x0} ${a + h}Z`
  }
  let y = (height - leftSum) / 2
  let trunk = trunkTop
  const leftPaths = left.map((g) => {
    const top = y
    const d = ribbon(0, y + (g.slot - g.h) / 2, 252, trunk, g.h)
    y += g.slot
    trunk += g.h
    return { ...g, d, top }
  })
  const rightTop = (height - rightSum) / 2
  y = rightTop
  trunk = trunkTop
  const rightPaths = right.map((g) => {
    const d = ribbon(262, trunk, 800, y + (g.slot - g.h) / 2, g.h)
    y += g.slot
    trunk += g.h
    return { ...g, d }
  })
  return (
    <div className="flow" style={{ height: low ? `calc(var(--room) * ${height / LOW})` : height }}>
      <div className="flow-left">
        {leftPaths.map((g) => (
          <button key={keyOf(g)} type="button" aria-pressed={keyOf(g) === selected} style={{ top: part(g.top), height: part(g.slot) }} onClick={() => pick(g)}><span>{g.name}</span><strong>{eur(g.amount, true)}</strong></button>
        ))}
      </div>
      <svg role="img" aria-label={tr('Geldfluss: {0} Einnahmen verteilen sich auf {1} Kategorien. Die Beträge stehen daneben.', eur(data.earned, true), data.expense.length)}
        viewBox={`0 0 800 ${height}`} preserveAspectRatio="none">
        {[...leftPaths, ...rightPaths].map((g) => (
          <path key={keyOf(g)} d={g.d} fill={keyOf(g) === selected ? CHOSEN : BASE[g.side]} onClick={() => pick(g)}>
            <title>{`${g.name}: ${eur(g.amount)}`}</title>
          </path>
        ))}
        <rect x="252" y={trunkTop} width="10" height={body} fill="#f2fbf9" />
      </svg>
      <div className="flow-right">
        <div style={{ height: part(rightTop) }} />
        {rightPaths.map((g) => (
          <button key={keyOf(g)} type="button" aria-pressed={keyOf(g) === selected} style={{ height: part(g.slot) }} onClick={() => pick(g)}>
            <span className="ellipsis">{g.name}</span><span className="num">{eur(g.amount, true)}</span>
          </button>
        ))}
      </div>
    </div>
  )
}

const tripText = (t: TripDetail, g: Item, month: string) => tr('Insgesamt {0}, davon {1} im {2}.', eur(t.total), eur(g.amount), monthName(month))

function GroupTable({ group }: { group: Item }) {
  const { month } = useView()
  const { items, trip } = useBookings(group)
  const { data: categories } = useApi<Category[]>('/categories')
  const [more, setMore] = useState(false)
  if (!items) return null
  const cut = !more && !trip && items.length > 10
  return (
    <>
      {trip && <p>{tripText(trip, group, month)} <Link to={`/mehr/urlaube/${trip.id}`}>{tr('Zuordnen und bearbeiten')}</Link></p>}
      <table className="table">
        <thead><tr><th scope="col">{tr('Datum')}</th><th scope="col">{group.side === 'income' ? tr('Von') : tr('Empfänger')}</th><th scope="col">{tr('Kategorie')}</th><th scope="col" className="right">{tr('Betrag')}</th></tr></thead>
        <tbody>
          {(cut ? items.slice(0, 8) : items).map((t) => (
            <tr key={`${t.id}-${t.shown_amount}`}>
              <td className="muted num">{trip ? fullDay(t.date) : day(t.date)}</td>
              <th scope="row"><Link to={`/umsaetze?id=${t.id}`}>{t.payee || t.purpose || tr('Ohne Namen')}</Link></th>
              <td className="pick">{categories && <CategorySelect t={t} all={categories} />}</td>
              <td className="right num">{eur(amountOf(t))}<small>{partOf(t)}</small></td>
            </tr>
          ))}
        </tbody>
      </table>
      {cut && <button type="button" className="text-button" onClick={() => setMore(true)}>{tr('Alle {0} zeigen', items.length)}</button>}
    </>
  )
}

function accountState(a: Account): string {
  if (a.connected) return ago(a.last_sync)
  const known = a.kind === 'depot' ? a.balance_at : a.newest
  return known ? tr('Stand {0}', day(known)) : ''
}

function AccountList({ accounts }: { accounts: Account[] }) {
  const { startSync } = useView()
  const sum = accounts.reduce((n, a) => n + a.balance, 0)
  const offered = new Set<number>()
  return (
    <section>
      <div className="line"><h2>{tr('Konten und Depots')}</h2><span className="muted">{tr('zusammen {0}', eur(sum, true))}</span></div>
      <div className="rows">
        {accounts.map((a) => {
          // One button per bank, not per account.
          const old = a.connection_id && !offered.has(a.connection_id) && (!a.last_sync || Date.now() - +new Date(a.last_sync) > 12 * 3600e3)
          if (a.connection_id) offered.add(a.connection_id)
          return (
            <div key={a.id}>
              <span className="grow"><Link to={`/umsaetze?account=${a.id}`}>{a.name}</Link> <span className="muted">{accountState(a)}</span></span>
              {old && <Button look="accent" onClick={() => startSync(a.connection_id!)}>{tr('Aktualisieren')}</Button>}
              <span className="num">{eur(a.balance)}</span>
            </div>
          )
        })}
      </div>
    </section>
  )
}

// --- phone --------------------------------------------------------------------------------

/** The flow lying on its side over the whole screen of an upright phone: a web page cannot turn the screen itself. */
function Turned({ data, onClose }: { data: Data; onClose: (to?: Item) => void }) {
  const ref = useModal()
  const swipe = useSwipe(data, true)
  const { items, from, selected, choose } = useFlow(data)
  // What the lists below show as well is opened there, for its payments.
  const pick = (g: Item) => (g.side === 'saving' || g.side === 'due' || g.side === 'left' ? choose(g) : onClose(g))
  return (
    <dialog ref={ref} className="turned hero wide" aria-label={tr('Geldfluss')} onCancel={(e) => { e.preventDefault(); onClose() }} {...swipe}>
      <div className="hero-line"><MonthPicker first={data.first_month} last={data.last_month} plain /><h1>{headline(data)}</h1><Close onClick={() => onClose()} /></div>
      {items.length > 0 && <Flow data={data} items={items} from={from} selected={keyOf(selected)} all={[]} pick={pick} low />}
    </dialog>
  )
}

function Small({ data, accounts }: { data: Data; accounts: Account[] }) {
  const { month } = useView()
  const swipe = useSwipe(data)
  const [turned, setTurned] = useState(false)
  const [open, setOpen] = useState('')
  const close = (to?: Item) => {
    setTurned(false)
    if (!to) return
    const all = to.name === REST || to.name === MORE
    if (!all) setOpen(keyOf(to))
    document.getElementById(all ? to.side : keyOf(to))?.scrollIntoView()
  }
  const { spent, saved, left, forecast } = data
  const over = left ? 0 : data.from_balance
  const due = Math.min(forecast?.costs ?? 0, Math.max(left, 0))
  const current = month === today().slice(0, 7)
  return (
    <main>
      <div className="hero small" {...swipe}>
        <div className="hero-line"><SpaceSelect strong /><MonthPicker first={data.first_month} last={data.last_month} /></div>
        <h1>{forecast ? (forecast.free < 0 ? tr('Bis Monatsende fehlen voraussichtlich') : tr('Noch frei bis Monatsende')) : left < 0 ? tr('Mehr ausgegeben als eingenommen') : over ? tr('Mehr ausgegeben und gespart als eingenommen') : current ? tr('Noch übrig') : tr('Übrig geblieben')}</h1>
        <div className="big">{eur(forecast ? Math.abs(forecast.free) : over || Math.abs(left), true)}</div>
        {spent + saved > 0 && (
          <div className="share" role="img" aria-label={tr('{0} ausgegeben, {1} gespart, {2} übrig', eur(spent, true), eur(saved, true), eur(Math.max(left, 0), true))}>
            {spent > 0 && <div style={{ flexGrow: spent, background: '#8fc4c2' }} />}
            {saved > 0 && <div style={{ flexGrow: saved, background: '#4b8f96' }} />}
            {due > 0 && <div className="due" style={{ flexGrow: due }} />}
            {left > due && <div style={{ flexGrow: left - due, background: '#ffffff' }} />}
          </div>
        )}
        <div className="line legend">
          <span><i style={{ background: '#8fc4c2' }} />{tr('{0} ausgegeben', eur(spent, true))}</span>
          {saved !== 0 && <span><i style={{ background: '#4b8f96' }} />{tr('{0} gespart', eur(saved, true))}</span>}
          {due > 0 && <span><i className="due" />{tr('{0} gehen noch ab', eur(due, true))}</span>}
        </div>
        {forecast && <p className="hero-text">{forecastText(data)}</p>}
        {data.from_savings > 0 && <p className="hero-text">{tr('{0} davon hast du vom Ersparten geholt.', eur(data.from_savings, true))}</p>}
        <p className="hero-text">{balanceText(data)}</p>
        {data.expense.length > 0 && (
          <button type="button" className="button show-flow" onClick={() => setTurned(true)}>
            <svg aria-hidden="true" width="22" height="18" viewBox="0 0 22 18" fill="none" stroke="currentColor" strokeWidth="2"><path d="M1 9h4c7 0 6-7 16-7M5 9h16M5 9c7 0 6 7 16 7" /></svg>
            {tr('Geldfluss anzeigen')}
          </button>
        )}
      </div>
      {turned && <Turned data={data} onClose={close} />}
      <Review items={data.review} count={data.review_count} />
      {data.trips.length + data.deadlines.length + data.banks.length > 0 && <div className="page stack"><Attention data={data} /><Waiting data={data} /></div>}
      <section className="page" id="expense">
        <h2>{tr('Wohin es ging')}</h2>
        {data.compared_months >= 2 && <p className="hint">{tr('Der Strich zeigt deinen normalen Monat.')}</p>}
        {!data.expense.length && <p>{tr('Im {0} gibt es noch keine Ausgaben.', monthName(month))}</p>}
        <Bars items={data.expense.map((g) => ({ ...g, side: 'expense' }))} open={open} setOpen={setOpen} />
      </section>
      {data.income.length > 0 && <section className="page" id="income"><h2>{tr('Woher es kam')}</h2><Bars items={sources(data)} open={open} setOpen={setOpen} /></section>}
      <div className="page stack wide"><Shifted data={data} /><Limits data={data} /><Coming data={data} /><WhatWasLeft data={data} /><AccountList accounts={accounts} /></div>
    </main>
  )
}

/** Entries as bars, each opens to the bookings behind it. */
function Bars({ items, open, setOpen }: { items: Item[]; open: string; setOpen: (key: string) => void }) {
  const scale = Math.max(...items.map((g) => Math.max(g.amount, g.normal ?? 0)), 1)
  return items.map((g) => {
    const on = open === keyOf(g)
    return (
      <div key={keyOf(g)} id={keyOf(g)} className="bar">
        <button type="button" aria-expanded={on} onClick={() => setOpen(on ? '' : keyOf(g))}>
          <span className="line"><strong>{g.name}</strong><span className="num">{eur(g.amount, true)}</span></span>
          <span className="track" aria-hidden="true">
            <span className={g.above ? 'above' : ''} style={{ width: `${(g.amount / scale) * 100}%` }} />
            {!!g.normal && !g.open && <i style={{ left: `calc(${(g.normal / scale) * 100}% - 1px)` }} />}
          </span>
        </button>
        {on && <GroupRows group={g} />}
      </div>
    )
  })
}

function GroupRows({ group }: { group: Item }) {
  const { month } = useView()
  const { items, trip } = useBookings(group)
  const { data: categories } = useApi<Category[]>('/categories')
  const [more, setMore] = useState(false)
  const note = compare(group)
  const sign = group.side === 'income' ? 1 : -1
  const cut = !more && !trip && !!items && items.length > 8
  return (
    <div className="bar-rows">
      {note && <p>{note[0].toUpperCase() + note.slice(1)}</p>}
      {trip && <p>{tripText(trip, group, month)}</p>}
      {(cut ? items.slice(0, 6) : items)?.map((t) => (
        <div key={`${t.id}-${t.shown_amount}`}>
          <Link to={`/umsaetze?id=${t.id}`}><span className="ellipsis">{t.payee || t.purpose} <small className="inline">{trip ? fullDay(t.date) : day(t.date)}{partOf(t) && ` · ${partOf(t)}`}</small></span><span className="num">{eur(sign * amountOf(t))}</span></Link>
          {(group.side === 'income' || group.open) && categories && <div className="pick"><CategorySelect t={t} all={categories} /></div>}
        </div>
      ))}
      {cut && <button type="button" className="text-button" onClick={() => setMore(true)}>{tr('Alle {0} zeigen', items.length)}</button>}
      {trip && <Link to={`/mehr/urlaube/${trip.id}`}>{tr('Zuordnen und bearbeiten')}</Link>}
    </div>
  )
}
