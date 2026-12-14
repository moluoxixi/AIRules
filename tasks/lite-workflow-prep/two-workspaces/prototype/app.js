import { features, moduleFor, modules, requirements, rules, stages, taskId, tasks } from './data.js'

import { walkthrough } from './evidence.js'

import { projectPage, projectShortcuts } from './project.js'
import { defaultFilters, filtered, groupNames, requirementsPage } from './requirements.js'

import { address, archiveUrl, badge, btn, esc, evidenceUrl, featureUrl, go, header, icon, link, P, R, ruleUrl, scenePicker } from './ui.js'

const app = document.querySelector('#app')
const modal = document.querySelector('#modal')
const toast = document.querySelector('#toast')
const hint = document.querySelector('#hint')
const params = () => Object.fromEntries(new URLSearchParams(location.search))
const here = () => location.pathname + location.search + location.hash
const embedded = window.self !== window.top
const key = 'lw.xinghe.preview.1'
function readScene() {
  try {
    return Number((embedded ? window.frameElement?.dataset.scene : localStorage.getItem(key)) || 0)
  }
  catch { return 0 }
}
let scene = readScene()
if (!Number.isInteger(scene) || scene < 0 || scene > 3)
  scene = 0
let ctx
let dialogType = ''
let timer
let returnFocus
let filters = { ...defaultFilters }
const memo = {}
let impact = false
history.scrollRestoration = 'manual'
function message(text) {
  toast.textContent = text
  toast.hidden = false
  clearTimeout(timer)
  timer = setTimeout(() => {
    toast.hidden = true
  }, 2600)
}
const focusables = 'a,button,input,select,summary'
function stateOf(el = document.activeElement) {
  const search = dialogType === 'search' && modal.open
  const target = search ? returnFocus : el
  const snapshot = {
    url: here(),
    y: scrollY,
    filters: { ...filters },
    impact,
    opened: Object.fromEntries([...app.querySelectorAll('details')].map((d, i) => [d.id || String(i), d.open])),
    focus: [...app.querySelectorAll(focusables)].indexOf(target),
    focusId: target?.id || target?.closest('details')?.id,
    scene,
  }
  if (search)
    Object.assign(snapshot, { query: modal.querySelector('input').value, sy: modal.querySelector('.search-body').scrollTop, hit: el?.href, sf: [...modal.querySelectorAll(focusables)].indexOf(el) })
  return snapshot
}
function save(el) {
  const snapshot = stateOf(el)
  memo[location.pathname] = snapshot
  history.replaceState({ ...history.state, lw: snapshot }, '', here())
}
function dismiss(restore = false) {
  const old = dialogType
  dialogType = ''
  if (modal.open)
    modal.close()
  modal.innerHTML = ''
  if (restore && returnFocus?.isConnected)
    returnFocus.focus({ preventScroll: true })
  if (old === 'search' && restore) {
    const u = new URL(location.href)
    u.searchParams.delete('q')
    history.replaceState({ ...history.state, lw: null }, '', u)
  }
}
function navigate(url, el, restore = null) {
  save(el)
  dismiss()
  history.pushState({ lwBack: true, lw: restore }, '', url)
  render(restore)
}
function reveal(id, flash = true) {
  const target = document.getElementById(id)
  if (!target || !app.contains(target))
    return false
  for (let e = target; e; e = e.parentElement) {
    if (e.tagName === 'DETAILS')
      e.open = true
  }
  target.setAttribute('tabindex', '-1')
  target.focus({ preventScroll: true })
  const top = target.getBoundingClientRect().top + scrollY
  scrollTo(0, Math.max(0, top - (top < innerHeight * 0.48 ? top : Math.min(140, innerHeight * 0.22))))
  if (flash) {
    target.classList.remove('highlight')
    void target.offsetWidth
    target.classList.add('highlight')
  }
  return true
}
function blank(title, body, action) {
  return `<section class="panel blank"><h1>${title}</h1><p>${body}</p><div class="actions">${action}</div></section>`
}
function render(saved = null, keepScroll = null) {
  dismiss()
  hideTip()
  toast.hidden = true
  const p = params()
  const project = location.pathname === '/project'
  const empty = p.project === 'empty'
  const valid = !p.project || p.project === 'xinghe'
  if (saved) {
    filters = { ...defaultFilters, ...saved.filters }
    impact = saved.impact
  }
  if (project)
    impact = p.impact === '1'
  const moved = saved && saved.scene !== scene && scene === 3 && filters.group === 'open' && !project && !p.r
    && filtered({ reqs: requirements(saved.scene), filters }).some(([id]) => id === 'R17')
  ctx = { ...p, project, empty: empty || !valid, view: p.view || (project ? 'overview' : ''), scene, impact, filters, reqs: project && !impact ? {} : requirements(scene), v: p.v ?? (project ? '1.8' : p.r ? 'V1' : ''), message: moved ? 'R17 已完成独立复核，移到待归档。' : '' }
  const path = project ? '/requirements' : '/project'
  const other = ctx.empty ? address(path.slice(1), { project: 'empty' }) : memo[path]?.url || (project ? R() : P())
  document.body.className = project ? 'project' : 'requirements'
  let html
  if (empty)
    html = blank(project ? '还没有可查的现行说明' : '还没有可查的项目需求', '选择已获准项目，或先准备好本人核实的现行资料。', btn('chooser', '选择项目', 'btn primary') + btn('prepare', '如何准备资料？', 'text-link'))
  else if (valid && p.state === 'error')
    html = blank('资料加载失败', '暂时无法读取星禾示例，数量和状态待核对。', btn('retry', '重试', 'btn primary'))
  else if (valid && p.state !== 'denied')
    html = project ? (ctx.v === '1.8' ? projectPage(ctx) : null) : requirementsPage(ctx)
  const missing = () => blank('无法查看这份资料', '项目、版本或记录不存在，或当前无权查看。请核对原链接，页面不会自动切换版本。', go(project ? P() : R(), project ? '回到项目全景' : '回到需求中心'))
  ctx.invalid = !html || p.state === 'error'
  const mount = (content) => {
    app.innerHTML = `${header({ ...ctx, empty: ctx.empty || ctx.invalid }, other)}<main class="wrap">${content}</main>`
  }
  mount(html || missing())
  const id = location.hash.slice(1)
  const absentRetest = p.record === 'T08' && scene < 2 && ['raw', 'steps', 'expected', 'actual'].includes(id)
  if (!ctx.invalid && !empty && id && !absentRetest && !app.querySelector(`[id="${CSS.escape(id)}"]`)) {
    ctx.invalid = true
    mount(missing())
  }
  document.title = `${app.querySelector('h1')?.firstChild?.textContent.trim() || '工作台'} · 星禾门店运营`
  keepImpact(app)
  if (saved && !ctx.invalid && !ctx.empty) {
    const changed = saved.scene !== scene
    app.querySelectorAll('details').forEach((d, i) => {
      const key = Array.isArray(saved.opened) ? i : d.id || String(i)
      if (typeof saved.opened?.[key] === 'boolean')
        d.open = saved.opened[key]
    })
    const node = saved.focusId && document.getElementById(saved.focusId)
    const focus = changed ? (node?.matches('details') ? node.querySelector('summary') : node) : app.querySelectorAll(focusables)[saved.focus]
    if (changed && id)
      reveal(id, false)
    else scrollTo(0, saved.y)
    if (moved && saved.focusId === 'row-R17')
      app.querySelector('[data-action="show-pending"]')?.focus()
    else if (focus && app.contains(focus))
      focus.focus({ preventScroll: true })
    if (saved.query != null)
      openSearch(saved.query, saved)
  }
  else {
    scrollTo(0, keepScroll ?? 0)
    if (!ctx.invalid && !ctx.empty) {
      if (id && keepScroll == null)
        reveal(id)
      if (p.q !== undefined)
        openSearch(p.q)
    }
  }
}
function dialog(type, title, html, cls = '') {
  if (modal.open)
    dismiss()
  returnFocus = document.activeElement
  hideTip()
  dialogType = type
  modal.className = cls
  modal.innerHTML = `<div class="modal-head"><h2 id="modal-title">${title}</h2>${btn('dismiss', icon('close', 19), 'icon-btn', 'aria-label="关闭"')}</div>${html}`
  modal.showModal()
}
const normalize = value => value.normalize('NFKC').toLowerCase().replace(/\s+/g, '')
const matches = (value, term) => normalize(value).includes(term)
function searchReq(input) {
  const visible = filtered(ctx).map(([k]) => k)
  const order = [...visible, ...Object.keys(ctx.reqs).filter(k => !visible.includes(k))]
  const results = []
  // 先分开编号、版本和业务词，避免把「R19 24 小时」合为 R1924。
  const scoped = input.match(/^r\s*\d+/)?.[0] || ''
  const withoutSeparator = text => text.replace(/^[\s·:、-]+/, '')
  const terms = withoutSeparator(input.slice(scoped.length))
  const versionLabel = scoped && terms.match(/^v\s*\d+(?:\.\d+)*/)?.[0]
  const version = normalize(versionLabel || '')
  const key = normalize(withoutSeparator(terms.slice(versionLabel?.length || 0)))
  for (const r of order) {
    const item = ctx.reqs[r]
    const bits = []
    if (scoped && normalize(scoped) !== normalize(r))
      continue
    if (version && version !== 'v1') {
      if (r !== 'R17' || !['v0', 'v2'].includes(version))
        continue
      const draft = version === 'v2'
      const desc = draft ? '下版草案 · 30 分钟内可撤回，仍需二次确认。未采用。' : '历史原话 · 最初的撤回想法。'
      if (!key || matches(item.name + desc, key))
        results.push(link(R(r, 'overview', { v: version.toUpperCase() }), `<b>${r} ${item.name}</b>${badge(version.toUpperCase(), 'orange')}<small>${desc}</small>`, 'hit-head'))
      continue
    }
    const nameMatch = !key || matches(item.name, key)
    const match = nameMatch || [item.goal, item.note, item.who, item.next, item.status, groupNames[item.group], item.group === 'open' ? stages[item.stage] : '', ...item.areas.map(k => modules[k][0]), ...item.features.map(k => features[k][0])].some(t => matches(t, key))
    const hit = (title, desc, url, exact = false) => bits.push({ title, desc, url, exact })
    if (key && ['R17', 'R18', 'R19'].includes(r)) {
      if (['状态机', '状态机审核', '状态流转', '状态流转图', '状态图'].includes(key))
        hit('状态机审核', 'V1 · 查看允许的操作和每一步的结果。', R(r, 'state'), true)
      if (['前后端逻辑闭环', '前后端逻辑闭环审核', '逻辑闭环', '前后端', '闭环审核'].includes(key))
        hit('前后端逻辑闭环审核', r === 'R18' ? 'V1 · 计时起点未统一，审核受阻。' : 'V1 · 查看处理和反馈是否一致。', R(r, 'loop'), true)
    }
    if (key && r === 'R17') {
      const pass = ctx.scene >= 2
      for (const [k, rule] of Object.entries(rules)) {
        if (matches(`${k} ${rule.join(' ')}`, key) || (key === '撤回' && k === 'C02'))
          hit(rule[0], `${k} · ${rule[3]}`, ruleUrl(k, 'results'), key === normalize(k) || key === rule[0])
      }
      if (/^(手机(端)?|手机(端)?(实测|验收|二次确认|撤回)|二次确认(手机|失败)|误撤|手机误撤)$/.test(key)) {
        hit('二次确认 · 手机端', pass ? '独立复验通过，可回看首轮失败。' : ctx.scene ? '修复后待独立复验。' : '点撤回后没有展示确认框。', ruleUrl('C02', 'mobile'), true)
      }
      if (/^(手机(端)?)?(首轮失败|失败|实测失败|没通过|未通过|不通过|验收失败)$/.test(key.replace(/为什么|为何/g, ''))) {
        hit('手机端首轮失败', pass ? '历史记录 T06 · 已由 T08 独立复验通过。' : 'T06 · 没有展示申请编号，无法取消。', evidenceUrl('mobile', 'T06', 'actual'), true)
      }
      if (['流程图', '撤回流程', '撤回流程图', '功能流程图'].includes(key))
        hit('撤回流程', 'V1 · 查看每步规则，试走撤回流程。', R(r, 'flow'), true)
      if (['任务', '任务清单', '开发任务', '还有哪些任务没有完成'].includes(key))
        hit('本需求的任务', '查看八项任务的处理人和进展。', R(r, 'tasks'), true)
      if (['验收', '验收明细', '验收结果', '测试结果'].includes(key))
        hit('验收明细', '按业务规则查看两端实测结果和证据。', R(r, 'acceptance'), true)
      if (['影响范围', '这次改动影响哪些功能', '涉及功能'].includes(key))
        hit('影响的功能与现行依据', '查看本次改动关联的功能。', R(r, 'scope'), true)
      if (['归档', '归档条件', '归档预览', '距离归档还差什么'].includes(key))
        hit('整项归档预览', '查看交付证据、剩余条件和拟合入的改动。', archiveUrl('gate'), true)
      tasks.forEach(([name,,desc], i) => {
        const id = taskId(i)
        if (normalize(id) === key || (matches(name, key) && key.length >= 3))
          hit(`${id} ${name}`, desc, R(r, id), normalize(id) === key || name === key)
      })
      if (!version && ['30', '30 分钟', '分钟', 'v2', '二次确认', '时限', '撤回'].some(k => matches(k, key)))
        hit('V2 · 下版草案', '30 分钟内可撤回，仍需二次确认。未采用。', R(r, 'overview', { v: 'V2' }), ['v2', '30', '30分钟'].includes(key))
      if (!version && ['v0', '原话'].includes(key))
        hit('V0 · 历史版本', '最初的撤回想法。', R(r, 'overview', { v: 'V0' }), true)
    }
    if (key && r === 'R19') {
      if (matches('待审 24 小时 超时 提醒条件 当前审核员 站内', key))
        hit('提醒条件', '满 24 小时，仍待审时提醒当前审核员一次。', R(r, 'rule'), ['24', '24小时', '提醒条件'].includes(key))
      if (['验收', '验收条件', '验收用例', '确认用例'].includes(key))
        hit('验收条件', '核对计时、改派、办结和重复触发。', R(r, 'cases'), true)
      if (['开工', '范围', '开工范围', '这次开工包含什么'].includes(key))
        hit('范围与开工', '本轮只做待审计时和站内单次提醒。', R(r, 'permission'), true)
    }
    if (key && r === 'R18' && matches('补件 计时起点 重提 退回 原单号 时长', key))
      hit('计时起点', '按首次提交还是重新提交计算？', R(r, 'timing'), key === '计时起点')
    if (!match && !bits.length)
      continue
    const preferred = bits.find(b => b.exact) || (!match && bits.length === 1 ? bits[0] : null)
    const attr = primary => primary ? 'data-default="true"' : ''
    const head = link(R(r), `<b>${r} ${item.name}</b>${badge('V1')}${badge(item.status, item.color)}<small>${groupNames[item.group]} · ${item.goal}</small>`, 'hit-head', attr(!preferred))
    const children = bits.map(b => link(b.url, `<b>${b.title}</b><small>${b.desc}</small>${icon('arrow')}`, 'match', attr(b === preferred)))
    results.push(`<section class="hit-group">${head}${children.join('')}</section>`)
  }
  return results.join('')
}
function searchProject(term, raw) {
  let content = projectShortcuts(term)
  if (term.includes('撤回') || term === '撤销') {
    content = link(featureUrl('query', 'withdraw'), '<b>1.8 未提供自行撤回</b><small>店长可查询本人申请。线上情况待核实。</small>', 'hit-head')
  }
  else if (/线上|部署|运行证据/.test(term)) {
    content = link(P('versions', '', 'deploy'), '<b>线上情况待核实</b><small>缺少目标环境的部署与运行记录。</small>', 'hit-head')
  }
  else if (/代查|其他门店|跨店/.test(term)) {
    content = link(featureUrl('query', 'conditions'), '<b>现行规则不允许跨店代查</b><small>仅限本人在本店提交的申请。</small>', 'hit-head')
  }
  else if (!content) {
    for (const [f, data] of Object.entries(features)) {
      const m = modules[moduleFor(f)]
      if (matches(data.join(' ') + m[0] + m[1], term))
        content += link(featureUrl(f), `<b>${data[0]}</b>${badge('1.8', 'blue')}<small>${m[0]} · ${data.slice(1).find(t => matches(t, term)) || data[1]}</small>`, 'hit-head')
    }
  }
  return (content || '<p>现行说明 1.8 未找到匹配条目，不能据此判断是否允许。</p>') + go(address('requirements', { q: raw }), `到需求中心搜「${esc(raw)}」`, 'text-link cross')
}
function keepImpact(container) {
  if (!ctx.project || !impact || ctx.invalid || ctx.empty)
    return
  container.querySelectorAll('a[href^="/project"]').forEach((a) => {
    const u = new URL(a.href)
    u.searchParams.set('impact', '1')
    a.href = u
  })
}
function updateResults() {
  const raw = modal.querySelector('input').value.trim()
  const input = raw.normalize('NFKC').toLowerCase().replace(/[?。!]+$/, '').trim()
  const term = normalize(input)
  const out = modal.querySelector('.search-body')
  if (!term) {
    out.innerHTML = `<small>试试这些关键词</small><div class="chips">${(ctx.project ? ['查询申请', '补件', '处理时长', '撤回', '系统架构图', '查询申请 时序图'] : ['R17', '二次确认', '撤回', '计时起点', '超时提醒', 'R18 逻辑闭环']).map(t => btn('term', t, 'chip')).join('')}</div>`
  }
  else {
    out.innerHTML = (ctx.project ? searchProject(term, raw) : searchReq(input)) || '<p>全部需求中没有匹配结果。请换个业务词或编号。</p>'
  }
  keepImpact(out)
  const primary = out.querySelector('[data-default]') || out.querySelector('.hit-head')
  if (primary)
    primary.classList.add('primary-hit')
  out.scrollTop = 0
}
function openSearch(value = '', saved = null) {
  if (ctx.invalid || ctx.empty)
    return
  dialog('search', ctx.project ? '星禾门店运营 · 现行说明 1.8' : '当前项目 · 全部需求', `<div class="search-field">${icon('search', 20)}<input type="search" placeholder="${ctx.project ? '搜索现行功能' : '搜索产品需求、规则或编号'}" aria-label="${ctx.project ? '搜索现行功能' : '搜索产品需求'}" maxlength="80" value="${esc(value)}"></div><div class="search-body" aria-live="polite"></div>`, 'search-dialog')
  const input = modal.querySelector('input')
  input.oninput = updateResults
  input.onkeydown = (e) => {
    if (e.isComposing)
      return
    if (e.key === 'Enter')
      modal.querySelector('.primary-hit')?.click()
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      const items = modal.querySelectorAll('.search-body a')
      if (items.length) {
        e.preventDefault()
        const first = modal.querySelector('.primary-hit') || items[0]
        ;(e.key === 'ArrowDown' ? first : items[items.length - 1]).focus()
      }
    }
  }
  updateResults()
  input.focus()
  if (saved) {
    modal.querySelector('.search-body').scrollTop = saved.sy
    const hit = saved.hit ? [...modal.querySelectorAll('.search-body a')].find(a => a.href === saved.hit) : modal.querySelectorAll(focusables)[saved.sf]
    hit?.focus({ preventScroll: true })
  }
}
function updateScene(n, external = false) {
  const point = stateOf()
  scene = n
  let persistent = true
  if (!embedded && !external) {
    try {
      localStorage.setItem(key, String(n))
    }
    catch { persistent = false }
  }
  if (embedded && window.frameElement)
    window.frameElement.dataset.scene = String(n)
  if (external && ctx.project && !impact) {
    ctx.scene = scene
    return
  }
  render(point)
  if (!external) {
    const origin = point.focusId === 'scene-dialog' ? app.querySelector('.sample') : document.getElementById('scene')
    origin?.focus({ preventScroll: true })
  }
  if (!persistent)
    message('已切换示例。浏览器未开放存储，刷新后将恢复默认进度。')
  else if (!external)
    message(['已恢复首轮实测失败', '已修复，待复验。原缺口仍保留', '复验通过，等待整项独立复核', '整项复核通过。R17 已移至待归档'][n])
}
function changeList(next, selector) {
  filters = { ...filters, ...next }
  const y = scrollY
  render(null, y)
  app.querySelector(selector)?.focus({ preventScroll: true })
  save()
}
let tooltipTarget
function hideTip() {
  hint.hidden = true
  tooltipTarget = null
}
function tip(el) {
  const text = el.dataset.tip || el.dataset.focusTip
  if (!text)
    return
  tooltipTarget = el
  hint.textContent = text
  hint.hidden = false
  const r = el.getBoundingClientRect()
  const left = Math.min(innerWidth - hint.offsetWidth - 10, Math.max(10, r.left + Math.min(90, r.width / 2) - hint.offsetWidth / 2))
  hint.style.left = `${left}px`
  hint.style.top = `${r.top > hint.offsetHeight + 18 ? r.top - hint.offsetHeight - 8 : Math.min(innerHeight - hint.offsetHeight - 10, r.bottom + 8)}px`
}
async function copy(text, sharing) {
  try {
    await navigator.clipboard.writeText(text)
    message(sharing ? '已复制当前版本的链接' : '已复制。示例状态不变。')
  }
  catch {
    dialog('copy', '选择文字复制', `<textarea readonly>${esc(text)}</textarea>`)
    modal.querySelector('textarea').select()
  }
}
document.addEventListener('click', (e) => {
  const a = e.target.closest('a[href]')
  if (a && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey && !e.button && a.origin === location.origin) {
    e.preventDefault()
    const snapshot = a.dataset.switch && !ctx.empty ? memo[a.pathname] : null
    navigate(a.href, a, snapshot)
    return
  }
  if (e.target === modal) {
    const r = modal.getBoundingClientRect()
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom)
      dismiss(true)
  }
  const b = e.target.closest('[data-action]')
  if (!b)
    return
  const action = b.dataset.action
  switch (action) {
    case 'back':
      history.back()
      break
    case 'search':
      openSearch()
      break
    case 'dismiss':
      dismiss(true)
      break
    case 'term':
      modal.querySelector('input').value = b.textContent
      updateResults()
      modal.querySelector('input').focus()
      break
    case 'impact':{
      impact = !impact
      const u = new URL(location.href)
      if (impact)
        u.searchParams.set('impact', '1')
      else
        u.searchParams.delete('impact')
      if (u.hash === '#impact')
        u.hash = ''
      history.replaceState({ ...history.state, lw: null }, '', u)
      render(null, impact ? scrollY : 0)
      app.querySelector('.toggle')?.focus({ preventScroll: true })
      save()
      break
    }
    case 'group':
      changeList({ group: b.dataset.group }, `[data-group="${b.dataset.group}"]`)
      break
    case 'reset':
      changeList({ area: '', phase: '', mine: false }, '.tab[aria-pressed=true]')
      break
    case 'show-pending':
      changeList({ ...defaultFilters, group: 'pending' }, '.tab[aria-pressed=true]')
      break
    case 'blocked':
      tip(b)
      break
    case 'chooser':
      dialog('chooser', '选择项目', `<div class="padded">${link(ctx.project ? P() : R(), '<b>星禾门店运营</b><small>示例数据 · 现行说明 1.8</small>', 'hit-head')}${link(address(ctx.project ? 'project' : 'requirements', { project: 'empty' }), '<b>查看无资料状态</b><small>首次使用，尚无现行说明</small>', 'hit-head')}</div>`)
      break
    case 'prepare':
      dialog('prepare', '如何准备资料？', '<div class="padded"><p>先整理业务角色、现有流程、权限与例外，由本人核实现状。老项目可从已认可的事实开始，无需补造历史需求。</p></div>')
      break
    case 'example':
      dialog('example', '星禾门店运营 · 示例数据', `<div class="padded"><p>这是本地可点击样例。问题与答案已预置，未连接模型或真实项目。点击和复制不会发起审批、写入业务、发送通知或归档。</p>${!ctx.project && !ctx.empty && !ctx.invalid ? scenePicker(scene).replace('id="scene"', 'id="scene-dialog"') : ''}</div>`)
      break
    case 'retry':
      navigate(ctx.project ? P() : R(), b)
      break
    case 'copy':
      copy(b.dataset.copy, false)
      break
    case 'share':
      copy(location.href, true)
      break
    case 'start-walk':
    case 'confirm-demo':
    case 'cancel-demo':{
      const step = action === 'start-walk' ? 'start' : action === 'cancel-demo' ? 'canceled' : 'success'
      dialog('walk', '试走撤回流程', walkthrough('normal', step), 'walk-dialog')
      modal.querySelector('h3').focus({ preventScroll: true })
      break
    }
    case 'walk':{
      const next = walkthrough(b.dataset.case, b.dataset.step)
      modal.querySelector('.walk-body').outerHTML = next
      modal.querySelector('h3').focus()
      break
    }
  }
})
document.addEventListener('change', (e) => {
  const { id, value, checked } = e.target
  if (['area', 'phase', 'order', 'mine'].includes(id))
    changeList({ [id]: id === 'mine' ? checked : value }, `#${id}`)
  if (id === 'scene' || id === 'scene-dialog')
    updateScene(Number(value))
  if (id === 'version') {
    const sections = ['overview', 'flow', 'reviews', 'tasks', 'acceptance', 'sources', 'scope']
    let target = location.hash.slice(1)
    if (/^T0[1-8]$/.test(target))
      target = 'tasks'
    if (['cases', 'review-all'].includes(target))
      target = 'acceptance'
    if (['state', 'loop', 'state-raw', 'loop-raw'].includes(target))
      target = 'reviews'
    if (!sections.includes(target))
      target = ''
    navigate(R('R17', target, { v: value }), e.target)
  }
})
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape')
    hideTip()
  if (dialogType === 'search' && e.target.closest('.search-body a') && ['ArrowDown', 'ArrowUp'].includes(e.key)) {
    e.preventDefault()
    const choices = [...modal.querySelectorAll('.search-body a')]
    const next = choices.indexOf(e.target) + (e.key === 'ArrowUp' ? -1 : 1)
    ;(choices[next] || modal.querySelector('input')).focus()
  }
  const searchKey = (e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k'
  const shortcut = e.key === '/' && !e.target.closest('input:not([type="checkbox"]),select,textarea')
  if (!modal.open && !e.isComposing && (searchKey || shortcut)) {
    e.preventDefault()
    openSearch()
  }
})
modal.addEventListener('cancel', (e) => {
  e.preventDefault()
  dismiss(true)
})
document.addEventListener('pointerdown', (e) => {
  if (tooltipTarget && !tooltipTarget.contains(e.target))
    hideTip()
})
document.addEventListener('pointerover', (e) => {
  const target = e.target.closest('[data-tip]')
  if (target && !modal.open && e.pointerType !== 'touch')
    tip(target)
})
document.addEventListener('focusin', (e) => {
  const target = e.target.closest('[data-tip],[data-focus-tip]')
  if (target && !modal.open && target.matches(':focus-visible'))
    tip(target)
})
for (const evt of ['pointerout', 'focusout']) {
  document.addEventListener(evt, (e) => {
    if (tooltipTarget?.contains(e.target) && !tooltipTarget.contains(e.relatedTarget))
      hideTip()
  })
}
for (const evt of ['scroll', 'resize']) {
  window.addEventListener(evt, () => {
    if (!tooltipTarget || hint.hidden)
      return
    const r = tooltipTarget.getBoundingClientRect()
    if (r.bottom < 0 || r.top > innerHeight || !tooltipTarget.matches(':hover,:focus-visible'))
      hideTip()
    else tip(tooltipTarget)
  }, { passive: true })
}
window.addEventListener('popstate', e => render(e.state?.lw))
window.addEventListener('pagehide', () => save())
window.addEventListener('storage', (e) => {
  if (!embedded && e.key === key && [0, 1, 2, 3].includes(+e.newValue))
    updateScene(+e.newValue, true)
})
render(history.state?.lw)
