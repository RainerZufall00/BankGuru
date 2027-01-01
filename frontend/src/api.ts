import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { lang, tr } from './i18n'

export type Kind = 'giro' | 'savings' | 'card' | 'depot' | 'cash'
export type Side = 'income' | 'expense' | 'saving'
interface Space { id: number; name: string; shared: number; month_limit: number | null; members: { id: number; username: string }[] }
export interface Me { id: number; username: string; is_admin: boolean; backup_failed: boolean; has_password: boolean; oidc_linked: boolean; start: number; spaces: Space[] }
export interface Status { ready: boolean; version: string; oidc: string | null; oidc_create: boolean; password_login: boolean }
export interface Group { name: string; amount: number; normal: number | null; above: boolean; open: boolean; tag: number | null }
interface Split { category_id: number | null; category?: string | null; amount: number; note: string }
export interface Tx {
  id: number; date: string; amount: number; shown_amount?: number; payee: string; raw_payee: string; purpose: string
  notes: string; counter_iban: string | null; booking_text: string | null; source: string
  account_id: number; account: string; space_id: number; category_id: number | null; category: string | null
  cat_source: string | null; cat_reason: string; flow: 'normal' | 'transfer' | 'opening'
  transfer_account: string | null; open: boolean; splits: Split[]; suggestions: { id: number; name: string }[]
  share: { space_id: number; space: string; category_id: number | null; category: string | null } | null
  shared: { by: string | null; mine: boolean } | null
  tags: { id: number; name: string; space_id: number; separate: boolean }[]
  duplicate?: { date: string; payee: string; purpose: string }
  spread: number | null // in how many monthly parts it counts
  reserves?: boolean | null // only shifted, does not count in the month; null: no question here
}
export interface Overview {
  month: string; income: Group[]; expense: Group[]; saving: Group[]; earned: number; spent: number; saved: number
  left: number; from_savings: number; from_balance: number; returned: number; shifted: Tx[]
  balance: number | null; balance_before: number | null; history: { month: string; left: number; saved: number; balance: number | null }[]
  normal_spent: number | null; compared_months: number; first_month: string; last_month: string
  review: Tx[]; review_count: number
  limits: { space_id: number; category_id: number | null; name: string | null; limit: number; spent: number }[]
  // Only for the current month; counts: what it changes in the month, less than amount when spread
  coming: { id: number; name: string; amount: number; counts: number; steady: boolean; next: string; transfer: boolean }[]
  forecast: { now: number; income: number; costs: number; free: number } | null
  deadlines: { id: number; name: string; space_id: number; deadline: string; end: string; renews: number }[]
  banks: { id: number; name: string; kind: 'expired' | 'expiring' | 'failing' | 'forgotten'; days: number }[]
  trips: { id: number; name: string; count: number }[]
}
/** A holiday or project (separate) or a plain tag. */
export interface Trip {
  id: number; space_id: number; name: string; separate: boolean; start: string | null; end: string | null
  total: number; count: number; first: string | null; last: string | null
}
export interface TripDetail extends Trip { categories: { name: string; amount: number }[]; items: Tx[]; suggested: Tx[]; around: Tx[] }
/** stops: it ends by itself or was cancelled; deadline: the last day to cancel; remind: that is soon */
export interface Term {
  until: string; renews: number; notice: number; unit: 'days' | 'weeks' | 'months'; end: string; deadline: string | null
  stops: boolean; cancelled: boolean; remind: boolean
}
export interface Contract {
  id: number; name: string; category: string | null; account: string; space_id: number; amount: number; months: number
  monthly: number; steady: boolean; next: string | null; last: string; count: number; ended: boolean; hidden: boolean; spread: boolean | null
  term: Term | null; change: { before: number; since: string } | null; payments: { date: string; amount: number }[]
}
export interface Wealth { points: { date: string; accounts: number; depots: number; total: number }[] }
export interface Account {
  id: number; name: string; kind: Kind; iban: string | null; space_id: number; space: string; last_sync: string | null
  newest: string | null; balance: number; balance_at: string | null; in_stats: boolean; closed: boolean
  connection_id: number | null; connected: boolean; fetched_by: string | null; from_file: boolean
  holdings: { isin: string; name: string; quantity: string; value: number; cost: number | null; as_of: string | null }[]
}
export interface AutoBackup {
  on: boolean; every: 1 | 7; keep: number; failed: { at: string; text: string } | null; next: string | null; folder: string
  files: { name: string; at: string; size: number }[]
}
export interface Category { id: number; space_id: number; name: string; kind: Side; hidden: number; used: number; month_limit: number | null }
export interface Alike { pairs: { keep: number; drop: number; reason: string }[]; categories: { id: number; payees: string[] }[] }
export interface Condition { field: string; op: string; value: unknown; options?: unknown }
export interface Rule {
  id: number; space_id: number; enabled: boolean; imported: boolean; text: string; result: string; used: number
  stage: string | null; conditions_op: 'and' | 'or'; conditions: Condition[]
  actions: { op: string; field?: string; value: unknown }[]
}
export interface Connection {
  id: number; provider: 'fints' | 'comdirect' | 'enablebanking' | 'traderepublic'; name: string; last_sync: string | null
  valid_until: string | null; auto: boolean; needs_approval: boolean | null; error: string | null; has_pin: boolean
  config: { bank?: string; max_seconds?: number }; days_left: number | null; job_id: string | null
  accounts: { external_id: string; name: string; iban: string | null; account_id: number | null; account: string | null }[]
}
export interface Prompt {
  id: string; kind: 'pin' | 'tan' | 'text' | 'approve' | 'choose' | 'accounts'; text: string; image?: string | null
  options?: { value: string; label: string }[]
  accounts?: { external_id: string; name: string; kind: Kind; iban: string | null; suggestion: 'ask' | 'create' | 'link' | 'skip'; match: number | null }[]
  existing?: { id: number; name: string; space: string; source: string | null }[]
}
export interface Job {
  id: string; connection_id: number; state: 'running' | 'waiting' | 'done' | 'error'; message: string
  prompt: Prompt | null; notes: string[]; result: { new?: number; known?: number; unsure?: number; depots?: number; accounts?: string[]; spaces?: number[] }
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message)
  }
}

