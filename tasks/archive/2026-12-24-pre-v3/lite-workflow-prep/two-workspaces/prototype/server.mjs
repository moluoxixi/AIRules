import { spawn } from 'node:child_process'
import { readFile } from 'node:fs/promises'
import { createServer } from 'node:http'
import { extname } from 'node:path'
import { fileURLToPath } from 'node:url'

const port = Number(process.argv.slice(2).find(arg => arg !== '--background') || 4319)
if (process.argv.includes('--background')) {
  const child = spawn(process.execPath, [fileURLToPath(import.meta.url), String(port)], {
    detached: true,
    stdio: ['ignore', 'ignore', 'ignore', 'ipc'],
  })
  child.once('message', (message) => {
    console.log(message)
    child.disconnect()
    child.unref()
  })
  child.once('exit', (code) => {
    process.exitCode = code || 1
  })
}
else {
  serve()
}

function serve() {
  const files = new Map([
    ['/project', 'index.html'],
    ['/requirements', 'index.html'],
    ['/verify', 'verify/index.html'],
    ['/verify/', 'verify/index.html'],
    ['/verify/source.pdf', '../../../../output/pdf/lw-two-workspaces.pdf'],
  ])
  for (const file of ['style.css', 'app.js', 'ui.js', 'data.js', 'project.js', 'requirements.js', 'evidence.js', 'store.svg', 'verify/check.css', 'verify/check.js']) {
    files.set(`/${file}`, file)
  }
  for (let i = 1; i <= 5; i++) files.set(`/verify/design-${i}.png`, `verify/design-${i}.png`)
  for (const file of ['requirements-home.png', 'requirement-path.png', 'project-path.png']) files.set(`/verify/${file}`, `../${file}`)
  const types = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8', '.svg': 'image/svg+xml', '.png': 'image/png', '.pdf': 'application/pdf' }
  const server = createServer(async (req, res) => {
    const route = req.url.split('?')[0]
    res.setHeader('Cache-Control', 'no-store')
    res.setHeader('X-Content-Type-Options', 'nosniff')
    res.setHeader('Content-Security-Policy', 'default-src \'self\'; style-src \'self\' \'unsafe-inline\'; img-src \'self\' data:; connect-src \'none\'; frame-ancestors \'self\'; form-action \'none\'; base-uri \'none\'')
    if (!['GET', 'HEAD'].includes(req.method))
      return res.writeHead(405).end()
    if (route === '/')
      return res.writeHead(302, { Location: '/requirements' }).end()
    if (route === '/favicon.ico')
      return res.writeHead(204).end()
    const file = files.get(route)
    if (!file)
      return res.writeHead(404).end('Not found')
    try {
      const bytes = await readFile(new URL(file, import.meta.url))
      res.writeHead(200, { 'Content-Type': types[extname(file)], 'Content-Length': bytes.length })
      res.end(req.method === 'HEAD' ? undefined : bytes)
    }
    catch {
      res.writeHead(404).end('Missing prototype resource')
    }
  })
  server.listen(port, '127.0.0.1', () => {
    const ready = `LW · PID ${process.pid} · http://127.0.0.1:${port}/project · /requirements · /verify`
    if (process.send)
      process.send(ready)
    else console.log(ready)
  })
}
