import { cp, mkdir, readFile, rm, writeFile } from 'node:fs/promises'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const webDist = resolve(root, 'apps', 'web', 'dist')
const output = resolve(root, 'dist')

await rm(output, { recursive: true, force: true })
await mkdir(resolve(output, 'client'), { recursive: true })
await mkdir(resolve(output, 'server'), { recursive: true })
await mkdir(resolve(output, '.openai'), { recursive: true })
await cp(webDist, resolve(output, 'client'), { recursive: true })
await cp(resolve(root, '.openai', 'hosting.json'), resolve(output, '.openai', 'hosting.json'))

const worker = `const json = (body, status = 200) => new Response(JSON.stringify(body), {
  status,
  headers: { 'content-type': 'application/json; charset=utf-8' },
})

export default {
  async fetch(request, env) {
    const url = new URL(request.url)
    if (url.pathname.startsWith('/api/')) {
      return json({ error: { message: 'The public demo is running without its FastAPI backend.' } }, 503)
    }
    let response = await env.ASSETS.fetch(request)
    if (response.status === 404 && request.method === 'GET' && (request.headers.get('accept') || '').includes('text/html')) {
      response = await env.ASSETS.fetch(new Request(new URL('/index.html', request.url), request))
    }
    return response
  },
}
`

await writeFile(resolve(output, 'server', 'index.js'), worker)

const hosting = JSON.parse(await readFile(resolve(output, '.openai', 'hosting.json'), 'utf8'))
if (!hosting.project_id) throw new Error('Missing project_id in .openai/hosting.json')
console.log(`Sites bundle ready: ${output}`)
