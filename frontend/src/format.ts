/** Cents as euros: eur(-5423) = "−54,23 €"; whole = without cents. */
export function eur(cents: number, whole = false): string {
  const digits = whole ? 0 : 2
  const text = (Math.abs(cents) / 100).toLocaleString('de-DE', { minimumFractionDigits: digits, maximumFractionDigits: digits })
  const zero = whole ? Math.abs(cents) < 50 : cents === 0
  return `${cents < 0 && !zero ? '−' : ''}${text}\u00a0€`
}
export const signed = (cents: number) => (cents > 0 ? '+' : '') + eur(cents)

/** "1.234,56" -> 123456; undefined when it is not an amount. */
export function parseEuro(text: string): number | undefined {
  const t = text.trim().replace(/\s|€/g, '').replace('−', '-')
  if (!/^[+-]?(\d{1,3}(\.\d{3})+|\d+)(,\d{1,2})?$/.test(t)) return undefined
  return Math.round(Number(t.replace(/\./g, '').replace(',', '.')) * 100)
}
/** "1.234,5678" -> 1234.5678, for prices with many decimals */
export function parseNumber(text: string): number | undefined {
  const t = text.trim().replace(/\s|€/g, '')
  return /^(\d{1,3}(\.\d{3})+|\d+)(,\d+)?$/.test(t) ? Number(t.replace(/\./g, '').replace(',', '.')) : undefined
}
export const euroInput = (cents: number) => (cents / 100).toFixed(2).replace('.', ',')

export const day = (iso: string) => `${iso.slice(8, 10)}.${iso.slice(5, 7)}.`
export const fullDay = (iso: string) => `${day(iso)}${iso.slice(0, 4)}`
const months = ['Januar', 'Februar', 'März', 'April', 'Mai', 'Juni', 'Juli', 'August', 'September', 'Oktober', 'November', 'Dezember']
export const monthName = (m: string) => `${months[Number(m.slice(5, 7)) - 1]} ${m.slice(0, 4)}`
export function shiftMonth(m: string, by: number): string {
  const n = Number(m.slice(0, 4)) * 12 + Number(m.slice(5, 7)) - 1 + by
  return `${Math.floor(n / 12)}-${String((n % 12) + 1).padStart(2, '0')}`
}
export const today = () => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

export function ago(iso: string | null): string {
  if (!iso) return 'noch nie'
  const minutes = Math.round((Date.now() - new Date(iso).getTime()) / 60000)
  if (minutes < 2) return 'gerade eben'
  if (minutes < 60) return `vor ${minutes} Min.`
  if (minutes < 24 * 60) return `vor ${Math.round(minutes / 60)} Std.`
  return `zuletzt ${day(new Date(iso).toISOString())}`
}

export const plural = (n: number, one: string, many: string) => `${n.toLocaleString('de-DE')} ${n === 1 ? one : many}`

export const kinds: Record<string, string> = {
  giro: 'Girokonto', savings: 'Tagesgeld, Sparkonto', card: 'Kreditkarte', depot: 'Depot', cash: 'Bargeld',
}
export const rhythms: Record<number, string> = { 1: 'monatlich', 2: 'alle 2 Monate', 3: 'vierteljährlich', 6: 'halbjährlich', 12: 'jährlich' }
export const sides: Record<string, string> = { expense: 'Ausgaben', income: 'Einnahmen', saving: 'Sparen & Anlegen' }
