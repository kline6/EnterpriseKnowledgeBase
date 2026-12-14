import { readFileSync } from 'node:fs'
import { transformWithEsbuild } from 'vite'

const file = 'src/utils/search-threshold.ts'
const { code } = await transformWithEsbuild(readFileSync(file, 'utf8'), file, {
  format: 'cjs',
  target: 'es2022',
})
const mod = { exports: {} }
new Function('module', 'exports', code)(mod, mod.exports)
export default mod.exports
