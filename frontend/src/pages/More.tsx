import { useState, type ReactNode } from 'react'
import { api, change, refresh, type Account, type Alike, type Category, type Condition, type Rule, type Side, type Status, useApi } from '../api'
import { eur, euroInput, parseEuro, plural, sides } from '../format'
import { tr } from '../i18n'
import { DataPage, LanguageField, ThemeField } from '../backup'
import { CategoryOptions } from '../review'
import { Button, Check, Chevron, Confirm, Dialog, Field, Form, Link, Problem, useAction, usePhone, useToast } from '../ui'
import { useView } from '../view'
import { Import } from './Import'
import { toProvider } from './Login'
import { Trips } from './Trips'

const SECTIONS: [string, string][] = [['urlaube', tr('Urlaube und Tags')], ['regeln', tr('Regeln')], ['kategorien', tr('Kategorien')], ['import', tr('Import')], ['daten', tr('Sicherung und Export')], ['bereiche', tr('Bereiche und Personen')], ['zugang', tr('Mein Zugang')]]

export function More({ section, item, signOut }: { section: string; item: string; signOut: () => void }) {
  const phone = usePhone()
  const current = SECTIONS.find(([id]) => id === section) ?? (phone ? null : SECTIONS[0])
  const menu = (
    <nav className="side" aria-label={tr('Weitere Seiten')}>
      {SECTIONS.map(([id, name]) => <Link key={id} to={`/mehr/${id}`} aria-current={current?.[0] === id ? 'page' : undefined}>{name}</Link>)}
      {phone && <button type="button" onClick={signOut}>{tr('Abmelden')}</button>}
    </nav>
  )
  if (!current) return <main className="page"><h1>{tr('Mehr')}</h1>{menu}</main>
  const trip = current[0] === 'urlaube' && Number(item)
  return (
    <main className="page more">
      {phone ? !trip && <Link to="/mehr" className="back"><Chevron dir="left" />{tr('Mehr')}</Link> : menu}
      <div className="more-body">
        {!trip && <h1>{current[1]}</h1>}
        {{ urlaube: <Trips key={item} id={trip || null} />, regeln: <Rules />, kategorien: <Categories />, import: <Import />, daten: <DataPage signedOut={signOut} />, bereiche: <Spaces />, zugang: <MyAccess signOut={signOut} /> }[current[0]]}
      </div>
    </main>
  )
}

/** One block per visible space, with a heading only when there are several. */
function PerSpace({ children }: { children: (spaceId: number) => ReactNode }) {
  const { me, space } = useView()
  const shown = me.spaces.filter((s) => space === 'all' || String(s.id) === space)
  return shown.map((s) => <section key={s.id}>{me.spaces.length > 1 && <h2>{s.name}</h2>}{children(s.id)}</section>)
}

// --- rules --------------------------------------------------------------------------------

function Rules() {
  const { data: rules, error } = useApi<Rule[]>('/rules')
  const [q, setQ] = useState('')
  const [edit, setEdit] = useState<{ space: number; rule?: Rule } | null>(null)
  const [remove, setRemove] = useState<Rule | null>(null)
  const { busy, run } = useAction()
  if (!rules) return <Problem text={error} />
  return (
    <>
      <p>{tr('Regeln haben Vorrang vor allem, was Moneander selbst erkennt. Passen mehrere, gewinnt die genaueste. Am schnellsten legst du sie bei einem Umsatz mit „Immer so einordnen“ an.')}</p>
      {rules.length > 8 && <input type="search" aria-label={tr('Regeln durchsuchen')} placeholder={tr('Regeln durchsuchen')} value={q} onChange={(e) => setQ(e.target.value)} />}
      <PerSpace>
        {(spaceId) => {
          const shown = rules.filter((r) => r.space_id === spaceId && `${r.text} ${r.result}`.toLowerCase().includes(q.toLowerCase()))
          return (
            <>
              <div className="rows">
                {shown.map((r) => (
                  <div key={r.id} className={r.enabled ? '' : 'off'}>
                    <span className="grow"><span className="wrap">{r.text}</span><small>{[`→ ${r.result}`, r.used > 0 && plural(r.used, tr('Umsatz'), tr('Umsätze')), r.imported && tr('aus Actual'), !r.enabled && tr('ausgeschaltet')].filter(Boolean).join(' · ')}</small></span>
                    {simple(r) && <button type="button" className="text-button" onClick={() => setEdit({ space: spaceId, rule: r })}>{tr('Bearbeiten')}</button>}
                    <button type="button" className="text-button" disabled={busy} onClick={() => run(() => change('PATCH', `/rules/${r.id}`, { enabled: !r.enabled }))}>{r.enabled ? tr('Ausschalten') : tr('Einschalten')}</button>
                    <button type="button" className="text-button danger" onClick={() => setRemove(r)}>{tr('Löschen')}</button>
                  </div>
                ))}
              </div>
              {!shown.length && <p>{q ? tr('Keine passende Regel.') : tr('Noch keine Regeln.')}</p>}
              <Button onClick={() => setEdit({ space: spaceId })}>{tr('Regel anlegen')}</Button>
            </>
          )
        }}
      </PerSpace>
      {edit && <RuleDialog spaceId={edit.space} rule={edit.rule} onClose={() => setEdit(null)} />}
      {remove && <Confirm title={tr('Regel löschen?')} text={tr('{0} → {1}. Betroffene Umsätze werden neu eingeordnet.', remove.text, remove.result)} action={tr('Löschen')} onYes={() => change('DELETE', `/rules/${remove.id}`)} onClose={() => setRemove(null)} />}
    </>
  )
}

