// Every text that the code asks tr() for needs an English version with the same placeholders.
//   node check-texts.mjs [--list]
import { readdirSync, readFileSync } from 'node:fs'

const files = readdirSync('src', { recursive: true }).filter((f) => /\.tsx?$/.test(f) && !f.endsWith('english.ts'))
const keys = new Set()
for (const f of files) {
  for (const [, key] of readFileSync(`src/${f}`, 'utf8').matchAll(/\btr\('((?:[^'\\]|\\.)*)'/g)) keys.add(key.replace(/\\(.)/g, '$1'))
}
if (process.argv.includes('--list')) {
  console.log([...keys].join('\n'))
  process.exit()
}
const { english } = await import('./src/english.ts')
const places = (text) => (text.match(/\{\d\}/g) ?? []).sort().join()
const problems = [
  ...[...keys].filter((k) => !(k in english)).map((k) => `missing: ${k}`),
  ...Object.keys(english).filter((k) => !keys.has(k)).map((k) => `not used: ${k}`),
  ...[...keys].filter((k) => k in english && places(k) !== places(english[k])).map((k) => `placeholders differ: ${k}`),
]
if (problems.length) {
  console.error(problems.join('\n'))
  process.exit(1)
}
