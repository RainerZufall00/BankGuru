import { english } from './english'

/** German texts in the code are the keys; english.ts holds the translations (checked by check-texts.mjs). */
export type Lang = 'de' | 'en'

const chosen = localStorage.getItem('lang')
export const lang: Lang = chosen === 'de' || chosen === 'en' ? chosen : navigator.language.toLowerCase().startsWith('de') ? 'de' : 'en'
document.documentElement.lang = lang

/** Everything is built in one language, so a change starts over. */
export function setLang(next: Lang) {
  localStorage.setItem('lang', next)
  location.reload()
}

/** tr('Noch {0} zu verteilen', eur(500)); empty values leave nothing behind. */
export function tr(text: string, ...values: unknown[]): string {
  const found = lang === 'de' ? text : (english[text] ?? text)
  return found.replace(/\{(\d)\}/g, (_, i) => {
    const value = values[Number(i)]
    return value === null || value === undefined || value === false ? '' : String(value)
  })
}
