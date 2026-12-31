import { lang, tr } from './i18n'

const locale = lang === 'de' ? 'de-DE' : 'en-GB'
export const count = (n: number, digits = 0) => n.toLocaleString(locale, { maximumFractionDigits: digits })

/** Cents as euros: eur(-5423) = "−54,23 €" or "−€54.23"; whole = without cents. */
export function eur(cents: number, whole = false): string {
  const digits = whole ? 0 : 2
  const text = (Math.abs(cents) / 100).toLocaleString(locale, { minimumFractionDigits: digits, maximumFractionDigits: digits })
  const zero = whole ? Math.abs(cents) < 50 : cents === 0
  return (cents < 0 && !zero ? '−' : '') + (lang === 'de' ? `${text}\u00a0€` : `€${text}`)
}
export const signed = (cents: number) => (cents > 0 ? '+' : '') + eur(cents)

/** "1.234,56" in German, "1,234.56" in English; "12.5" and "12,5" mean the same in both. */
function parse(text: string, decimals: string): number | undefined {
  let t = text.trim().replace(/\s|€/g, '').replace('−', '-')
  const [group, point] = lang === 'de' ? ['.', ','] : [',', '.']
  if (new RegExp(`^[+-]?\\d+\\${group}\\d{1,2}$`).test(t)) t = t.replace(group, point)
  if (!new RegExp(`^[+-]?(\\d{1,3}(\\${group}\\d{3})+|\\d+)(\\${point}\\d${decimals})?$`).test(t)) return undefined
  return Number(t.replaceAll(group, '').replace(point, '.'))
}
/** In cents; undefined when it is not an amount. */
export function parseEuro(text: string): number | undefined {
  const value = parse(text, '{1,2}')
  return value === undefined ? undefined : Math.round(value * 100)
}
/** For prices with many decimals */
export function parseNumber(text: string): number | undefined {
  const value = parse(text, '+')
  return value === undefined || value < 0 ? undefined : value
}
export const euroInput = (cents: number) => (cents / 100).toFixed(2).replace('.', lang === 'de' ? ',' : '.')

const months = [tr('Januar'), tr('Februar'), tr('März'), tr('April'), tr('Mai'), tr('Juni'), tr('Juli'), tr('August'), tr('September'), tr('Oktober'), tr('November'), tr('Dezember')]
export const day = (iso: string) =>
  lang === 'de' ? `${iso.slice(8, 10)}.${iso.slice(5, 7)}.` : `${Number(iso.slice(8, 10))} ${months[Number(iso.slice(5, 7)) - 1].slice(0, 3)}`
export const fullDay = (iso: string) => `${day(iso)}${lang === 'de' ? '' : ' '}${iso.slice(0, 4)}`
/** In the time of the server: "2026-12-31T03:00" */
export const moment = (iso: string) => `${fullDay(iso)}, ${iso.slice(11, 16)}`
export const megabytes = (bytes: number) => `${count(Math.max(bytes / 1e6, 0.1), bytes < 1e7 ? 1 : 0)} MB`
export const monthName = (m: string) => `${months[Number(m.slice(5, 7)) - 1]} ${m.slice(0, 4)}`
export function shiftMonth(m: string, by: number): string {
  const n = Number(m.slice(0, 4)) * 12 + Number(m.slice(5, 7)) - 1 + by
  return `${Math.floor(n / 12)}-${String((n % 12) + 1).padStart(2, '0')}`
}
const localDay = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
export const today = () => localDay(new Date())

export function ago(iso: string | null): string {
  if (!iso) return tr('noch nie')
  const minutes = Math.round((Date.now() - new Date(iso).getTime()) / 60000)
  if (minutes < 2) return tr('gerade eben')
  if (minutes < 60) return tr('vor {0} Min.', minutes)
  if (minutes < 24 * 60) return tr('vor {0} Std.', Math.round(minutes / 60))
  return tr('zuletzt {0}', day(localDay(new Date(iso))))
}

/** English nouns lose the capital that they have on their own: "3 transactions". */
export const plural = (n: number, one: string, many: string) => {
  const noun = n === 1 ? one : many
  return `${count(n)} ${lang === 'de' ? noun : noun[0].toLowerCase() + noun.slice(1)}`
}

export const kinds: Record<string, string> = {
  giro: tr('Girokonto'), savings: tr('Tagesgeld, Sparkonto'), card: tr('Kreditkarte'), depot: tr('Depot'), cash: tr('Bargeld'),
}
export const rhythms: Record<number, string> = { 1: tr('monatlich'), 2: tr('alle 2 Monate'), 3: tr('vierteljährlich'), 6: tr('halbjährlich'), 12: tr('jährlich') }
/** By how many months a contract goes on when nobody cancels it. */
export const renewals: Record<number, string> = { 1: tr('1 Monat'), 3: tr('3 Monate'), 6: tr('6 Monate'), 12: tr('1 Jahr'), 24: tr('2 Jahre') }
export const sides: Record<string, string> = { expense: tr('Ausgaben'), income: tr('Einnahmen'), saving: tr('Sparen & Anlegen') }
