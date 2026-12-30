import { useState } from 'react'
import { useApi } from './api'
import { tr } from './i18n'
import { Check, Field, Link } from './ui'
import { useView } from './view'

export interface Home { people: number[]; space: number | null; name: string }

/** The people besides me who see an account decide in which space it lies; nobody has to think about spaces. */
export function useHomes() {
  const { me, space } = useView()
  const { data: users } = useApi<{ id: number; username: string }[]>('/users')
  const others = (users ?? []).filter((u) => u.id !== me.id)
  const members = (id: number) => me.spaces.find((s) => s.id === id)!.members.map((m) => m.id).filter((m) => m !== me.id)
  const start = (id?: number | null): Home => {
    const at = id ?? (space === 'all' ? me.spaces[0].id : Number(space))
    return { people: members(at), space: at, name: '' }
  }
  const same = (h: Home) => me.spaces.filter((s) => {
    const m = members(s.id)
    return m.length === h.people.length && m.every((p) => h.people.includes(p))
  })
  const suggested = (h: Home) => tr('Gemeinsam mit {0}', others.filter((o) => h.people.includes(o.id)).map((o) => o.username).join(', ')).slice(0, 60)
  /** What the server wants to know. */
  const body = (h: Home) => {
    const found = same(h)
    const chosen = found.find((s) => s.id === h.space) ?? found[0]
    return chosen ? { space_id: chosen.id } : { space_id: me.spaces[0].id, people: h.people, space_name: h.name.trim() || suggested(h) }
  }
  return { me, others, start, same, suggested, body }
}

export function WhoSees({ home, onChange, homes, moving, busy }: {
  home: Home; onChange: (h: Home) => void; homes: ReturnType<typeof useHomes>; moving?: boolean; busy?: boolean // the bank is waiting: no way out of the page
}) {
  const { me, others } = homes
  const [start] = useState(home.space)
  const found = homes.same(home)
  const chosen = found.find((s) => s.id === home.space) ?? found[0]
  const toggle = (id: number, on: boolean) => onChange({ ...home, people: on ? [...home.people, id] : home.people.filter((p) => p !== id) })
  return (
    <>
      {others.length > 0 ? (
        <fieldset>
          <legend>{tr('Wer sieht dieses Konto außer dir?')}</legend>
          {others.map((o) => <Check key={o.id} label={o.username} checked={home.people.includes(o.id)} onChange={(on) => toggle(o.id, on)} />)}
          {home.people.length > 0 && <p className="hint">{tr('Ihr seht und bearbeitet dort alle dasselbe: Kontostand, Umsätze und Kategorien.')}</p>}
        </fieldset>
      ) : !busy && <p className="hint">{tr('Nur du siehst dieses Konto.')} {me.is_admin ? <Link to="/mehr/bereiche">{tr('Person anlegen, um es zu teilen')}</Link> : ''}</p>}
      {found.length > 1 && (
        <Field label={tr('Bereich')}>
          {(id) => <select id={id} value={chosen!.id} onChange={(e) => onChange({ ...home, space: Number(e.target.value) })}>{found.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>}
        </Field>
      )}
      {!found.length && (
        <Field label={tr('Name für den gemeinsamen Bereich')} hint={tr('Dort liegen künftig alle Konten, die genau ihr zusammen seht.')}>
          {(id) => <input id={id} maxLength={60} placeholder={homes.suggested(home)} value={home.name} onChange={(e) => onChange({ ...home, name: e.target.value })} />}
        </Field>
      )}
      {moving && chosen?.id !== start && <p className="hint">{tr('Alle Umsätze ziehen mit um.')}</p>}
    </>
  )
}
