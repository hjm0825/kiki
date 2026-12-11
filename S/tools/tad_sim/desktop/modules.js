// Native desktop module library, validated file chooser and named P/C schemes.
window.t100Modules = (() => {
  const node = (tag, content, style) => {
    const n = document.createElement(tag)
    if (content) n.textContent = content
    if (style) n.className = style
    return n
  }
  function installStyles() {
    if (document.getElementById('t100-module-styles')) return
    const style = node('style')
    style.id = 't100-module-styles'
    style.textContent = `
      .module-management > .el-tabs {display:none}
      .module-management .t100-settings {display:grid;align-content:start;gap:14px;padding:16px;overflow:auto;max-height:100%;box-sizing:border-box}
      .t100-settings .module-row {display:flex;align-items:center;gap:9px;flex-wrap:wrap}
      .t100-settings .module-label {min-width:56px;color:#cbd1d7}
      .t100-settings .module-row button {margin:0}
      .t100-settings .module-block {cursor:grab;padding:6px 12px;border-radius:4px}
      .t100-settings .module-block[data-role="planning"] {border-left:3px solid #4dbdd7}
      .t100-settings .module-block[data-role="control"] {border-left:3px solid #b197eb}
      .t100-settings .module-slot {min-width:135px;border:1px dashed #69808e;padding:9px;color:#eee}
      .t100-settings .module-slot:focus,.t100-settings .module-block:hover {border-color:#49cae9}
      .t100-settings .module-name {background:#16191c;color:#eee;border:1px solid #4d555d;padding:6px}
      .t100-settings .module-feedback {font-size:12px;color:#b9d7e0}
      .t100-settings .module-feedback[data-error="true"] {color:#ffc1ba}
      .t100-settings .package-list button {text-align:left}
    `
    document.head.append(style)
  }
  function mount(host, {request, selectScheme}) {
    if (host.querySelector('.t100-settings')) return
    installStyles()
    const panel = node('section', '', 't100-settings')
    panel.setAttribute('aria-label', 'TAD SIM 主车算法')
    host.prepend(panel)
    const full = host.classList.contains('module-management')
    const feedback = node('output', '', 'module-feedback')
    feedback.setAttribute('role', 'status')
    function say(message, error = false) {
      feedback.textContent = message
      feedback.dataset.error = String(error)
    }
    let pending = false
    async function action(work) {
      if (pending) return
      pending = true
      panel.setAttribute('aria-busy', 'true')
      try { await work() } catch (error) { say(error.message || String(error), true) }
      finally { pending = false; panel.removeAttribute('aria-busy') }
    }
    function button(label, work, id) {
      const b = node('button', label)
      b.type = 'button'
      if (id) b.id = id
      b.onclick = () => action(work)
      return b
    }
    function row(label) {
      const r = node('div', '', 'module-row')
      if (label) r.append(node('span', label, 'module-label'))
      panel.append(r)
      return r
    }
    const schemes = node('select')
    schemes.id = 't100-schemes'
    schemes.setAttribute('aria-label', '已保存的模组')
    row('主车模组').append(schemes, button('应用到 T100', async () => {
      await selectScheme(schemes.value)
      say('已应用 ' + schemes.value)
    }, 't100-apply'))
    let config
    let renderBlocks = () => {}
    async function refresh(select) {
      config = await request('/api/config?roads=0')
      schemes.replaceChildren()
      for (const s of config.schemes) schemes.add(new Option(s.name, s.name))
      schemes.value = select || config.selected_scheme || schemes.options[0]?.value || ''
      renderBlocks()
    }
    if (full) {
      const candidates = node('div', '', 'module-row package-list')
      const scan = async directory => {
        say('正在校验模块包…')
        candidates.replaceChildren()
        const result = await request('/api/modules/scan', {directory})
        for (const pkg of result.packages) {
          const load = button('导入 ' + pkg.file, async () => {
            say('正在导入 ' + pkg.name)
            await request('/api/modules/import', {token:pkg.token})
            await refresh()
            say('已导入 ' + pkg.name)
          })
          load.dataset.package = pkg.name
          candidates.append(load)
        }
        say(result.packages.length ? '找到 ' + result.packages.length + ' 个合规模块包' : '此文件夹没有兼容的模块包')
      }
      row('本地模块包').append(button('选择文件夹', async () => {
        const directory = await window.t100Native.chooseModuleFolder()
        if (directory) await scan(directory)
      }, 't100-scan-packages'), button('发行版模块包', () => scan(''), 't100-scan-default'))
      panel.append(candidates)
      const planLibrary = row('规划模块'), controlLibrary = row('控制模块')
      const slots = {}, members = {}, library = {planning:planLibrary, control:controlLibrary}
      const compose = row('组合模组')
      const title = {planning:'规划', control:'控制'}
      function choose(role, name) {
        members[role] = name
        slots[role].textContent = title[role] + ' · ' + (name || '拖入模块')
        slots[role].dataset.member = name || ''
      }
      for (const role of Object.keys(library)) {
        const slot = node('button', '', 'module-slot')
        slot.type = 'button'
        slot.id = 't100-slot-' + role
        slot.title = '拖入' + title[role] + '模块，点击清空'
        slot.onclick = () => choose(role, '')
        slot.ondragover = event => { event.preventDefault(); event.dataTransfer.dropEffect = 'copy' }
        slot.ondrop = event => {
          event.preventDefault()
          const id = event.dataTransfer.getData('text/plain')
          const options = role === 'planning' ? config.versions : config.controls
          if (!options.some(item => item.id === id)) return say('此槽只接受一块' + title[role] + '模块', true)
          choose(role, id)
          say('')
        }
        slots[role] = slot
        choose(role, '')
        compose.append(slot)
      }
      renderBlocks = () => {
        for (const role of Object.keys(library)) {
          const container = library[role]
          for (const b of container.querySelectorAll('.module-block')) b.remove()
          const entries = role === 'planning' ? config.versions : config.controls
          for (const item of entries) {
            const b = button(item.id, () => { choose(role, item.id); say('') })
            b.className = 'module-block'
            b.dataset.role = role
            b.dataset.module = item.id
            b.draggable = true
            b.ondragstart = event => {
              event.dataTransfer.setData('text/plain', item.id)
              event.dataTransfer.effectAllowed = 'copy'
            }
            container.append(b)
          }
        }
      }
      const name = node('input', '', 'module-name')
      name.id = 't100-scheme-name'
      name.placeholder = '模组名称'
      name.setAttribute('aria-label', '模组名称')
      row('保存组合').append(name, button('保存模组', async () => {
        if (!members.planning || !members.control) throw Error('请各选择一块规划和控制模块')
        const saved = await request('/api/schemes/save', {name:name.value, ...members})
        await refresh(saved.name)
        say('已保存 ' + saved.name)
      }, 't100-save-scheme'))
    }
    panel.append(feedback)
    action(() => refresh())
  }
  return {mount}
})()
