import { useState } from 'react'
import { api, download } from './api'
import { lang, setLang, tr } from './i18n'
import { Button, Confirm, Field, Form, useAction, useToast } from './ui'
import { useView } from './view'

const SHORTEST = 10

export function DataPage({ signedOut }: { signedOut: () => void }) {
  const { me, space } = useView()
  const shown = me.spaces.filter((s) => space === 'all' || String(s.id) === space).map((s) => s.name).join(', ')
  return (
    <>
      <section>
        <h2>{tr('Export')}</h2>
        <p>{tr('Deine Umsätze als offene Dateien, zum Auswerten oder für andere Programme. Die JSON-Datei enthält auch Konten, Kategorien, Regeln, Urlaube, Tags und Depots.')}</p>
        <div className="actions">
          <a className="button plain" href={`/api/export/transactions.csv?space=${space}&lang=${lang}`} download>{tr('Umsätze als CSV')}</a>
          <a className="button plain" href={`/api/export/transactions.csv?space=${space}&style=excel&lang=${lang}`} download>{tr('CSV für deutsches Excel')}</a>
          <a className="button plain" href={`/api/export/all.json?space=${space}&lang=${lang}`} download>{tr('Alles als JSON')}</a>
        </div>
        <p className="hint">{tr('Enthalten: {0}. Die Dateien sind nicht verschlüsselt.', shown)}</p>
      </section>
      {me.is_admin ? <><Backup /><section><h2>{tr('Wiederherstellen')}</h2><Restore ask done={signedOut} /></section></>
        : <p className="hint">{tr('Vollständige Sicherungen macht, wer BankGuru verwaltet.')}</p>}
    </>
  )
}

function Backup() {
  const toast = useToast()
  const { busy, run } = useAction()
  const [password, setPassword] = useState('')
  const [again, setAgain] = useState('')
  const save = () => run(async () => {
    await download('/backup', { password })
    setPassword('')
    setAgain('')
    toast({ text: tr('Sicherung erstellt. Bewahre sie nicht nur auf diesem Server auf.') })
  })
  return (
    <section>
      <h2>{tr('Sicherung')}</h2>
      <p>{tr('Eine verschlüsselte Datei mit allem: den Daten aller Personen, den Einstellungen und den gespeicherten Bankzugängen. Damit ziehst du auch auf einen neuen Server um.')}</p>
      <Form onSubmit={save}>
        <Field label={tr('Passwort für die Sicherung')} hint={tr('Mindestens 10 Zeichen. Ohne dieses Passwort lässt sich die Datei nicht mehr öffnen.')}>
          {(id) => <input id={id} type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} />}
        </Field>
        <Field label={tr('Passwort wiederholen')} hint={again && password !== again ? tr('Die beiden Passwörter sind verschieden.') : undefined}>
          {(id) => <input id={id} type="password" autoComplete="new-password" value={again} onChange={(e) => setAgain(e.target.value)} />}
        </Field>
        <Button look="main" type="submit" disabled={busy || password.length < SHORTEST || password !== again}>{busy ? tr('Einen Moment …') : tr('Sicherung herunterladen')}</Button>
      </Form>
    </section>
  )
}

/** ask: there is something that would be replaced. */
export function Restore({ ask, done }: { ask: boolean; done: () => void }) {
  const toast = useToast()
  const { busy, run } = useAction()
  const [file, setFile] = useState<File | null>(null)
  const [password, setPassword] = useState('')
  const [sure, setSure] = useState(false)
  const send = async () => {
    const body = new FormData()
    body.append('file', file!)
    body.append('password', password)
    await api('POST', '/backup/restore', body)
    toast({ text: tr('Alles ist wiederhergestellt. Bitte melde dich an.') })
    done()
  }
  return (
    <>
      <Form onSubmit={() => (ask ? setSure(true) : run(send))}>
        <Field label={tr('Datei der Sicherung')}>{(id) => <input id={id} type="file" accept=".backup" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />}</Field>
        <Field label={tr('Passwort der Sicherung')}>{(id) => <input id={id} type="password" autoComplete="off" value={password} onChange={(e) => setPassword(e.target.value)} />}</Field>
        <Button type="submit" disabled={busy || !file || !password}>{busy ? tr('Einen Moment …') : tr('Wiederherstellen')}</Button>
      </Form>
      {sure && <Confirm title={tr('Alles ersetzen?')} action={tr('Ersetzen')} onYes={send} onClose={() => setSure(false)}
        text={tr('Der Stand der Sicherung ersetzt alles auf diesem Server, auch die Daten der anderen Personen. Danach müssen sich alle neu anmelden.')} />}
    </>
  )
}

export const LanguageField = () => (
  <Field label="Sprache / Language">
    {(id) => <select id={id} value={lang} onChange={(e) => setLang(e.target.value as 'de' | 'en')}><option value="de">Deutsch</option><option value="en">English</option></select>}
  </Field>
)
