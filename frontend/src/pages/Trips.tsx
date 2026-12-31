import { useState } from 'react'
import { api, change, refresh, type Trip, type TripDetail, type Tx, useApi } from '../api'
import { day, eur, fullDay, plural } from '../format'
import { tr } from '../i18n'
import { Button, Check, Chevron, Confirm, Dialog, Field, Form, go, Link, Problem, useAction } from '../ui'
import { useView } from '../view'

export const Trips = ({ id }: { id: number | null }) => (id ? <Detail id={id} /> : <List />)

function period(t: Trip): string {
  const [from, to] = [t.start ?? t.first, t.end ?? (t.start ? null : t.last)]
  if (!from) return ''
  if (!to) return tr('seit {0}', fullDay(from))
  return from === to ? fullDay(from) : tr('{0} bis {1}', from.slice(0, 4) === to.slice(0, 4) ? day(from) : fullDay(from), fullDay(to))
}
const days = (t: Trip) => (t.start && t.end ? Math.round((+new Date(t.end) - +new Date(t.start)) / 864e5) + 1 : 0)

function List() {
  const { me } = useView()
  // From all spaces: a family trip also matters to whoever paid for it privately.
  const { data, error } = useApi<Trip[]>('/tags')
  const [adding, setAdding] = useState(false)
  if (!data) return <Problem text={error} />
  const home = (t: Trip) => (me.spaces.length > 1 ? me.spaces.find((s) => s.id === t.space_id)?.name : '')
  const list = (found: Trip[]) => (
    <div className="rows">
      {found.map((t) => (
        <div key={t.id}>
          <span className="grow"><Link to={`/mehr/urlaube/${t.id}`}>{t.name}</Link><br /><small>{[period(t), plural(t.count, tr('Umsatz'), tr('Umsätze')), home(t)].filter(Boolean).join(' · ')}</small></span>
          <span className="num">{eur(t.total)}</span>
        </div>
      ))}
    </div>
  )
  const [trips, tags] = [data.filter((t) => t.separate), data.filter((t) => !t.separate)]
  return (
    <>
      <p>{tr('Was zu einem Urlaub oder Projekt gehört, steht in der Übersicht als eigener Posten. In den Vergleich mit deinem normalen Monat und in die Monatslimits fließt es nicht ein. Ein Tag ist nur ein Etikett und ändert daran nichts.')}</p>
      <Button look="main" onClick={() => setAdding(true)}>{tr('Urlaub oder Tag anlegen')}</Button>
      {trips.length > 0 && <section><h2>{tr('Urlaube und Projekte')}</h2>{list(trips)}</section>}
      {tags.length > 0 && <section><h2>{tr('Tags')}</h2>{list(tags)}</section>}
      {adding && <EditTrip onClose={() => setAdding(false)} saved={(id) => go(`/mehr/urlaube/${id}`)} />}
    </>
  )
}