interface Row { what: string; value: string }
const WHATS: Record<string, [string, string, string]> = {
  payee_contains: ['payee', 'contains', tr('Empfänger enthält')],
  payee_is: ['payee', 'is', tr('Empfänger ist genau')],
  imported_payee_contains: ['imported_payee', 'contains', tr('Empfänger laut Bank enthält')],
  notes_contains: ['notes', 'contains', tr('Verwendungszweck enthält')],
  amount_is: ['amount', 'is', tr('Betrag ist genau')],
  amount_gte: ['amount', 'gte', tr('Betrag mindestens')],
  amount_lte: ['amount', 'lte', tr('Betrag höchstens')],
  account_is: ['account', 'is', tr('Konto ist')],
}
const toRow = (c: Condition): Row => ({ what: `${c.field}_${c.op}`, value: c.field === 'amount' ? euroInput(Number(c.value)) : String(c.value) })

/** Can the simple form show this rule without losing anything? */
const simple = (r: Rule) =>
  r.stage === null && r.actions.length === 1 && r.actions[0].op === 'set' && r.actions[0].field === 'category' && r.actions[0].value !== null &&
  r.conditions.every((c) => `${c.field}_${c.op}` in WHATS && !(c.options && Object.keys(c.options).length))

function RuleDialog({ spaceId, rule, onClose }: { spaceId: number; rule?: Rule; onClose: () => void }) {
  const toast = useToast()
  const { busy, run } = useAction()
  const { data: all } = useApi<Category[]>('/categories')
  const { data: accounts } = useApi<Account[]>('/accounts')
  const [rows, setRows] = useState<Row[]>(rule ? rule.conditions.map(toRow) : [{ what: 'payee_contains', value: '' }])
  const [op, setOp] = useState(rule?.conditions_op ?? 'and')
  const [category, setCategory] = useState(rule ? String(rule.actions[0].value) : '')
  const convert = (r: Row): Condition | null => {
    const [field, how] = WHATS[r.what]
    const value = field === 'amount' ? parseEuro(r.value) : field === 'account' ? Number(r.value) : r.value.trim()
    return value === undefined || value === '' || (field === 'account' && !value) ? null : { field, op: how, value }
  }
  const conditions = rows.map(convert)
  const set = (i: number, value: Partial<Row>) => setRows(rows.map((r, n) => (n === i ? { ...r, ...value } : r)))
  const save = () => run(async () => {
    const body = { conditions_op: op, conditions, actions: [{ op: 'set', field: 'category', value: Number(category) }] }
    const { changed } = rule ? await change<{ changed: number }>('PUT', `/rules/${rule.id}`, body) : await change<{ changed: number }>('POST', '/rules', { ...body, space_id: spaceId })
    toast({ text: changed ? tr('Regel gespeichert, {0} neu eingeordnet.', plural(changed, tr('Umsatz'), tr('Umsätze'))) : tr('Regel gespeichert.') })
    onClose()
  })
  return (
    <Dialog title={rule ? tr('Regel bearbeiten') : tr('Regel anlegen')} onClose={onClose}>
      <Form onSubmit={save}>
        {rows.map((r, i) => (
          <fieldset key={i}>
            <legend>{i === 0 ? tr('Wenn') : op === 'and' ? tr('und') : tr('oder')}</legend>
            <select aria-label={tr('Bedingung')} value={r.what} onChange={(e) => set(i, { what: e.target.value, value: '' })}>{Object.entries(WHATS).map(([k, [, , text]]) => <option key={k} value={k}>{text}</option>)}</select>
            {r.what === 'account_is' ? (
              <select aria-label={tr('Konto')} value={r.value} onChange={(e) => set(i, { value: e.target.value })}><option value="">{tr('Bitte wählen')}</option>{accounts?.filter((a) => a.space_id === spaceId).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>
            ) : <input aria-label={tr('Wert')} value={r.value} placeholder={r.what.startsWith('amount') ? tr('−50,00 für Ausgaben') : ''} onChange={(e) => set(i, { value: e.target.value })} />}
            {rows.length > 1 && <button type="button" className="text-button" onClick={() => setRows(rows.filter((_, n) => n !== i))}>{tr('Entfernen')}</button>}
          </fieldset>
        ))}
        <button type="button" className="text-button" onClick={() => setRows([...rows, { what: 'notes_contains', value: '' }])}>{tr('Weitere Bedingung')}</button>
        {rows.length > 1 && <Field label={tr('Es müssen zutreffen')}>{(id) => <select id={id} value={op} onChange={(e) => setOp(e.target.value as 'and' | 'or')}><option value="and">{tr('alle Bedingungen')}</option><option value="or">{tr('mindestens eine')}</option></select>}</Field>}
        <Field label={tr('Dann ist es')}>{(id) => <select id={id} value={category} onChange={(e) => setCategory(e.target.value)}><option value="">{tr('Kategorie wählen')}</option><CategoryOptions categories={(all ?? []).filter((c) => c.space_id === spaceId)} amount={-1} chosen={Number(category)} /></select>}</Field>
        <Button look="main" type="submit" disabled={busy || !category || conditions.includes(null)}>{tr('Speichern')}</Button>
      </Form>
    </Dialog>
  )
}

// --- categories ---------------------------------------------------------------------------

function Categories() {
  const { data: all, error } = useApi<Category[]>('/categories')
  const [edit, setEdit] = useState<{ space: number; category?: Category } | null>(null)
  if (!all) return <Problem text={error} />
  return (
    <>
      <PerSpace>
        {(spaceId) => (
          <>
            <Tidy spaceId={spaceId} all={all} />
            {(['expense', 'income', 'saving'] as Side[]).map((kind) => (
              <div key={kind}>
                <h3>{sides[kind]}</h3>
                <div className="tiles">
                  {all.filter((c) => c.space_id === spaceId && c.kind === kind).map((c) => (
                    <button key={c.id} type="button" className={c.hidden ? 'off' : ''} onClick={() => setEdit({ space: spaceId, category: c })}>{c.name}<small>{c.month_limit !== null && tr('Limit {0} ·', eur(c.month_limit, true)) + ' '}{c.hidden ? tr('ausgeblendet') : c.used ? plural(c.used, tr('Umsatz'), tr('Umsätze')) : tr('nicht benutzt')}</small></button>
                  ))}
                </div>
              </div>
            ))}
            <Button onClick={() => setEdit({ space: spaceId })}>{tr('Kategorie anlegen')}</Button>
          </>
        )}
      </PerSpace>
      {edit && <CategoryDialog spaceId={edit.space} category={edit.category} all={all} onClose={() => setEdit(null)} />}
    </>
  )
}

const limitText = (cents: number | null | undefined) => (cents ? euroInput(cents) : '')
/** null = no limit, undefined = not an amount */
function parseLimit(text: string): number | null | undefined {
  if (!text.trim()) return null
  const cents = parseEuro(text)
  return cents && cents > 0 ? cents : undefined
}
const LimitField = ({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) => (
  <Field label={label} hint={tr('Die Übersicht zeigt dann, wie viel davon noch übrig ist.')}>{(id) => <input id={id} inputMode="decimal" placeholder={tr('Kein Limit')} value={value} onChange={(e) => onChange(e.target.value)} />}</Field>
)

/** Categories that mean the same, usually one from an import beside one that was there before. */
function Tidy({ spaceId, all }: { spaceId: number; all: Category[] }) {
  const { data } = useApi<Alike>(`/categories/tidy?space=${spaceId}`)
  const { busy, run } = useAction()
  const [merging, setMerging] = useState<Category[] | null>(null)
  const pairs = (data?.pairs ?? []).map((p) => ({ ...p, both: [p.keep, p.drop].flatMap((id) => all.find((c) => c.id === id) ?? []) })).filter((p) => p.both.length === 2)
  if (!pairs.length) return null
  return (
    <div className="box warn attention">
      {pairs.map(({ keep, drop, reason, both }) => (
        <div key={`${keep} ${drop}`}>
          <strong>{tr('„{0}“ und „{1}“', both[0].name, both[1].name)}</strong>
          <p>{reason}</p>
          <div className="actions">
            <Button disabled={busy} onClick={() => setMerging(both)}>{tr('Zusammenlegen')}</Button>
            <button type="button" className="text-button" disabled={busy} onClick={() => run(() => change('POST', '/categories/apart', { a: keep, b: drop }))}>{tr('Sind verschieden')}</button>
          </div>
        </div>
      ))}
      {merging && <MergeDialog both={merging} onClose={() => setMerging(null)} />}
    </div>
  )
}

function MergeDialog({ both, onClose }: { both: Category[]; onClose: () => void }) {
  const [keep, setKeep] = useState(both[0].id)
  const drop = both.find((c) => c.id !== keep)!
  return (
    <Confirm title={tr('Kategorien zusammenlegen')} text={tr('Umsätze, Regeln und Limit ziehen mit um. Das lässt sich nicht rückgängig machen.')} action={tr('Zusammenlegen')} onClose={onClose}
      onYes={() => change('DELETE', `/categories/${drop.id}?move_to=${keep}`)}>
      <Field label={tr('Name danach')}>{(id) => (
        <select id={id} value={keep} onChange={(e) => setKeep(Number(e.target.value))}>{both.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
      )}</Field>
    </Confirm>
  )
}

function CategoryDialog({ spaceId, category, all, onClose }: { spaceId: number; category?: Category; all: Category[]; onClose: () => void }) {
  const { busy, run } = useAction()
  const [name, setName] = useState(category?.name ?? '')
  const [kind, setKind] = useState<Side>(category?.kind ?? 'expense')
  const [hidden, setHidden] = useState(!!category?.hidden)
  const [limit, setLimit] = useState(limitText(category?.month_limit))
  const [removing, setRemoving] = useState(false)
  const [target, setTarget] = useState('')
  if (removing && category) {
    return (
      <Confirm title={tr('„{0}“ löschen?', category.name)} text={category.used ? tr('Wohin sollen die Umsätze und Regeln dieser Kategorie?') : tr('Die Kategorie wird nicht benutzt.')} action={tr('Löschen')} onClose={onClose}
        onYes={() => change('DELETE', `/categories/${category.id}${target ? `?move_to=${target}` : ''}`)}>
        {category.used > 0 && (
          <Field label={tr('Verschieben nach')}>{(id) => (
            <select id={id} value={target} onChange={(e) => setTarget(e.target.value)}><option value="">{tr('Nirgends, ich prüfe sie neu')}</option>
              {all.filter((c) => c.space_id === spaceId && c.kind === category.kind && c.id !== category.id).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
          )}</Field>
        )}
      </Confirm>
    )
  }
  const body = { name: name.trim(), kind, hidden }
  return (
    <Dialog title={category ? tr('Kategorie bearbeiten') : tr('Kategorie anlegen')} onClose={onClose}>
      <Form onSubmit={() => run(async () => {
        const id = category ? category.id : (await api<{ id: number }>('POST', '/categories', { ...body, space_id: spaceId })).id
        if (category) await api('PUT', `/categories/${id}`, body)
        if (kind === 'expense') await api('PUT', '/limits', { space_id: spaceId, category_id: id, amount: parseLimit(limit) })
        refresh()
        onClose()
      })}>
        <Field label={tr('Name')}>{(id) => <input id={id} value={name} onChange={(e) => setName(e.target.value)} />}</Field>
        <Field label={tr('Zählt als')}>{(id) => <select id={id} value={kind} onChange={(e) => setKind(e.target.value as Side)}>{Object.entries(sides).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>}</Field>
        {kind === 'expense' && <LimitField label={tr('Limit im Monat (freiwillig)')} value={limit} onChange={setLimit} />}
        {category && <Check label={tr('Nicht mehr zur Auswahl anbieten')} checked={hidden} onChange={setHidden} />}
        <div className="actions">
          <Button look="main" type="submit" disabled={busy || !name.trim() || parseLimit(limit) === undefined}>{tr('Speichern')}</Button>
          {category && <button type="button" className="text-button danger" onClick={() => setRemoving(true)}>{tr('Löschen')}</button>}
        </div>
      </Form>
    </Dialog>
  )
}

// --- spaces and people --------------------------------------------------------------------

interface Person { id: number; username: string; is_admin: number }

interface SpaceEdit { id?: number; name: string; members: number[]; limit?: number | null }

function Spaces() {
  const { me } = useView()
  const { data: people } = useApi<Person[]>('/users')
  const [edit, setEdit] = useState<SpaceEdit | null>(null)
  const [person, setPerson] = useState<Person | 'new' | null>(null)
  return (
    <>
      <p>{tr('Jeder Bereich hat eigene Konten, Kategorien und Regeln. Wer nicht dazugehört, sieht nichts davon.')}</p>
      <div className="rows">
        {me.spaces.map((s) => (
          <div key={s.id}>
            <span className="grow">{s.name}<small>{s.members.map((m) => (m.id === me.id ? tr('du') : m.username)).join(', ')}</small></span>
            <button type="button" className="text-button" onClick={() => setEdit({ id: s.id, name: s.name, members: s.members.map((m) => m.id), limit: s.month_limit })}>{tr('Bearbeiten')}</button>
          </div>
        ))}
      </div>
      <Button onClick={() => setEdit({ name: tr('Family'), members: [me.id] })}>{tr('Bereich anlegen')}</Button>
      <h2>{tr('Personen')}</h2>
      <div className="rows">
        {people?.map((p) => (
          <div key={p.id}>
            <span className="grow">{p.username}{p.is_admin ? <small>{tr('verwaltet Moneander')}</small> : null}</span>
            {me.is_admin && p.id !== me.id && <button type="button" className="text-button" onClick={() => setPerson(p)}>{tr('Verwalten')}</button>}
          </div>
        ))}
      </div>
      {me.is_admin ? <Button onClick={() => setPerson('new')}>{tr('Person anlegen')}</Button> : <p className="hint">{tr('Neue Personen legt an, wer Moneander verwaltet.')}</p>}
      {edit && <SpaceDialog start={edit} people={people ?? []} onClose={() => setEdit(null)} />}
      {person && <PersonDialog person={person === 'new' ? null : person} onClose={() => setPerson(null)} />}
    </>
  )
}

function SpaceDialog({ start, people, onClose }: { start: SpaceEdit; people: Person[]; onClose: () => void }) {
  const { me } = useView()
  const { busy, run } = useAction()
  const [name, setName] = useState(start.name)
  const [members, setMembers] = useState(start.members)
  const [limit, setLimit] = useState(limitText(start.limit))
  const others = people.filter((p) => p.id !== me.id)
  const save = () => run(async () => {
    const body = { name: name.trim(), members }
    const id = start.id ?? (await api<{ id: number }>('POST', '/spaces', body)).id
    if (start.id) await api('PUT', `/spaces/${id}`, body)
    await api('PUT', '/limits', { space_id: id, amount: parseLimit(limit) })
    refresh()
    onClose()
  })
  return (
    <Dialog title={start.id ? tr('Bereich bearbeiten') : tr('Bereich anlegen')} onClose={onClose}>
      <Form onSubmit={save}>
        <Field label={tr('Name')}>{(id) => <input id={id} value={name} onChange={(e) => setName(e.target.value)} />}</Field>
        {others.length ? (
          <fieldset><legend>{tr('Wer darf ihn sehen und bearbeiten?')}</legend>
            {others.map((p) => <Check key={p.id} label={p.username} checked={members.includes(p.id)} onChange={(on) => setMembers(on ? [...members, p.id] : members.filter((m) => m !== p.id))} />)}
          </fieldset>
        ) : <p className="hint">{tr('Um ihn zu teilen, lege zuerst eine weitere Person an.')}</p>}
        <LimitField label={tr('Limit für alle Ausgaben im Monat (freiwillig)')} value={limit} onChange={setLimit} />
        <div className="actions">
          <Button look="main" type="submit" disabled={busy || !name.trim() || parseLimit(limit) === undefined}>{tr('Speichern')}</Button>
          {start.id && <button type="button" className="text-button danger" disabled={busy} onClick={() => run(async () => { await change('DELETE', `/spaces/${start.id}`); onClose() })}>{tr('Löschen')}</button>}
        </div>
      </Form>
    </Dialog>
  )
}

function PersonDialog({ person, onClose }: { person: Person | null; onClose: () => void }) {
  const { busy, run } = useAction()
  const toast = useToast()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [removing, setRemoving] = useState(false)
  if (removing && person) return <Confirm title={tr('{0} löschen?', person.username)} text={tr('Auch der private Bereich mit allen Konten und Umsätzen wird gelöscht. Gemeinsame Bereiche bleiben.')} action={tr('Endgültig löschen')} onYes={() => change('DELETE', `/users/${person.id}`)} onClose={onClose} />
  const save = () => run(async () => {
    await (person ? change('POST', `/users/${person.id}/password`, { password }) : change('POST', '/users', { username, password }))
    toast({ text: person ? tr('Passwort geändert.') : tr('{0} kann sich jetzt anmelden.', username) })
    onClose()
  })
  return (
    <Dialog title={person?.username ?? tr('Person anlegen')} onClose={onClose}>
      <Form onSubmit={save}>
        {!person && <Field label={tr('Name')}>{(id) => <input id={id} autoComplete="off" value={username} onChange={(e) => setUsername(e.target.value)} />}</Field>}
        <Field label={person ? tr('Neues Passwort') : tr('Passwort')} hint={tr('Mindestens 10 Zeichen. Die Person kann es selbst ändern.')}>{(id) => <input id={id} type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} />}</Field>
        <div className="actions">
          <Button look="main" type="submit" disabled={busy || password.length < 10 || (!person && !username.trim())}>{tr('Speichern')}</Button>
          {person && <button type="button" className="text-button danger" onClick={() => setRemoving(true)}>{tr('Person löschen')}</button>}
        </div>
      </Form>
    </Dialog>
  )
}

function MyAccess({ signOut }: { signOut: () => void }) {
  const { me } = useView()
  const { data: status } = useApi<Status>('/status')
  const toast = useToast()
  const { busy, run } = useAction()
  const [old, setOld] = useState('')
  const [fresh, setFresh] = useState('')
  return (
    <>
      <p>{tr('Angemeldet als {0}.', me.username)}</p>
      <div className="pair"><LanguageField /><ThemeField /></div>
      {me.has_password && status?.password_login && <Form onSubmit={() => run(async () => { await api('POST', '/password', { old, new: fresh }); setOld(''); setFresh(''); toast({ text: tr('Passwort geändert. Andere Geräte sind jetzt abgemeldet.') }) })}>
        <Field label={tr('Altes Passwort')}>{(id) => <input id={id} type="password" autoComplete="current-password" value={old} onChange={(e) => setOld(e.target.value)} />}</Field>
        <Field label={tr('Neues Passwort')} hint={tr('Mindestens 10 Zeichen.')}>{(id) => <input id={id} type="password" autoComplete="new-password" value={fresh} onChange={(e) => setFresh(e.target.value)} />}</Field>
        <div className="actions">
          <Button look="main" type="submit" disabled={busy || !old || fresh.length < 10}>{tr('Passwort ändern')}</Button>
        </div>
      </Form>}
      {status?.oidc && (
        <section>
          <h2>{status.oidc}</h2>
          <p>{me.oidc_linked ? tr('Du kannst dich mit {0} anmelden.', status.oidc) : tr('Verknüpfe dein Konto, um dich künftig mit {0} anzumelden.', status.oidc)}</p>
          {!me.oidc_linked ? <Button look="main" disabled={busy} onClick={() => run(() => toProvider(true))}>{tr('Mit {0} verknüpfen', status.oidc)}</Button>
            : me.has_password && status.password_login && <Button disabled={busy} onClick={() => run(() => change('DELETE', '/oidc/link'))}>{tr('Verknüpfung lösen')}</Button>}
        </section>
      )}
      <Button onClick={signOut}>{tr('Abmelden')}</Button>
      <p className="hint">{tr('Moneander {0} ist freie Software unter der AGPL-3.0.', status?.version)}{' '}<a href="https://github.com/RainerZufall00/Moneander" target="_blank" rel="noreferrer">{tr('Quellcode ansehen')}</a>, <a href="https://github.com/RainerZufall00/Moneander/releases" target="_blank" rel="noreferrer">{tr('Neue Versionen')}</a></p>
    </>
  )
}
