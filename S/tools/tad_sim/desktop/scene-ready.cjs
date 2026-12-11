// Electron v15 starts the scene/map server before opening the editor.
const net = require('net')
const { performance } = require('perf_hooks')
const { setTimeout: delay } = require('timers/promises')

const startupLimitMs = 10 * 60 * 1000
let child
let logPath
let failure

function track(process, log) {
  child = process
  logPath = log
  failure = undefined
  process.once('error', error => {
    if (child === process) failure = new Error('场景服务启动失败：' + error.message)
  })
  process.once('exit', (code, signal) => {
    // Tencent restarts exit code 100 and handles license expiry (101) itself.
    if (child !== process || code === 100 || failure) return
    failure = new Error('场景服务提前退出：' + (signal || '退出码 ' + code))
    failure.sceneExitCode = code
  })
}

function connected(host, port) {
  return new Promise(resolve => {
    const socket = net.createConnection({host, port})
    const finish = result => {
      socket.destroy()
      resolve(result)
    }
    socket.setTimeout(1000)
    socket.once('connect', () => finish(true))
    socket.once('timeout', () => finish(false))
    socket.once('error', () => finish(false))
  })
}

async function wait(host, port) {
  const deadline = performance.now() + startupLimitMs
  while (!failure && performance.now() < deadline) {
    if (await connected(host, port) && !failure) return
    if (!failure) await delay(500)
  }
  const error = failure || new Error('等待场景服务监听 ' + host + ':' + port + ' 超过 10 分钟')
  error.message += '\n日志：' + logPath
  throw error
}

module.exports = {track, wait}
