import { useState } from 'react'
import { api, type AutoBackup, change, download, useApi } from './api'
import { megabytes, moment, plural } from './format'
import { lang, setLang, tr } from './i18n'
import { Button, Confirm, Dialog, Field, Form, Problem, useAction, useToast } from './ui'
import { setTheme, theme, type Theme } from './theme'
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
      {me.is_admin ? <><Backup /><Automatic /><section><h2>{tr('Wiederherstellen')}</h2><Restore ask done={signedOut} /></section></>
        : <p className="hint">{tr('Vollständige Sicherungen macht, wer Moneander verwaltet.')}</p>}
    </>
  )
}

/** Tells its password once both fields agree, null while they do not, '' while they are empty. */
function NewPassword({ label, hint, onChange }: { label: string; hint: string; onChange: (password: string | null) => void }) {
  const [password, setPassword] = useState('')
  const [again, setAgain] = useState('')
  const set = (one: string, two: string) => {
    setPassword(one)
    setAgain(two)
    onChange(one === two && (one.length >= SHORTEST || !one) ? one : null)
  }
  return (
    <>
      <Field label={label} hint={hint}>
        {(id) => <input id={id} type="password" autoComplete="new-password" value={password} onChange={(e) => set(e.target.value, again)} />}
      </Field>
      <Field label={tr('Passwort wiederholen')} hint={again && password !== again ? tr('Die beiden Passwörter sind verschieden.') : undefined}>
        {(id) => <input id={id} type="password" autoComplete="new-password" value={again} onChange={(e) => set(password, e.target.value)} />}
      </Field>
    </>
  )
}

function Backup() {
  const toast = useToast()
  const { busy, run } = useAction()
  const [password, setPassword] = useState<string | null>('')
  const [made, setMade] = useState(0)
  const save = () => run(async () => {
    await download('/backup', { password })
    setPassword('')
    setMade(made + 1)
    toast({ text: tr('Sicherung erstellt. Bewahre sie nicht nur auf diesem Server auf.') })
  })
  return (
    <section>
      <h2>{tr('Sicherung')}</h2>
      <p>{tr('Eine verschlüsselte Datei mit allem: den Daten aller Personen, den Einstellungen und den gespeicherten Bankzugängen. Damit ziehst du auch auf einen neuen Server um.')}</p>
      <Form onSubmit={save}>
        <NewPassword key={made} label={tr('Passwort für die Sicherung')} hint={tr('Mindestens 10 Zeichen. Ohne dieses Passwort lässt sich die Datei nicht mehr öffnen.')} onChange={setPassword} />
        <Button look="main" type="submit" disabled={busy || !password}>{busy ? tr('Einen Moment …') : tr('Sicherung herunterladen')}</Button>
      </Form>
    </section>
  )
}

function Automatic() {
  const { data, error } = useApi<AutoBackup>('/backup/auto')
  const [edit, setEdit] = useState(false)
  const [off, setOff] = useState(false)
  if (!data) return <Problem text={error} />
  const kept = plural(data.keep, tr('Sicherung'), tr('Sicherungen'))
  return (
    <section>
      <h2>{tr('Automatische Sicherung')}</h2>
      {data.failed && <Problem text={tr('Letzter Versuch {0}: {1} Moneander versucht es jede Stunde wieder.', moment(data.failed.at), data.failed.text)} />}
      {data.on ? (
        <p>{data.every === 1 ? tr('Moneander sichert jede Nacht. Es bleiben höchstens {0}.', kept) : tr('Moneander sichert einmal pro Woche. Es bleiben höchstens {0}.', kept)}{!data.failed && data.next && ' ' + tr('Das nächste Mal: {0}.', moment(data.next))}</p>
      ) : <p>{tr('Moneander kann nachts von selbst sichern und alte Sicherungen wieder löschen. Die Dateien sind mit deinem Passwort verschlüsselt.')}</p>}
      {data.files.length > 0 && (
        <>
          <div className="rows">
            {data.files.map((f) => (
              <div key={f.name}><span className="grow">{moment(f.at)}<small>{megabytes(f.size)}</small></span><a href={`/api/backup/files/${f.name}`} download aria-label={tr('Sicherung vom {0} herunterladen', moment(f.at))}>{tr('Herunterladen')}</a></div>
            ))}
          </div>
          <p className="hint">{tr('Die Dateien liegen auf dem Server im Ordner {0}. Kopiere sie regelmäßig auf ein anderes Gerät, sonst gehen sie bei einem Defekt mit verloren.', data.folder)}</p>
        </>
      )}
      <div className="actions">
        <Button look={data.on ? 'plain' : 'main'} onClick={() => setEdit(true)}>{data.on ? tr('Ändern') : tr('Einrichten')}</Button>
        {data.on && <Button onClick={() => setOff(true)}>{tr('Ausschalten')}</Button>}
      </div>
      {edit && <AutomaticDialog now={data} onClose={() => setEdit(false)} />}
      {off && <Confirm title={tr('Automatische Sicherung ausschalten?')} text={tr('Die vorhandenen Sicherungen bleiben liegen.')} action={tr('Ausschalten')} onYes={() => change('DELETE', '/backup/auto')} onClose={() => setOff(false)} />}
    </section>
  )
}

