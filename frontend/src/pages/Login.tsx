import { useState } from 'react'
import { api, type Status } from '../api'
import { tr } from '../i18n'
import { LanguageField, Restore } from '../backup'
import { Button, Field, Form, Problem } from '../ui'

/** Sends the browser to the identity provider; it comes back to /api/oidc/callback. */
export async function toProvider(link: boolean) {
  const { url } = await api<{ url: string }>('POST', '/oidc/start', { link })
  location.assign(url)
}

/** What went wrong at the identity provider arrives in the address. */
function takeProblem(): string {
  const text = new URLSearchParams(location.search).get('anmeldung') ?? ''
  if (text) history.replaceState(null, '', '/')
  return text
}

export function Login({ first, status, done, restored }: { first: boolean; status: Status; done: () => void; restored: () => void }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState(takeProblem)
  const [busy, setBusy] = useState(false)
  const submit = async () => {
    setBusy(true)
    setError('')
    try {
      await api('POST', first ? '/setup' : '/login', { username, password })
      done()
    } catch (e) {
      setError((e as Error).message)
    }
    setBusy(false)
  }
  const provider = async () => {
    setBusy(true)
    setError('')
    await toProvider(false).catch((e) => setError(e.message))
    setBusy(false)
  }
  const withPassword = first || status.password_login
  const withProvider = status.oidc && (!first || status.oidc_create)
  return (
    <main className="login">
      <div className="login-card">
        <strong className="brand"><img src="/logo.svg" alt="" />Moneander</strong>
        <h1>{first ? tr('Willkommen') : tr('Anmelden')}</h1>
        {first && <p>{tr('Lege dein Konto für Moneander an. Deine Daten bleiben auf diesem Server.')}</p>}
        {withPassword && <Form onSubmit={submit}>
          <Field label={tr('Name')}>{(id) => <input id={id} autoComplete="username" autoFocus value={username} onChange={(e) => setUsername(e.target.value)} />}</Field>
          <Field label={tr('Passwort')} hint={first ? tr('Mindestens 10 Zeichen. Es lässt sich nicht per E-Mail zurücksetzen.') : undefined}>
            {(id) => <input id={id} type="password" autoComplete={first ? 'new-password' : 'current-password'} value={password} onChange={(e) => setPassword(e.target.value)} />}
          </Field>
          <Button look="accent" type="submit" disabled={busy || !username || !password}>{first ? tr('Loslegen') : tr('Anmelden')}</Button>
        </Form>}
        <Problem text={error} />
        {first && <details><summary>{tr('Aus einer Sicherung wiederherstellen')}</summary><Restore ask={false} done={restored} /></details>}
        {withProvider && <Button look={withPassword ? 'plain' : 'accent'} disabled={busy} onClick={provider}>{tr('Mit {0} anmelden', status.oidc)}</Button>}
        <LanguageField />
      </div>
    </main>
  )
}
