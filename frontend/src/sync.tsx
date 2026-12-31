import { useEffect, useState } from 'react'
import { api, refresh, type Job, type Prompt } from './api'
import { plural } from './format'
import { tr } from './i18n'
import { type Home, useHomes, WhoSees } from './people'
import { Button, Dialog, Field, Form, Problem } from './ui'
import { useView } from './view'

/** Follows a running bank fetch. */
export function useJob(start: () => Promise<Job>) {
  const [job, setJob] = useState<Job | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let stop = false
    let timer: ReturnType<typeof setTimeout>
    let misses = 0
    const follow = (next: Job) => {
      if (stop) return
      setJob(next)
      if (next.state === 'done' || next.state === 'error') return refresh()
      timer = setTimeout(poll, 700, next.id)
    }
    const poll = (id: string) =>
      api<Job>('GET', `/jobs/${id}`).then(
        (next) => { misses = 0; follow(next) },
        (e) => {
          if (stop) return
          // A phone that switches to the bank's app and back loses the network for a moment.
          if (e.status === 0 && ++misses < 20) timer = setTimeout(poll, 1500, id)
          else setError(e.message)
        },
      )
    start().then(follow, (e) => !stop && setError(e.message))
    return () => {
      stop = true
      clearTimeout(timer)
    }
    // Only once per fetch.
    // eslint-disable-next-line
  }, [])

  const failed = !!error || job?.state === 'error'
  const over = failed || job?.state === 'done'
  const cancel = () => {
    if (job && !over) api('POST', `/jobs/${job.id}/cancel`).catch(() => {})
    refresh()
  }
  return { job, error, setError, failed, over, cancel }
}

export function SyncDialog({ start, onClose }: { start: () => Promise<Job>; onClose: () => void }) {
  const state = useJob(start)
  const { over, failed } = state
  const close = () => { state.cancel(); onClose() }
  return (
    <Dialog title={failed ? tr('Abruf nicht möglich') : over ? tr('Abruf fertig') : tr('Konto abrufen')} onClose={close}>
      <JobSteps state={state} />
      <div className="actions">
        <Button look={over ? 'main' : 'plain'} onClick={close}>{over ? tr('Schließen') : tr('Abbrechen')}</Button>
      </div>
    </Dialog>
  )
}

/** Puts the bank's questions to the user and says how it went. */
export function JobSteps({ state: { job, error, setError, failed } }: { state: ReturnType<typeof useJob> }) {
  const { new: added = 0, unsure = 0, depots = 0, accounts = [] } = job?.result ?? {}
  return (
    <>
      {failed ? (
        <Problem text={error || job!.message} />
      ) : job?.state === 'done' ? (
        <p>
          {added ? `${plural(added, tr('neuer Umsatz'), tr('neue Umsätze'))}.` : depots && depots === accounts.length ? tr('Dein Depot ist aktuell.') : tr('Es gibt nichts Neues.')}
          {unsure > 0 && ' ' + tr('{0} doppelt, bitte prüfe das.', plural(unsure, tr('Umsatz ist möglicherweise'), tr('Umsätze sind möglicherweise')))}
        </p>
      ) : job?.prompt ? (
        <Question key={job.prompt.id} prompt={job.prompt} answer={(value) =>
          api('POST', `/jobs/${job.id}/answer`, { prompt_id: job.prompt!.id, value }).catch((e) => setError(e.message))} />
      ) : (
        <p className="waiting" role="status">{job?.message ?? tr('Abruf startet')} …</p>
      )}
      {job?.notes.map((n) => <p key={n} className="hint">{n}</p>)}
    </>
  )
}

function Question({ prompt, answer }: { prompt: Prompt; answer: (value: unknown) => void }) {
  const [text, setText] = useState('')
  const [sent, setSent] = useState(false)
  const send = (value: unknown) => {
    setSent(true)
    answer(value)
  }
  if (sent) return <p className="waiting" role="status">{tr('Einen Moment …')}</p>
  switch (prompt.kind) {
    case 'approve':
      return (
        <div className="approve" role="status">
          <svg aria-hidden="true" width="44" height="72" viewBox="0 0 44 72" fill="none" stroke="currentColor" strokeWidth="3"><rect x="2" y="2" width="40" height="68" rx="8" /><path d="m13 37 7 7 12-15" /></svg>
          <div>
            <p>{prompt.text}</p>
            <p className="hint">{tr('Sobald du bestätigt hast, geht es hier von selbst weiter.')}</p>
          </div>
        </div>
      )
    case 'choose':
      return (
        <>
          <p>{prompt.text}</p>
          <div className="stack">
            {prompt.options!.map((o) => <Button key={o.value} look="main" onClick={() => send(o.value)}>{o.label}</Button>)}
          </div>
        </>
      )
    case 'accounts':
      return <ChooseAccounts prompt={prompt} send={send} />
    default:
      return (
        <Form onSubmit={() => text && send(text)}>
          <p>{prompt.text}</p>
          {prompt.image && <img className="tan-image" src={prompt.image} alt={tr('Grafik zum Scannen mit der TAN-App')} />}
          <Field label={{ pin: 'PIN', tan: tr('TAN oder Code'), text: tr('Nummer') }[prompt.kind]}>
            {(id) => <input id={id} autoFocus autoComplete="off" type={prompt.kind === 'pin' ? 'password' : 'text'}
              inputMode={prompt.kind === 'pin' ? undefined : 'numeric'} value={text} onChange={(e) => setText(e.target.value)} />}
          </Field>
          <Button look="main" type="submit" disabled={!text}>{tr('Weiter')}</Button>
        </Form>
      )
  }
}