export async function api<T = unknown>(method: string, path: string, body?: unknown): Promise<T> {
  const form = body instanceof FormData
  let answer: Response
  try {
    answer = await fetch('/api' + path, {
      method,
      headers: { 'X-Requested-With': 'moneander', 'Accept-Language': lang, ...(body && !form ? { 'Content-Type': 'application/json' } : {}) },
      body: form ? body : body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(tr('Moneander ist gerade nicht erreichbar.'), 0)
  }
  const data = await answer.json().catch(() => ({}))
  if (!answer.ok) {
    if (answer.status === 401) signedOut()
    throw new ApiError(data.detail ?? tr('Fehler {0}', answer.status), answer.status)
  }
  return data as T
}

/** Lets the browser save what the server answers, under the name that it gives. */
export async function download(path: string, body: unknown): Promise<void> {
  const answer = await fetch('/api' + path, {
    method: 'POST',
    headers: { 'X-Requested-With': 'moneander', 'Accept-Language': lang, 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }).catch(() => { throw new ApiError(tr('Moneander ist gerade nicht erreichbar.'), 0) })
  if (!answer.ok) throw new ApiError((await answer.json().catch(() => ({}))).detail ?? tr('Fehler {0}', answer.status), answer.status)
  const link = document.createElement('a')
  link.href = URL.createObjectURL(await answer.blob())
  link.download = /filename="(.+?)"/.exec(answer.headers.get('Content-Disposition') ?? '')?.[1] ?? 'moneander'
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 60_000)
}

let signedOut = () => {}
export const onSignedOut = (f: () => void) => {
  signedOut = f
}

// Every change on the server is followed by refresh(), which makes all visible data load again.
let revision = 0
const listeners = new Set<() => void>()
export function refresh() {
  revision++
  listeners.forEach((f) => f())
}
const subscribe = (f: () => void) => {
  listeners.add(f)
  return () => listeners.delete(f)
}

/** Loads path, again after every refresh(). Keeps the old data on screen while loading. */
export function useApi<T>(path: string | null): { data: T | undefined; error: string } {
  const version = useSyncExternalStore(subscribe, () => revision)
  const [state, setState] = useState<{ path: string | null; data?: T; error: string }>({ path, error: '' })
  const latest = useRef(0)
  useEffect(() => {
    if (!path) return
    const mine = ++latest.current
    api<T>('GET', path).then(
      (data) => mine === latest.current && setState({ path, data, error: '' }),
      // What belongs to another address must not look like the answer to this one.
      (e) => mine === latest.current && setState((s) => ({ path, data: s.path === path ? s.data : undefined, error: e.message })),
    )
  }, [path, version])
  return { data: path ? state.data : undefined, error: state.error }
}

export async function change<T = unknown>(method: string, path: string, body?: unknown): Promise<T> {
  const result = await api<T>(method, path, body)
  refresh()
  return result
}
