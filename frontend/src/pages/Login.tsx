import { useState } from 'react'
import { api } from '../api'
import { Button, Field, Form, Problem } from '../ui'

export function Login({ first, done }: { first: boolean; done: () => void }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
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
  return (
    <main className="login">
      <div className="login-card">
        <strong className="brand">BankGuru</strong>
        <h1>{first ? 'Willkommen' : 'Anmelden'}</h1>
        {first && <p>Lege dein Konto für BankGuru an. Deine Daten bleiben auf diesem Server.</p>}
        <Form onSubmit={submit}>
          <Field label="Name">{(id) => <input id={id} autoComplete="username" autoFocus value={username} onChange={(e) => setUsername(e.target.value)} />}</Field>
          <Field label="Passwort" hint={first ? 'Mindestens 10 Zeichen. Es lässt sich nicht per E-Mail zurücksetzen.' : undefined}>
            {(id) => <input id={id} type="password" autoComplete={first ? 'new-password' : 'current-password'} value={password} onChange={(e) => setPassword(e.target.value)} />}
          </Field>
          <Problem text={error} />
          <Button look="accent" type="submit" disabled={busy || !username || !password}>{first ? 'Loslegen' : 'Anmelden'}</Button>
        </Form>
      </div>
    </main>
  )
}