/** Creates one, or changes the given one. */
function EditTrip({ trip, spaceId, onClose, saved }: { trip?: Trip; spaceId?: number; onClose: () => void; saved?: (id: number) => unknown }) {
  const { me, space } = useView()
  const { busy, run } = useAction()
  const [name, setName] = useState(trip?.name ?? '')
  const [separate, setSeparate] = useState(trip?.separate ?? true)
  const [start, setStart] = useState(trip?.start ?? '')
  const [end, setEnd] = useState(trip?.end ?? '')
  const [home, setHome] = useState(String(spaceId ?? (space === 'all' ? me.spaces[0].id : space)))
  const save = () => run(async () => {
    const body = { name: name.trim(), separate, start: (separate && start) || null, end: (separate && start && end) || null }
    if (trip) await api('PUT', `/tags/${trip.id}`, body)
    else await saved?.((await api<{ id: number }>('POST', '/tags', { ...body, space_id: Number(home) })).id)
    refresh()
    onClose()
  })
  return (
    <Dialog title={trip ? tr('Bearbeiten') : tr('Urlaub oder Tag anlegen')} onClose={onClose}>
      <Form onSubmit={save}>
        <div className="filters">
          <button type="button" aria-pressed={separate} onClick={() => setSeparate(true)}>{tr('Urlaub oder Projekt')}</button>
          <button type="button" aria-pressed={!separate} onClick={() => setSeparate(false)}>{tr('Tag')}</button>
        </div>
        <p className="hint">{separate ? tr('Zählt extra und lässt deinen normalen Monat unverändert.') : tr('Fasst Umsätze zusammen, zum Beispiel für die Steuer. In der Übersicht ändert sich nichts.')}</p>
        <Field label={tr('Name')}>{(id) => <input id={id} autoFocus maxLength={60} placeholder={separate ? tr('z. B. Italien 2027') : tr('z. B. Steuer')} value={name} onChange={(e) => setName(e.target.value)} />}</Field>
        {separate && (
          <>
            <div className="pair">
              <Field label={tr('Erster Tag')}>{(id) => <input id={id} type="date" value={start} onChange={(e) => setStart(e.target.value)} />}</Field>
              <Field label={tr('Letzter Tag')}>{(id) => <input id={id} type="date" min={start} value={end} disabled={!start} onChange={(e) => setEnd(e.target.value)} />}</Field>
            </div>
            <p className="hint">{tr('Mit Zeitraum schlägt Moneander die passenden Ausgaben vor. Flug, Anzahlung oder spätere Abbuchungen gehören trotzdem dazu: Auch davor und danach sucht Moneander, und du kannst jeden Umsatz selbst hinzufügen.')}</p>
          </>
        )}
        {!trip && !spaceId && me.spaces.length > 1 && (
          <Field label={tr('Bereich')} hint={tr('Bei „Family“ können alle Mitglieder zuordnen, auch was sie privat bezahlt haben.')}>
            {(id) => <select id={id} value={home} onChange={(e) => setHome(e.target.value)}>{me.spaces.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>}
          </Field>
        )}
        <Button look="main" type="submit" disabled={busy || !name.trim()}>{trip ? tr('Speichern') : tr('Anlegen')}</Button>
      </Form>
    </Dialog>
  )
}

function Detail({ id }: { id: number }) {
  const { me } = useView()
  const { data: t, error } = useApi<TripDetail>(`/tags/${id}`)
  const [dialog, setDialog] = useState<'edit' | 'delete' | 'search' | ''>('')
  const { busy, run } = useAction()
  const back = <Link to="/mehr/urlaube" className="back"><Chevron dir="left" />{tr('Urlaube und Tags')}</Link>
  if (!t) return <>{back}<Problem text={error} /></>
  const most = Math.max(...t.categories.map((c) => c.amount), 1)
  const home = me.spaces.length > 1 ? me.spaces.find((s) => s.id === t.space_id)?.name : ''
  return (
    <>
      {back}
      <h1>{t.name}</h1>
      <p>
        <span className="amount">{eur(t.total)}</span>{' '}
        <span className="muted">{[days(t) > 1 && t.total > 0 && tr('{0} pro Tag', eur(t.total / days(t), true)), period(t), home].filter(Boolean).join(' · ')}</span>
      </p>
      {t.suggested.length > 0 && <Suggested key={t.suggested.map((s) => s.id).join()} trip={t} items={t.suggested} during />}
      {t.around.length > 0 && <Suggested key={t.around.map((s) => s.id).join()} trip={t} items={t.around} during={false} />}
      {t.categories.length > 0 && (
        <section>
          <h2>{tr('Wofür')}</h2>
          {t.categories.map((c) => (
            <div key={c.name} className="limit">
              <div className="line"><span>{c.name}</span><span className="num">{eur(c.amount)}</span></div>
              <span className="track" aria-hidden="true"><span style={{ width: `${Math.max(0, c.amount / most) * 100}%` }} /></span>
            </div>
          ))}
        </section>
      )}
      <section>
        <div className="line"><h2>{tr('Umsätze')}</h2><Button onClick={() => setDialog('search')}>{tr('Umsatz hinzufügen')}</Button></div>
        {!t.items.length && <p>{tr('Noch nichts zugeordnet.')}</p>}
        <div className="rows">
          {t.items.map((x) => (
            <div key={x.id}>
              <span className="grow"><Link to={`/umsaetze?id=${x.id}`}>{x.payee || x.purpose || tr('Ohne Namen')}</Link><br /><small>{about(x)}</small></span>
              <span className="num">{eur(-x.amount)}</span>
              <button type="button" className="text-button" disabled={busy} aria-label={tr('{0} entfernen', x.payee)} onClick={() => run(() => change('POST', `/tags/${id}/bookings`, { remove: [x.id] }))}>{tr('Entfernen')}</button>
            </div>
          ))}
        </div>
      </section>
      <div className="actions">
        <Button onClick={() => setDialog('edit')}>{tr('Bearbeiten')}</Button>
        <button type="button" className="text-button danger" onClick={() => setDialog('delete')}>{tr('Löschen')}</button>
      </div>
      {dialog === 'search' && <SearchDialog trip={t} onClose={() => setDialog('')} />}
      {dialog === 'edit' && <EditTrip trip={t} onClose={() => setDialog('')} />}
      {dialog === 'delete' && <Confirm title={tr('„{0}“ löschen?', t.name)} text={tr('Die Umsätze bleiben erhalten und zählen wieder ganz normal in ihren Kategorien.')} action={tr('Löschen')}
        onYes={async () => { await api('DELETE', `/tags/${id}`); go('/mehr/urlaube'); refresh() }} onClose={() => setDialog('')} />}
    </>
  )
}

const about = (x: Tx) => [fullDay(x.date), x.shared ? tr('von {0}', x.shared.by ?? tr('jemandem')) : x.account, x.splits.length ? tr('aufgeteilt') : x.category].filter(Boolean).join(' · ')

/** During the trip most things belong to it, before and after only some. What is not chosen is not suggested again. */
function Suggested({ trip, items, during }: { trip: TripDetail; items: Tx[]; during: boolean }) {
  const { me } = useView()
  const { busy, run } = useAction()
  const [off, setOff] = useState<number[]>(during ? [] : items.map((x) => x.id))
  const taken = items.filter((x) => !off.includes(x.id))
  const sum = taken.reduce((n, x) => n - x.amount, 0)
  const elsewhere = taken.some((x) => x.space_id !== trip.space_id)
  const save = () => run(() => change('POST', `/tags/${trip.id}/bookings`, { add: taken.map((x) => x.id), skip: off }))
  return (
    <section className="card">
      <h2>{during ? tr('Gehört das dazu?') : tr('Davor oder danach gebucht')}</h2>
      <p>{during ? tr('Ausgaben aus dieser Zeit, ohne deine Verträge. Nimm die Haken weg, wo es nicht passt.') : tr('Das könnte auch dazugehören, zum Beispiel als Anzahlung oder späte Abbuchung. Wähle aus, was passt.')}</p>
      {items.map((x) => (
        <Check key={x.id} checked={!off.includes(x.id)} onChange={(on) => setOff(on ? off.filter((i) => i !== x.id) : [...off, x.id])}
          label={<span className="line"><span>{x.payee || x.purpose || tr('Ohne Namen')}<br /><small>{about(x)}</small></span><span className="num">{eur(-x.amount)}</span></span>} />
      ))}
      {elsewhere && <p className="hint">{tr('Was von einem anderen Bereich bezahlt wurde, wird dabei für „{0}“ freigegeben. Zu sehen sind dort Name, Tag und Betrag.', me.spaces.find((s) => s.id === trip.space_id)?.name)}</p>}
      <div className="actions">
        <Button look={taken.length ? 'main' : 'plain'} disabled={busy} onClick={save}>{taken.length ? tr('{0} zuordnen ({1})', plural(taken.length, tr('Umsatz'), tr('Umsätze')), eur(sum)) : tr('Nichts davon gehört dazu')}</Button>
      </div>
    </section>
  )
}

/** For everything that is not suggested. */
function SearchDialog({ trip, onClose }: { trip: TripDetail; onClose: () => void }) {
  const { busy, run } = useAction()
  const [q, setQ] = useState('')
  const { data } = useApi<{ items: Tx[] }>(q.trim().length > 1 ? `/transactions?space=all&limit=20&q=${encodeURIComponent(q.trim())}` : null)
  const found = data?.items.filter((x) => x.flow === 'normal' && (!x.shared || x.space_id === trip.space_id))
  return (
    <Dialog title={tr('Umsatz hinzufügen')} onClose={onClose}>
      <p className="hint">{tr('Das Datum spielt keine Rolle, auch Erstattungen kannst du zuordnen.')}</p>
      <input type="search" autoFocus aria-label={tr('Umsatz suchen')} placeholder={tr('Empfänger, Betrag oder Kategorie')} value={q} onChange={(e) => setQ(e.target.value)} />
      {found && !found.length && <p>{tr('Nichts gefunden.')}</p>}
      <div className="rows">
        {found?.map((x) => {
          const here = x.tags.some((g) => g.id === trip.id)
          return (
            <div key={x.id}>
              <span className="grow">{x.payee || x.purpose || tr('Ohne Namen')}<br /><small>{about(x)}</small></span>
              <span className="num">{eur(-x.amount)}</span>
              {here ? <span className="muted">{tr('dabei')}</span> : <button type="button" className="text-button" disabled={busy} aria-label={tr('{0} hinzufügen', x.payee)} onClick={() => run(() => change('POST', `/tags/${trip.id}/bookings`, { add: [x.id] }))}>{tr('Hinzufügen')}</button>}
            </div>
          )
        })}
      </div>
    </Dialog>
  )
}

// --- at a booking -------------------------------------------------------------------------

export function TagLine({ t }: { t: Tx }) {
  const { busy, run } = useAction()
  const [open, setOpen] = useState(false)
  return (
    <div className="tag-line">
      {t.tags.map((g) => (
        <span key={g.id} className="tag">
          <Link to={`/mehr/urlaube/${g.id}`}>{g.name}</Link>
          <button type="button" disabled={busy} aria-label={tr('{0} entfernen', g.name)} onClick={() => run(() => change('POST', `/tags/${g.id}/bookings`, { remove: [t.id] }))}>×</button>
        </span>
      ))}
      <button type="button" className="text-button" onClick={() => setOpen(true)}>{t.tags.length ? tr('Weiterer Tag') : tr('Urlaub oder Tag zuordnen')}</button>
      {open && <TagDialog t={t} onClose={() => setOpen(false)} />}
    </div>
  )
}

function TagDialog({ t, onClose }: { t: Tx; onClose: () => void }) {
  const { me } = useView()
  const { busy, run } = useAction()
  const { data } = useApi<Trip[]>('/tags')
  const [adding, setAdding] = useState(false)
  // Someone else's booking can only get a tag of the space it is shared with.
  const free = data?.filter((g) => !t.tags.some((x) => x.id === g.id) && (!t.shared || g.space_id === t.space_id))
  const put = (id: number) => change('POST', `/tags/${id}/bookings`, { add: [t.id] })
  if (adding || (data && !data.length)) return <EditTrip spaceId={t.shared ? t.space_id : undefined} onClose={onClose} saved={put} />
  const name = (id: number) => me.spaces.find((s) => s.id === id)?.name
  return (
    <Dialog title={tr('Urlaub oder Tag')} onClose={onClose}>
      <div className="ways stack">
        {free?.map((g) => (
          <button key={g.id} type="button" disabled={busy} onClick={() => run(async () => { await put(g.id); onClose() })}>
            <strong>{g.name}</strong>
            <span>{[g.separate ? period(g) || tr('Urlaub oder Projekt') : tr('Tag'), me.spaces.length > 1 && name(g.space_id)].filter(Boolean).join(' · ')}</span>
          </button>
        ))}
        <button type="button" onClick={() => setAdding(true)}><strong>{tr('Neu anlegen')}</strong><span>{tr('Urlaub, Projekt oder Tag')}</span></button>
      </div>
      {free?.some((g) => g.space_id !== t.space_id) && <p className="hint">{tr('Wählst du etwas aus einem anderen Bereich, wird der Umsatz dafür freigegeben. Zu sehen sind dort Name, Tag und Betrag.')}</p>}
    </Dialog>
  )
}
