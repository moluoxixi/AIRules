'use strict'

// Test-only, process-level network guard. This does not replace OS isolation.
// Metadata parsing remains real; only network entry points are instrumented.
const fs = require('node:fs')

const log = process.env.RF_COMPAT_NETWORK_LOG
function record(event) {
  if (log)
    fs.appendFileSync(log, `${JSON.stringify({ pid: process.pid, runtime: 'node', ...event })}\n`)
}
record({ event: 'guard-loaded', version: process.version })
function deny(api) {
  return function () {
    record({ event: 'network-denied', api })
    const error = new Error(`RF_COMPAT_NETWORK_DENIED: ${api}`)
    error.code = 'RF_COMPAT_NETWORK_DENIED'
    throw error
  }
}
const net = require('node:net')

net.Socket.prototype.connect = deny('net.Socket.connect')
net.connect = deny('net.connect')
net.createConnection = deny('net.createConnection')
const tls = require('node:tls')

tls.connect = deny('tls.connect')
for (const name of ['node:http', 'node:https']) {
  const module = require(name)
  module.request = deny(`${name}.request`)
  module.get = deny(`${name}.get`)
}
const dns = require('node:dns')

for (const owner of [dns, dns.promises, dns.Resolver.prototype, dns.promises.Resolver.prototype]) {
  for (const key of Object.getOwnPropertyNames(owner)) {
    if (/^(lookup|resolve|reverse)/.test(key) && typeof owner[key] === 'function')
      owner[key] = deny(`dns.${key}`)
  }
}
require('node:dgram').createSocket = deny('dgram.createSocket')
require('node:dgram').Socket.prototype.send = deny('dgram.Socket.send')

if (globalThis.fetch)
  globalThis.fetch = deny('fetch')
if (globalThis.WebSocket)
  globalThis.WebSocket = deny('WebSocket')
// Prevent runtime package managers or command-line clients bypassing the guard.
const children = require('node:child_process')

for (const method of ['exec', 'execSync', 'execFile', 'execFileSync', 'spawn', 'spawnSync', 'fork']) {
  children[method] = deny(`child_process.${method}`)
}
require('node:module').syncBuiltinESMExports()
