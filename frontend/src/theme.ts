/** The colours follow the device until something else is chosen; styles.css holds both sets. */
export type Theme = 'auto' | 'light' | 'dark'

export const theme = (localStorage.getItem('theme') ?? 'auto') as Theme

export function setTheme(next: Theme) {
  localStorage.setItem('theme', next)
  if (next === 'auto') delete document.documentElement.dataset.theme
  else document.documentElement.dataset.theme = next
}
setTheme(theme)
