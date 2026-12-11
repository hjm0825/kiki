// Use the distribution's own Node with ELECTRON_RUN_AS_NODE=1.
const assert = require('assert').strict
const { EventEmitter } = require('events')
const fs = require('fs')
const vm = require('vm')
const source = fs.readFileSync(require.resolve('./scene-ready.cjs'), 'utf8')
// Load the unmocked production module to verify this exact embedded Node can
// resolve all its imports before switching to the deterministic probe clock.
assert.equal(typeof require('./scene-ready.cjs').wait, 'function')

function fixture(readyAt, onDelay = () => {}) {
  let now = 0
  const child = new EventEmitter()
  const net = {createConnection({host, port}) {
    assert.equal(host, '127.0.0.1')
    assert.equal(port, 9000)
    const socket = new EventEmitter()
    socket.destroy = () => {}
    socket.setTimeout = () => {}
    queueMicrotask(() => socket.emit(now >= readyAt ? 'connect' : 'error'))
    return socket
  }}
  const modules = {
    net,
    perf_hooks: {performance: {now: () => now}},
  }
  const context = {module: {}, require: key => modules[key], setTimeout(resolve, ms) {
    now += ms
    onDelay(now, child, api)
    resolve()
  }}
  vm.runInNewContext(source, context)
  const api = context.module.exports
  api.track(child, '/user/cache/debug_log/txsim_scenario_service.log')
  return {child, wait:()=>api.wait('127.0.0.1', 9000), elapsed:()=>now}
}

async function main() {
  const cold = fixture(163000)
  await cold.wait()
  assert.equal(cold.elapsed(), 163000)
  const warm = fixture(0)
  await warm.wait()
  assert.equal(warm.elapsed(), 0)
  const dead = fixture(Infinity, (now, child) => child.emit('exit', 127, null))
  await assert.rejects(dead.wait(), /127[\s\S]*txsim_scenario_service\.log/)
  assert.equal(dead.elapsed(), 500)
  const failed = fixture(Infinity)
  failed.child.emit('error', new Error('spawn ENOENT'))
  await assert.rejects(failed.wait(), /spawn ENOENT[\s\S]*txsim_scenario_service\.log/)
  const restart = fixture(3000, (now, child, api) => {
    if(now === 500)child.emit('exit', 100, null)
    if(now === 2500)api.track(new EventEmitter(), '/scenario.log')
  })
  await restart.wait()
  const hung = fixture(Infinity)
  await assert.rejects(hung.wait(), /9000.*10 分钟[\s\S]*txsim_scenario_service\.log/)
  assert.equal(hung.elapsed(), 600000)
  console.log('6 scene-server readiness cases passed')
}
main().catch(error => { console.error(error); process.exitCode = 1 })