function ChooseAccounts({ prompt, send }: { prompt: Prompt; send: (v: unknown) => void }) {
  const homes = useHomes()
  const [target, setTarget] = useState<Record<string, string>>(() =>
    Object.fromEntries(prompt.accounts!.map((a) => [a.external_id, { ask: '', link: `link:${a.match}`, create: 'new', skip: 'skip' }[a.suggestion]])))
  const [names, setNames] = useState<Record<string, string>>({})
  const [places, setPlaces] = useState<Record<string, Home>>({})
  const submit = () =>
    send(Object.fromEntries(prompt.accounts!.map((a) => {
      const [action, id] = target[a.external_id].split(':')
      if (action === 'link') return [a.external_id, { action, account_id: Number(id) }]
      if (action === 'new') return [a.external_id, { action: 'create', ...homes.body(places[a.external_id] ?? homes.start()), name: names[a.external_id] || a.name }]
      return [a.external_id, { action: 'skip' }]
    })))
  return (
    <Form onSubmit={submit}>
      <p>{prompt.text}</p>
      {prompt.accounts!.map((a) => (
        <fieldset key={a.external_id} className="card">
          <legend>{a.name}{a.iban && <span className="muted"> …{a.iban.slice(-4)}</span>}</legend>
          <select required aria-label={tr('Ziel für {0}', a.name)} value={target[a.external_id]} onChange={(e) => setTarget({ ...target, [a.external_id]: e.target.value })}>
            {a.suggestion === 'ask' && <option value="" disabled>{tr('Bitte wählen')}</option>}
            <option value="new">{tr('Als neues Konto übernehmen')}</option>
            <KnownAccounts existing={prompt.existing!} />
            <option value="skip">{tr('Nicht übernehmen')}</option>
          </select>
          {a.suggestion === 'ask' && <p className="hint">{tr('Hast du dieses Konto schon importiert, zum Beispiel aus Actual? Dann wähle es hier aus. Als neues Konto wären die Umsätze doppelt.')}</p>}
          {a.suggestion === 'skip' && <p className="hint">{tr('Dieses Konto rufst du schon über „{0}“ ab.', prompt.existing!.find((e) => e.id === a.match)?.source)}</p>}
          {target[a.external_id] === 'new' && (
            <>
              <Field label={tr('Name')}>{(id) => <input id={id} aria-label={tr('Name für {0}', a.name)} value={names[a.external_id] ?? a.name} onChange={(e) => setNames({ ...names, [a.external_id]: e.target.value })} />}</Field>
              <WhoSees busy homes={homes} home={places[a.external_id] ?? homes.start()} onChange={(h) => setPlaces({ ...places, [a.external_id]: h })} />
            </>
          )}
        </fieldset>
      ))}
      <Button look="main" type="submit">{tr('Übernehmen')}</Button>
    </Form>
  )
}

const KnownAccounts = ({ existing }: { existing: { id: number; name: string; space: string; source?: string | null }[] }) =>
  existing.map((e) => <option key={e.id} value={`link:${e.id}`}>{tr('Zu „{0}“ ({1}{2})', e.name, e.space, e.source && tr(', bisher über {0}', e.source))}</option>)

export function TargetSelect({ label, value, existing, onChange }: {
  label: string; value: string; existing: { id: number; name: string; space: string }[]; onChange: (v: string) => void
}) {
  const { me } = useView()
  return (
    <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
      {me.spaces.map((s) => <option key={s.id} value={`new:${s.id}`}>{tr('Neues Konto in „{0}“', s.name)}</option>)}
      <KnownAccounts existing={existing} />
      <option value="skip:">{tr('Nicht übernehmen')}</option>
    </select>
  )
}