function AutomaticDialog({ now, onClose }: { now: AutoBackup; onClose: () => void }) {
  const toast = useToast()
  const { busy, run } = useAction()
  const [every, setEvery] = useState(String(now.every))
  const [keep, setKeep] = useState(String(now.keep))
  const [password, setPassword] = useState<string | null>('')
  const save = () => run(async () => {
    const { failed } = await change<AutoBackup>('PUT', '/backup/auto', { every: Number(every), keep: Number(keep), password: password || null })
    if (!failed) toast({ text: password ? tr('Gespeichert, eine Sicherung ist schon fertig.') : tr('Gespeichert.') })
    onClose()
  })
  return (
    <Dialog title={tr('Automatische Sicherung')} onClose={onClose}>
      <Form onSubmit={save}>
        <Field label={tr('Wie oft')}>{(id) => <select id={id} value={every} onChange={(e) => setEvery(e.target.value)}><option value="1">{tr('Jede Nacht')}</option><option value="7">{tr('Einmal pro Woche')}</option></select>}</Field>
        <Field label={tr('Wie viele Sicherungen bleiben')} hint={tr('Kommt eine neue dazu, löscht Moneander die älteste.')}>{(id) => <input id={id} type="number" min={1} max={99} required value={keep} onChange={(e) => setKeep(e.target.value)} />}</Field>
        <NewPassword label={now.on ? tr('Neues Passwort') : tr('Passwort für die Sicherungen')} onChange={setPassword}
          hint={now.on ? tr('Leer lassen, wenn es bleiben soll. Ältere Sicherungen öffnest du weiter mit dem alten Passwort.') : tr('Mindestens 10 Zeichen. Schreib es auf: Ohne dieses Passwort lässt sich keine Sicherung mehr öffnen.')} />
        <div className="actions">
          <Button look="main" type="submit" disabled={busy || password === null || (!now.on && !password)}>{busy ? tr('Einen Moment …') : now.on ? tr('Speichern') : tr('Einschalten')}</Button>
          <Button onClick={onClose}>{tr('Abbrechen')}</Button>
        </div>
      </Form>
    </Dialog>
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

export function ThemeField() {
  const [chosen, setChosen] = useState(theme)
  return (
    <Field label={tr('Ansicht')}>
      {(id) => (
        <select id={id} value={chosen} onChange={(e) => { setTheme(e.target.value as Theme); setChosen(e.target.value as Theme) }}>
          <option value="auto">{tr('Wie das Gerät')}</option><option value="light">{tr('Hell')}</option><option value="dark">{tr('Dunkel')}</option>
        </select>
      )}
    </Field>
  )
}

export const LanguageField = () => (
  <Field label="Sprache / Language">
    {(id) => <select id={id} value={lang} onChange={(e) => setLang(e.target.value as 'de' | 'en')}><option value="de">Deutsch</option><option value="en">English</option></select>}
  </Field>
)
