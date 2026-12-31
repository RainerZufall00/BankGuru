import {
  createContext, useContext, useEffect, useId, useRef, useState, useSyncExternalStore,
  type AnchorHTMLAttributes, type ButtonHTMLAttributes, type FormEvent, type ReactNode,
} from 'react'
import { tr } from './i18n'

// --- navigation ---------------------------------------------------------------------------

const moved = 'moneander-moved'
export function go(to: string) {
  history.pushState(null, '', to)
  dispatchEvent(new Event(moved))
  scrollTo(0, 0)
}
const watchPath = (f: () => void) => {
  addEventListener('popstate', f)
  addEventListener(moved, f)
  return () => {
    removeEventListener('popstate', f)
    removeEventListener(moved, f)
  }
}
export const usePath = () => useSyncExternalStore(watchPath, () => location.pathname + location.search)

export function Link({ to, ...rest }: { to: string } & AnchorHTMLAttributes<HTMLAnchorElement>) {
  return (
    <a
      {...rest}
      href={to}
      onClick={(e) => {
        if (e.metaKey || e.ctrlKey || e.shiftKey) return
        e.preventDefault()
        go(to)
      }}
    />
  )
}

const media = (query: string) => {
  const list = matchMedia(query)
  const subscribe = (f: () => void) => {
    list.addEventListener('change', f)
    return () => list.removeEventListener('change', f)
  }
  return () => useSyncExternalStore(subscribe, () => list.matches)
}
// Both are repeated in styles.css. The keyboard makes an upright phone low as well, but not wide.
const SIDEWAYS = '(orientation: landscape) and (min-width: 560px) and (max-height: 500px) and (pointer: coarse)'
export const useSideways = media(SIDEWAYS)
export const usePhone = media(`(max-width: 760px), ${SIDEWAYS}`)

// --- messages -----------------------------------------------------------------------------

export interface Toast { text: string; error?: boolean; actions?: { label: string; run: () => unknown }[] }
const ToastContext = createContext<(t: Toast) => void>(() => {})
export const useToast = () => useContext(ToastContext)

export function Toasts({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<Toast | null>(null)
  useEffect(() => {
    if (!toast) return
    const timer = setTimeout(() => setToast(null), toast.actions || toast.error ? 9000 : 4000)
    return () => clearTimeout(timer)
  }, [toast])
  return (
    <ToastContext value={setToast}>
      {children}
      <div className="toast-place" role="status">
        {toast && (
          <div className={toast.error ? 'toast error' : 'toast'}>
            <span>{toast.text}</span>
            {toast.actions?.map((a) => (
              <button key={a.label} type="button" onClick={() => { setToast(null); a.run() }}>{a.label}</button>
            ))}
          </div>
        )}
      </div>
    </ToastContext>
  )
}

/** Runs an action once at a time and shows what went wrong. */
export function useAction() {
  const toast = useToast()
  const [busy, setBusy] = useState(false)
  const run = async (action: () => Promise<unknown>) => {
    if (busy) return
    setBusy(true)
    try {
      await action()
    } catch (e) {
      toast({ text: e instanceof Error ? e.message : tr('Das hat nicht geklappt.'), error: true })
    } finally {
      setBusy(false)
    }
  }
  return { busy, run }
}

// --- building blocks ----------------------------------------------------------------------

type ButtonLook = 'main' | 'accent' | 'plain' | 'danger'
export function Button({ look = 'plain', ...rest }: { look?: ButtonLook } & ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button type="button" {...rest} className={`button ${look} ${rest.className ?? ''}`} />
}

export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: (id: string) => ReactNode }) {
  const id = useId()
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children(id)}
      {hint && <p className="hint">{hint}</p>}
    </div>
  )
}

export function Check({ label, checked, onChange, disabled }: { label: ReactNode; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean }) {
  return (
    <label className="check">
      <input type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <span>{label}</span>
    </label>
  )
}

/** Opens the dialog it is put on, and closes it when it goes. */
export function useModal() {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current
    dialog?.showModal()
    return () => dialog?.close()
  }, [])
  return ref
}

export const Close = ({ onClick }: { onClick: () => void }) => (
  <button type="button" className="icon-button" aria-label={tr('Schließen')} onClick={onClick}>
    <svg aria-hidden="true" width="18" height="18" viewBox="0 0 18 18" stroke="currentColor" strokeWidth="2"><path d="m3 3 12 12M15 3 3 15" /></svg>
  </button>
)

export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useModal()
  const id = useId()
  return (
    <dialog ref={ref} aria-labelledby={id} onCancel={(e) => { e.preventDefault(); onClose() }}>
      <div className="dialog-head">
        <h2 id={id}>{title}</h2>
        <Close onClick={onClose} />
      </div>
      {children}
    </dialog>
  )
}

export function Confirm({ title, text, action, onYes, onClose, children }: {
  title: string; text: ReactNode; action: string; onYes: () => Promise<unknown>; onClose: () => void; children?: ReactNode
}) {
  const { busy, run } = useAction()
  return (
    <Dialog title={title} onClose={onClose}>
      <p>{text}</p>
      {children}
      <div className="actions">
        <Button look="danger" disabled={busy} onClick={() => run(async () => { await onYes(); onClose() })}>{action}</Button>
        <Button onClick={onClose}>{tr('Abbrechen')}</Button>
      </div>
    </Dialog>
  )
}

export function Form({ onSubmit, children }: { onSubmit: () => void; children: ReactNode }) {
  return <form onSubmit={(e: FormEvent) => { e.preventDefault(); onSubmit() }}>{children}</form>
}

export const Problem = ({ text }: { text: string }) => (text ? <p className="problem" role="alert">{text}</p> : null)

export function Chevron({ dir }: { dir: 'left' | 'right' | 'down' }) {
  const d = { left: 'M10 3 5 8l5 5', right: 'm6 3 5 5-5 5', down: 'm3 6 5 5 5-5' }[dir]
  return <svg aria-hidden="true" width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="2"><path d={d} /></svg>
}
