;(() => {
  'use strict'
  const $ = id => document.getElementById(id)
  const main = $('content')
  const topbar = $('top')
  const search = $('search')
  const query = $('query')
  const esc = value =>
    String(value ?? '').replace(
      /[&<>"']/g,
      s =>
        ({
          '&': '&amp;',
          '<': '&lt;',
          '>': '&gt;',
          '"': '&quot;',
          '\'': '&#39;',
        })[s],
    )
  const icons = {
    grid: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
    list: 'M8 5h13M8 12h13M8 19h13M3 5h.5M3 12h.5M3 19h.5',
    folder: 'M2.5 6a2 2 0 0 1 2-2H10l2 3h7.5a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-15a2 2 0 0 1-2-2zM3 10h18',
    search: 'M17.5 10a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0ZM16 16l5 5',
    right: 'm9 6 6 6-6 6',
    next: 'M3 12h17m-7-7 7 7-7 7',
    back: 'M20 12H4m7-7-7 7 7 7',
    flow: 'M4 3h7v6H4zM13 15h7v6h-7zM7.5 9v6q0 3 3 3H13M16 3l4 4-4 4M20 7h-5',
    state: 'M16 6h5V1M21 6a10 10 0 0 0-17 2M8 18H3v5M3 18a10 10 0 0 0 17-2M9 12l2 2 4-4',
    system: 'M9 3h6v5H9zM2 16h6v5H2zM16 16h6v5h-6zM12 8v4M5 16v-4h14v4',
    users:
      'M13 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM2 21v-2a6 6 0 0 1 6-6h2a6 6 0 0 1 6 6v2M17 4a4 4 0 0 1 0 7M19 14q3 1 3 6',
    clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 7v5l3 2',
    check: 'm4 12 5 5L20 6',
    lock: 'M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3M12 14v3',
    alert: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 7v6m0 3v.2',
    doc: 'M5 2h9l5 5v15H5zM14 2v6h5M9 12h6m-6 4h5',
    layers: 'm2 7 10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',
    code: 'm8 6-6 6 6 6m8-12 6 6-6 6M14 3l-4 18',
    chart: 'M4 20V10m8 10V4m8 16v-7',
    box: 'm12 2 9 5v10l-9 5-9-5V7l9-5Zm0 20V12L3 7m9 5 9-5M7 5l9 5',
    flag: 'M5 22V4c6-5 9 5 15 0v10c-6 5-9-5-15 0',
    pin: 'm12 3 2.8 5.7 6.3.9-4.6 4.5 1.1 6.3-5.6-3-5.6 3 1.1-6.3-4.6-4.5 6.3-.9Z',
    target: 'M21 12a9 9 0 1 1-9-9M17 12a5 5 0 1 1-5-5m0 5 9-9m-4 0v4h4',
    branch: 'M4 3v11q0 4 4 4h11m-4-4 4 4-4 4',
  }
  const icon = (name, size = 18) =>
    `<svg class="icon" aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[name] || icons.doc}"/></svg>`
  const logo
    = '<svg class="logo" viewBox="0 0 36 36" aria-hidden="true"><path fill="#2655f5" d="m18 1 15 8.6-7.3 4.2L18 9.4l-7.7 4.4L3 9.6zM3 12l7.3 4.2v8.3L18 29l7.7-4.5v-8.3L33 12v16L18 36 3 28z"/><path fill="#58b7ff" d="m18 12 6.1 3.5-6.1 3.6-6.1-3.6zM12 18l5 3v5l-5-3zm12 0-5 3v5l5-3z"/></svg>'
  const stageLabels = {
    history: '历史记录',
    pending: '未开始',
    active: '进行中',
    blocked: '待处理',
    delivered: '已交付',
    archived: '已归档',
    deferred: '已延期',
  }
  const kindLabels = {
    client: '前端',
    service: '服务端',
    product: '产品资料',
    project: '项目记录',
    card: '历史需求',
    design: '设计稿',
    code: '源码',
    evidence: '实测记录',
  }
  const auditNames = { state: '状态机', logic: '前后端逻辑闭环' }
  const auditStatus = { pass: '通过', fail: '不通过', pending: '待审核', stale: '待复审' }
  const reviewStage = {
    'requirements': '需求审核',
    'archive-prd': '需求说明归档复核',
    'archive-ui': '原型归档复核',
    'archive-requirement': '整项需求归档复核',
  }
  const adoptedChanges = r => (r.draft ? r.drafts : r.versions).at(-1)?.changes || []
  const resultLabel = { pass: '通过', fail: '失败', unknown: '未验证' }
  const graphTabs = [
    ['flow', '业务流程'],
    ['state', '状态变化'],
    ['system', '系统架构'],
    ['users', '角色分工'],
  ]
  const tone = status =>
    ['已满足', '通过', '已归档', '整项已归档', '已交付', '可读'].includes(status)
      ? 'good'
      : ['存在缺口', '不通过', '失败', '不可读', '待处理'].includes(status)
          ? 'bad'
          : ['待复审', '待审核', '待收讫', '待确认', '部分完成', '已延期'].includes(status)
              ? 'warn'
              : status === '进行中'
                ? 'info'
                : ''
  const badge = label => `<span class="badge ${tone(label)}">${esc(label)}</span>`
  const link = (href, text, cls = '') =>
    `<a class="${cls}" href="#${esc(href)}">${esc(text)}${icon('right', 15)}</a>`
  const section = (title, body, extra = '', cls = '') =>
    `<section class="panel ${cls}"><div class="section-title"><h2>${esc(title)}</h2>${extra}</div>${body}</section>`
  const empty = text => `<div class="empty">${esc(text)}</div>`
  const date = raw => esc((raw || '').slice(0, 10).replace(/-/g, '.'))
  const options = (items, current) =>
    items
      .map(
        ([id, label]) => `<option value="${esc(id)}" ${current === id ? 'selected' : ''}>${esc(label)}</option>`,
      )
      .join('')
  const select = (key, title, items, current) =>
    `<select data-filter="${key}" aria-label="${esc(title)}" title="${esc(title)}">${options(items, current)}</select>`
  const group = (items, none = '暂无记录') =>
    items.length ? `<div class="items">${items.join('')}</div>` : empty(none)
  const item = (route, title, note = '', tail = '', symbol = 'doc') => `<a class="item" href="#${esc(route)}">
    ${icon(symbol)}<span><b>${esc(title)}</b>${note ? `<small>${esc(note)}</small>` : ''}</span>${tail}${icon('right', 16)}</a>`
  const pair = (label, value, cls = '') =>
    value ? `<div class="pair ${cls}"><dt>${esc(label)}</dt><dd>${esc(value)}</dd></div>` : ''
  const tip = (label, why) =>
    `<span class="tooltip" tabindex="0" aria-label="${esc(`${label}。${why}`)}"><button type="button" disabled>${icon('lock', 14)}${esc(label)}</button><span role="tooltip">${esc(why)}</span></span>`
  const byId = rows => new Map(rows.map(r => [r.id, r]))
  const hiddenReference = '〔引用超出所选范围或已失效〕'
  const readableText = text => text && !text.includes(hiddenReference)
  const shown = (value, gap = '') => value === hiddenReference ? gap : value?.replaceAll(hiddenReference, '（资料待核对）')
  let data, files, sources, features, demands, tasks, citations, flows, snapshot, searchItems
  let parts = []
  let params
  let current = ''
  let generation = 0
  let checking
  let active
  let imageUrl
  let diagrams = 0
  let renderedVisit
  const positions = new Map()
  const bookmarks = new Map()
  let hiddenPins = []
  let lookupId = 0
  const findFlow = feature => data.flows.find(f => f.feature === feature)
  const idsOf = (items, ids) => ids.map(k => items.get(k)).filter(Boolean)
  const forFeature = id =>
    data.requirements.filter(r => r.features.includes(id) || r.clauses.some(c => c.feature === id))
  const forTask = (t, id) => t.features.includes(id) || t.rounds.some(r => r.features?.some(f => f.id === id))
  // A citation can open the selected record, but cannot assign it to a
  // requirement. An unverified mention never supplies a link or progress.
  const clauseRefs = (r, c) => data.taskReferences[r.id][c.id]
  const refsFor = (r, feature) => r.clauses.filter(c => !feature || c.feature === feature).map(c => clauseRefs(r, c))
  function taskScope(refs) {
    const ids = [...new Set(refs.flatMap(ref => ref.ids))]
    return {
      available: idsOf(tasks, ids),
      missing: ids.filter(id => !tasks.has(id)),
      pending: [...new Set(refs.flatMap(ref => ref.pending))],
    }
  }
  const scopeFor = (req, feature) => taskScope(data.requirements
    .filter(r => !req || r.id === req)
    .flatMap(r => refsFor(r, feature)))
  const citationNote = '条款引用 · 任务归属待核对'
  const disputed = r => Boolean(r.conflict) || r.clauses.some(c => c.conflict)
  const checked = r => !disputed(r) && r.state === 'pass' && r.logic === 'pass'
  const inProgress = r => data.requirementProgress[r.id] === '进行中'
  const front = (title) => {
    document.title = `${title} · ${data.title}`
    return title
  }
  const header = (title, controls = '', desc = '') =>
    `<div class="heading"><div class="title"><h1>${esc(front(title))}</h1>${controls}</div>${desc ? `<p>${esc(desc)}</p>` : ''}</div>`
  const crumb = (parent, label, detail = '') =>
    `<div class="crumb"><button data-back type="button">${icon('back', 16)}返回</button><a href="#${esc(parent)}">${esc(label)}</a>${detail ? `${icon('right', 13)}<span>${esc(detail)}</span>` : ''}<button class="bookmark" data-pin aria-label="收藏本页" aria-pressed="${bookmarks.has(current)}">${icon('pin', 17)}<span>${bookmarks.has(current) ? '已收藏' : '收藏'}</span></button></div>`
  const tabs = (links, sel) =>
    `<nav class="tabs">${links
      .map(
        ([route, label, count]) =>
          `<a href="#${esc(route)}" ${sel === route ? 'aria-current="page"' : ''}>${esc(label)}${count == null ? '' : `<small>${count}</small>`}</a>`,
      )
      .join('')}</nav>`
  const withParam = (key, val) => {
    const p = new URLSearchParams(params)
    // Object IDs are case-sensitive and may literally be "all".
    if (val && (val !== 'all' || key === 'req' || key === 'feature'))
      p.set(key, val)
    else p.delete(key)
    return parts.join('/') + (p.size ? `?${p}` : '')
  }

  function navigation() {
    const sectionKey = ['risk', 'change'].includes(parts[0])
      ? 'progress'
      : ['req', 'clause', 'review', 'record'].includes(parts[0])
          ? 'requirements'
          : parts[0] === 'task'
            ? 'tasks'
            : ['overview', 'features', 'feature', 'step', 'flow', ''].includes(parts[0])
                ? 'overview'
                : parts[0]
    topbar.innerHTML = `<div class="bar"><a class="brand" href="#overview" title="${esc(data.title)}">${logo}<b>${esc(data.title)}</b></a>
      <nav aria-label="项目导航">${[
    ['overview', '业务地图'],
    ['progress', '项目进展'],
    ['requirements', '需求中心'],
    ['tasks', '任务中心'],
  ]
    .map(([id, name]) => `<a href="#${id}" ${sectionKey === id ? 'aria-current="page"' : ''}>${name}</a>`)
    .join('')}</nav>
      <div class="actions"><button type="button" data-search aria-label="搜索项目">${icon('search', 19)}<span>搜索项目</span><kbd>⌘ K</kbd></button>
      <a class="favorite" href="#saved" aria-label="本次收藏" title="本次收藏">${icon('pin', 20)}</a>
      <a href="#sources" class="folder" title="项目资料" aria-label="项目资料">${icon('folder', 20)}<span>项目资料</span></a></div></div>`
  }

  function refView(ref, label = '') {
    if (!ref)
      return ''
    if (ref.sourceText)
      return `<p>${esc(label)} · ${esc(ref.sourceText)}</p>`
    const f = files.get(ref.file)
    if (!f)
      return `<span class="break">${icon('alert', 15)}${esc(ref.note || '缺少定位依据')}</span>`
    const src = sources.get(f.source)
    const where = ref.line ? ` · L${ref.line}` : ''
    return `<div class="ref"><a href="#file/${f.key}/${ref.line || 0}">${icon(f.kind === 'code' ? 'code' : 'doc', 16)}
      <span>${esc(label || src.label)} · ${esc(f.title)}${where}</span>${icon('right', 14)}</a>
      ${ref.note ? `<small class="issue">${esc(ref.note)}${ref.oldLine ? ` · 原 L${ref.oldLine}` : ''}${ref.previous ? ` · ${esc(ref.previous.slice(0, 10))}` : ''}</small>` : ''}
      ${(ref.candidates || []).map(n => link(`file/${f.key}/${n}`, `候选位置 L${n}`)).join('')}</div>`
  }

  function sourceView(row) {
    return (row.sourceText ? `<p>原始口径 · ${esc(row.sourceText)}</p>` : refView(row.source))
      + refView(row.proof, '补录证明') + refView(row.proofReceipt, '执行回执')
  }
  const sourceRefs = row => [row.source, row.proof, row.proofReceipt]
  const disputeView = (r, context = '') => disputed(r)
    ? `<p class="issue">${esc(context)}业务规则待确认 · ${esc(shown(r.conflict, '请核对所选资料') || '验收条款存在争议')}。${context ? '整项需求' : ''}暂停执行。请先核对原件、补正需求并独立复审。</p>`
    : ''
  const requirementHold = r => disputeView(r, `需求 ${r.id} 的`)
  const historyRow = (r, x) =>
    item(
      `record/${r.id}/${x.id}`,
      x.title,
      x.detail,
      badge(x.supersededBy.length ? '已订正' : '历史记录'),
      'clock',
    )
  const clauseRow = (r, c) =>
    item(`clause/${r.id}/${c.id}`, c.title, c.targets.join(' · '), badge(c.status), 'target')
  const clauseParents = rows => [...new Set(rows.map(([r]) => r))]
  const relatedClauses = (rows, parents = clauseParents(rows)) =>
    parents.map(requirementHold).join('') + group(rows.map(([r, c]) => clauseRow(r, c)))
  const failedClauses = () =>
    data.requirements
      .flatMap(r => r.clauses.map(c => ({ r, c })))
      .filter(({ c }) => Object.values(c.outcomes).includes('fail'))
  function failurePanel(rows, limit) {
    const links = rows.slice(0, limit).map(({ r, c }) => {
      const failed = Object.keys(c.outcomes).filter(target => c.outcomes[target] === 'fail')
      return item(
        `clause/${r.id}/${c.id}`,
        c.title,
        `${r.id} · ${failed.join('、')}实测失败`,
        badge(c.status),
        'alert',
      )
    })
    return section(
      '实测发现的缺口',
      group(links, '当前没有登记实测失败。未验证的条款仍需核对。'),
      limit ? link('progress', '全部待核对', 'subtle') : '',
      'failures',
    )
  }
  // A role listed by the project need not participate in the selected flow.
  function assignments(flow) {
    const roles = new Map()
    function add(values, route, title) {
      for (const name of (values || '').split('、')) {
        const role = name.trim()
        if (!role || role === hiddenReference)
          continue
        if (!roles.has(role))
          roles.set(role, new Map())
        if (route)
          roles.get(role).set(route, title)
      }
    }
    if (!flow)
      data.roles.forEach(role => add(role))
    for (const f of flow ? [features.get(flow.feature)] : data.features)
      add(f.role, `feature/${f.id}`, f.title)
    for (const f of flow ? [flow] : data.flows)
      f.steps.forEach((s, i) => add(s.actor, `step/${f.id}/${i}`, `${f.title} · ${s.title}`))
    return roles
  }
  function ongoingRequirements(visibleActions) {
    const rows = data.requirements.filter(inProgress)
    // A decision or review may already link to this card in the same row.
    const first = rows.find(r => !visibleActions.includes(`req/${r.id}`))
    const preview = first
      ? `<a href="#req/${esc(first.id)}"><span class="preview">${esc(`${first.id} · ${first.title}`)}</span>${icon('right', 15)}</a>`
      : rows.length ? `<span class="preview">${esc(rows.map(r => r.id).join('、'))}</span>` : ''
    const list = rows.length ? link('requirements?stage=active', `查看 ${rows.length} 项`, 'subtle') : '暂无记录'
    return `<div class="ongoing"><b>进行中需求</b><span>${preview}${list}</span></div>`
  }
  function nextActions(compact) {
    const decisions = []
    const reviews = []
    const revisions = []
    const optional = []
    function classify(r, route) {
      if (disputed(r)) {
        decisions.push([route, `${r.id} · 确认业务规则`, r.title])
      }
      else if (!r.legacy && !checked(r)) {
        reviews.push([route, `${r.id} · ${r.title}`, auditSummary(r)])
      }
      else {
        const design = r.solutions?.find(s => s.current)
        if (!design)
          return
        const title = `${r.id} · 技术方案第 ${design.revision} 版`
        if (design.source?.note) {
          const group = design.status === '需修订' ? revisions : optional
          group.push([route, title, design.source.note])
        }
        else if (design.status === '待本人选择') {
          decisions.push([route, title, '确认是否采用，此决定不开工'])
        }
        else if (design.status === '待独立评审') {
          reviews.push([route, title, '由另一架构师会话独立评审'])
        }
        else if (design.status === '需修订') {
          revisions.push([route, title, design.blockers?.length
            ? `采用前须解决 · ${design.blockers.join('、')}`
            : '核对评审问题，修订后重新送审'])
        }
      }
    }
    for (const r of data.requirements)
      classify(r, `req/${r.id}`)
    for (const t of data.tasks) {
      const route = `task/${t.id}`
      const next = t.stages.next || ''
      if (t.goal)
        classify(t.goal, route)
      const plan = t.rounds.at(-1)
      if (t.status === 'blocked' && plan?.planBlocked) {
        revisions.push([route, `${t.id} · 实施方案`, plan.blockers?.length
          ? `开工前须解决 · ${plan.blockers.join('、')}`
          : '开工前须核对实施方案原件'])
      }
      if (t.status === 'delivered' && !t.release && !t.stages.stop)
        optional.push([route, `${t.id} · 继续迭代或选择归档范围`, t.title])
      else if (next.startsWith('等待本人确认 '))
        decisions.push([route, `${t.id} · ${next}`, t.title])
    }
    const rows = [['待本人决定', decisions], ['待独立审核', reviews], ['待修订', revisions], ['可选下一步', optional]]
    if (!compact && rows.every(([, items]) => !items.length))
      return ''
    const ongoing = compact ? ongoingRequirements([decisions[0]?.[0], reviews[0]?.[0], revisions[0]?.[0]]) : ''
    return `<div class="next-actions${compact ? ' compact' : ''}">${ongoing}${rows
      .filter(([, items], i) => items.length || (compact && !i))
      .map(([label, items]) => {
        const visible = compact ? items.slice(0, 1) : items
        return `<div><b>${label}</b><span>${visible.map(([route, title, note]) =>
          compact ? link(route, title) : item(route, title, note)).join('') || '暂无记录'}${
          compact && items.length > 1 ? link('progress', `共 ${items.length} 项`, 'subtle') : ''}</span></div>`
      })
      .join('')}</div>`
  }
  function featureDirectory() {
    // One feature can appear in several modules. Count the registry once.
    const named = data.features.filter(f => readableText(f.title)).length
    const missing = features.size - named
    const summary = missing
      ? `已登记 ${features.size} 个功能，${named} 个名称可见，${missing} 个待核对。`
      : `已登记 ${features.size} 个功能。`
    const modules = data.modules.map((m, i) => {
      const rows = idsOf(features, m.features)
      return {
        index: i,
        title: readableText(m.title) ? m.title : `模块 ${i + 1}`,
        count: m.features.length,
        named: rows.filter(f => readableText(f.title)),
        missing: rows.filter(f => !readableText(f.title)),
      }
    })
    // Keep each original route when moving modules without names to the end.
    modules.sort((a, b) => Number(!a.named.length) - Number(!b.named.length))
    return { modules, summary }
  }
  function overview() {
    const p = data.progress
    const roles = [...assignments().keys()]
    const mode = graphTabs.some(([k]) => k === parts[1]) ? parts[1] : 'flow'
    const flow = flows.get(parts[2]) || findFlow(data.focus)
    const focus = features.get(flow?.feature || data.focus)
    const stat = (href, ico, name, value, sub, cls = '') => `<a href="#${href}" class="metric ${cls}">
        <div>${icon(ico, 17)}${name}</div><strong>${value}</strong><small>${sub}</small>${icon('right', 16)}</a>`
    const sourceCount = data.sources.filter(s => s.count).length
    const switches = graphTabs
      .map(
        ([key, title]) =>
          `<a href="#overview/${key}/${esc(flow?.id || '')}" ${key === mode ? 'aria-current="page"' : ''}>${icon(key, 16)}${title}</a>`,
      )
      .join('')
    const alerts = failedClauses()
    const { missing, pending } = scopeFor()
    const warning = [
      missing.length && `缺少 ${missing.length} 项任务原件`,
      pending.length && `${pending.length} 项任务引用待核对`,
    ].filter(Boolean).join(' · ')
    const taskNote = warning || (p.total ? '已交付 / 总任务' : p.history ? `${p.history} 条历史记录` : '还未拆分任务')
    const metrics = `<div class="metrics">
      ${stat('features', 'layers', '业务功能', features.size, `${data.modules.length} 个模块`)}
      ${stat('requirements', 'doc', '需求记录', demands.size, '查看需求清单')}
      ${stat('tasks', 'chart', '任务进度', p.total ? `${p.done}<em> / ${p.total}</em>` : missing.length ? '待补' : pending.length ? '待查' : '—', taskNote, warning ? 'attention' : '')}
      ${stat('progress', 'flag', '待核对', data.risks.length, alerts.length ? `含 ${alerts.length} 条实测失败` : '查看原因与依据', alerts.length ? 'failure' : data.risks.length ? 'attention' : '')}
      ${stat('sources', 'folder', '资料来源', `${sourceCount}<em> / ${data.sources.length}</em>`, '可读 / 已列出')}
    </div>`
    const { modules, summary } = featureDirectory()
    const shelf = modules
      .map(({ index: i, title, count, named, missing }) => {
        const titles = named.slice(0, 3).map(f => f.title).join(' · ')
        return `<a href="#features/${i}" class="module color-${i % 5}">
        <i>${icon(['box', 'layers', 'target', 'chart', 'system'][i % 5], 19)}</i>
        <span><b>${esc(title)}</b>${titles ? `<small>${esc(titles)}</small>` : ''}
        ${missing.length ? `<small class="scope-note">所选资料中有 ${missing.length} 个名称待核对</small>` : ''}</span>
        <em>${count}</em>${icon('right', 14)}</a>`
      })
      .join('')
    const directory = shelf
      ? section(
          '按模块查找',
          `<small>${summary}</small><div class="modules">${shelf}</div>`,
          link('features', '全部功能', 'subtle'),
          'directory',
        )
      : ''
    const choices = data.flows.map(f => [f.id, f.title])
    if (data.focus && !findFlow(data.focus))
      choices.unshift(['', `${features.get(data.focus).title} · 流程待核实`])
    const selectFlow = choices.length > 1 ? select('flow', '切换业务流程', choices, flow?.id || '') : ''
    const graph = `<section class="panel board"><div class="board-top"><nav aria-label="地图视角">${switches}</nav>${selectFlow}</div>
      ${diagram(mode, flow, focus)}
      ${focus ? `<div class="board-foot"><span>${icon('search', 15)}${esc(focus.title + (focus.id === data.focus ? ` · ${data.why}` : ''))}</span>${link(`feature/${focus.id}`, '查看功能', 'blue')}</div>` : ''}</section>`
    const next = alerts[0]
    const notice = next ? `${next.c.status} · ${next.c.title}` : data.risks[0]
    const update = data.changes[0]
    const quick
      = notice || update
        ? `<div class="quick">
      ${notice ? `<a class="${next ? 'priority' : 'notice-link'}" href="#${next ? `clause/${esc(next.r.id)}/${esc(next.c.id)}` : 'risk/0'}">${icon('flag', 15)}<b>${next ? '优先处理' : '待核对'}</b><span>${esc(notice)}</span>${icon('right', 14)}</a>` : ''}
      ${update ? `<a href="#change/0">${icon('clock', 15)}<b>最近变化</b><span>${esc(update.title)}</span>${icon('right', 14)}</a>` : ''}</div>`
        : ''
    const roleNames = roles.length > 4 ? `角色分工 · ${roles.length} 个角色` : roles.join('、')
    const roleSummary = roles.length
      ? `<a class="role-index" href="#overview/users/${esc(flow?.id || '')}">${icon('users', 16)}<span>${esc(roleNames)}</span>${icon('right', 14)}</a>`
      : link('features', '全部功能', 'subtle')
    return (
      `${header('业务地图', roleSummary, data.summary)
      + metrics
      + nextActions(true)
      + quick
      }<div class="home-grid">${graph}<aside>
        ${alerts.length ? failurePanel(alerts, 2) : riskPanel(3)}
        ${directory}${changesPanel(3)}
       </aside></div>`
    )
  }

  function graphCode(lines) {
    return `<div class="graph" data-graph><pre>${esc(lines.join('\n'))}</pre></div>`
  }
  const cleanLabel = s =>
    String(s || '')
      .replace(/[^\p{L}\p{N} ·、（）_-]/gu, ' ')
      .slice(0, 32)
  function verificationNote(focus) {
    const summary = `本功能${esc(focus.verification)}`
    // The flow detail already lists all direct clauses above the diagram.
    if (parts[0] === 'flow')
      return summary
    const pending = featureChecks(focus.id).clauses.filter(([, c]) => c.status === '未验证')
    if (!pending.length)
      return summary
    const [r, c] = pending[0]
    const label = pending.length > 1 ? '查看首条未验证条款' : '查看未验证条款'
    return summary + link(`clause/${r.id}/${c.id}`, label, 'blue check-clause')
  }
  function diagram(mode, flow, focus) {
    if (mode === 'users') {
      const roles = assignments(parts[0] === 'flow' ? flow : null)
      return roles.size
        ? `<dl class="roles">${[...roles].map(([role, duties]) =>
          `<div><dt>${icon('users', 16)}${esc(role)}</dt><dd>${[...duties].map(([route, name]) => link(route, name)).join('')
          || '<small>项目已列出，具体分工待核实</small>'}</dd></div>`).join('')}</dl>`
        : empty('未提供角色资料，可从所选产品资料继续核对。')
    }
    const verification = focus ? verificationNote(focus) : ''
    const note = focus ? `<p class="muted">${esc(focus.title)} · ${verification}</p>` : ''
    if (!flow) {
      const related = focus ? forFeature(focus.id) : data.requirements
      return (
        `${note
        }<div class="suggestions">${
          focus
            ? item(
                `feature/${focus.id}`,
                focus.title,
                '尚未核实该功能的流程，请补充入口与调用依据。',
                '',
                'target',
              )
            : empty('尚未找到可定位的业务流程。选择产品文档或页面入口后再查看。')
        }
        ${related
          .slice(0, 3)
          .map(d => item(`req/${d.id}`, d.title, d.detail))
          .join('')}</div>`
      )
    }
    if (mode === 'system') {
      const refs = [...sourceRefs(focus), ...focus.refs, ...flow.steps.map(s => s.source)]
      const ids = new Set(refs.map(r => files.get(r?.file)?.source))
      const groups = data.sources.filter(s => ids.has(s.id) && s.kind !== 'card' && s.kind !== 'project')
      if (!groups.length)
        return note + empty('尚未核实该功能的系统来源。')
      return (
        `${note
        + graphCode([
          'flowchart TD',
          `P["${cleanLabel(focus.title)}"]`,
          ...groups.map(
            (s, i) => `P --> N${i}["${cleanLabel(s.label)} · ${cleanLabel(kindLabels[s.kind] || s.kind)}"]`,
          ),
        ])
        }<div class="graph-links">${groups.map(s => link(`sources/${s.id}`, `${s.label} · ${s.status}`)).join('')}</div>`
      )
    }
    if (mode === 'state' && flow) {
      const states = new Map()
      const lines = ['flowchart TD']
      const id = (s) => {
        if (!states.has(s))
          states.set(s, `S${states.size}`)
        return states.get(s)
      }
      flow.steps.forEach((step) => {
        const a = step.from
        const b = step.to
        if (a && b)
          lines.push(`${id(a)}["${cleanLabel(a)}"] -->|${cleanLabel(step.title)}| ${id(b)}["${cleanLabel(b)}"]`)
      })
      if (lines.length === 1)
        return note + empty('还没有可核对的状态变化。')
      return (
        `${note
        + graphCode(lines)
        }<div class="graph-links">${flow.steps.map((s, i) => link(`step/${flow.id}/${i}`, s.title)).join('')}</div>`
      )
    }
    return `<div class="route-map"><div class="route-name"><h2>${esc(flow.title)}</h2><span>${icon('code', 15)}<span>流程来自代码观察 · ${verification}</span></span></div>
      <ol class="steps">${flow.steps
    .map(
      (s, i) => `<li><a class="node" href="#step/${esc(flow.id)}/${i}">
        <em>${String(i + 1).padStart(2, '0')}</em><span><small>${esc(s.actor || '待核对角色')}</small><b>${esc(s.title)}</b></span>${icon('right', 15)}</a>
        <div class="step-info"><b>${esc(s.to || '结果待核实')}</b><span>${esc(s.exception || s.detail)}</span></div></li>`,
    )
    .join('')}</ol></div>`
  }

  function riskPanel(limit) {
    const risks = data.risks.slice(0, limit)
    return section(
      '待核对',
      risks.length
        ? `<ol class="risks">${risks
          .map(
            (body, i) =>
              `<li><span>${i + 1}</span><a href="#risk/${i}">${esc(body)}${icon('right', 14)}</a></li>`,
          )
          .join('')}</ol>`
        : empty('没有登记待核对项。'),
      limit ? link('progress', '查看全部', 'subtle') : '',
    )
  }
  function changesPanel(limit) {
    return section(
      '最近变化',
      group(
        data.changes.slice(0, limit).map((c, i) => item(`change/${i}`, c.title, c.date, '', 'clock')),
        '尚无变更记录。',
      ),
      limit ? link('progress', '记录', 'subtle') : '',
      'recent',
    )
  }
  const prepareReview = '请产品经理先检查并补齐依据，再由独立需求审核员逐项核对。'
  function taskNext(t) {
    const { next, requirement } = t.stages
    if (next === '补充目标和验收条件')
      return `请产品经理先${next}。`
    const r = t.goal || demands.get(requirement)
    if (t.status === 'blocked' && !t.rounds.length && r?.draft && !r.reviews.length && !r.prototypePending && !disputed(r))
      return `暂停执行。${prepareReview}`
    return next
  }
  function taskGap({ missing, pending }) {
    const lines = [
      missing.length && `<strong>缺少任务原件 · ${esc(missing.join('、'))}</strong><br>请核对所选资料。获准后可补选项目模型 <code>.requirements/panorama/model.json</code>。`,
      pending.length && `<strong>任务引用待核对 · ${esc(pending.join('、'))}</strong><br>请复验执行原件，再核对任务编号和归属。`,
    ].filter(Boolean)
    return lines.length ? `<p class="issue task-gap">${lines.join('<br>')}${link('sources', '查看资料', 'blue')}</p>` : ''
  }
  function citedTasks(scope, linked) {
    const assigned = new Set(linked.map(t => t.id))
    return scope.available.filter(t => !assigned.has(t.id))
  }
  function citationRow(t) {
    return item(`task/${t.id}`, `${t.id} · ${shown(t.title, '任务名称待核对')}`, citationNote, badge(stageLabels[t.status]), 'list')
  }
  function taskPanel(items, scope, none = '此范围还没有关联任务。') {
    const rows = items.map(t =>
      item(`task/${t.id}`, t.title, taskNext(t) || t.detail, badge(stageLabels[t.status]), 'list'),
    )
    rows.push(...citedTasks(scope, items).map(citationRow))
    const gap = taskGap(scope)
    return (rows.length || !gap ? group(rows, none) : '') + gap
  }
  function progressPage() {
    const p = data.progress
    const percent = p.total ? Math.round((p.done * 100) / p.total) : null
    const next = nextActions(false)
    const facts = section(
      '交付进度',
      `<p class="major">${percent === null ? '暂无可核对的交付进度' : `${percent}%`}</p>
      ${percent === null ? '' : `<progress value="${p.done}" max="${p.total}"></progress>`}<p>${p.total ? `共 ${p.total} 项任务，已交付 ${p.done} 项。` : '还没有可计入进度的任务。'}
      ${p.history ? `另有 ${p.history} 条旧记录，保留当时的结果。` : ''}上线与业务验收见各任务证据。</p>
      ${taskGap(scopeFor())}
      <div class="task-counts">${Object.entries(stageLabels)
    .flatMap(([key, label]) => {
      const count = data.tasks.filter(t => t.status === key).length
      return count ? [link(`tasks?stage=${key}`, `${label}  ${count}`)] : []
    })
    .join('')}</div>`,
      link('tasks', '查任务', 'subtle'),
    )
    return (
      `${header('项目进展', link('sources', '核对来源', 'subtle'))
      }<div class="split"><div>${facts}
      ${failurePanel(failedClauses())}
      </div><div>${next ? section('下一步', next) : ''}${riskPanel()}${changesPanel()}</div></div>`
    )
  }
  const fixedRoute = (key, id, rev) => `${(key === 'features' ? 'feature/' : 'req/') + id}/version/${rev}`
  function featureChecks(id) {
    const demandsHere = forFeature(id)
    const clauses = demandsHere.flatMap(r => r.clauses.filter(c => c.feature === id).map(c => [r, c]))
    const choices = demandsHere.filter(r => r.clauses.length)
    const hint = choices.length
      ? '条款未逐条对应到此功能，请打开关联需求查看。'
      : demandsHere.length ? '关联需求尚未列出验收条款。' : '此功能尚未关联需求。'
    return { demandsHere, clauses, choices, hint }
  }
  // Work only with the selected snapshot. A prior name or a flow participant
  // cannot fill a gap in the current feature's name or role.
  const featureLabel = (f, id) => readableText(f.title) ? f.title : `功能名称待核对 · ${id}`
  function featureFields(f) {
    return {
      ...f,
      role: shown(f.role),
      detail: shown(f.detail),
      environment: shown(f.environment),
      baseline: shown(f.baseline),
      sourceText: shown(f.sourceText),
    }
  }
  function featureHeading(f, id, tag) {
    if (readableText(f.title))
      return header(f.title, tag, f.detail)
    front(featureLabel(f, id))
    return `<div class="heading"><div class="title"><h1>功能名称待核对 <small class="feature-number">编号 <code>${esc(id)}</code></small></h1>${tag}</div>
      <div class="feature-gap"><span>所选资料无法确认名称。请用编号核对原件和版本。</span>${link('sources', '核对项目资料', 'blue')}</div>
      ${f.detail ? `<p>${esc(f.detail)}</p>` : ''}</div>`
  }
  function featurePage(record) {
    const f = featureFields(record)
    const { demandsHere, clauses, hint } = featureChecks(f.id)
    const directlyLinked = data.tasks.filter(t => forTask(t, f.id))
      .map(t => ({ ...t, title: shown(t.title, `任务 ${t.id} 名称待核对`), detail: shown(t.detail) }))
    const noTasks = demandsHere.some(r => r.tasks.length || refsFor(r).some(ref => ref.ids.length || ref.pending.length))
      ? '已有相关需求。请打开需求查看任务，尚未核实哪些任务直接涉及此功能。'
      : '此范围还没有关联任务。'
    const flowsHere = data.flows.filter(x => x.feature === f.id).map(flow => item(
      `flow/${flow.id}`,
      shown(flow.title, '流程名称待核对'),
      flow.steps.map(s => shown(s.title, '步骤待核对')).join(' → '),
      '',
      'flow',
    ))
    const history = demandsHere.flatMap(r =>
      (r.records || []).filter(x => x.features.includes(f.id)).map(x => historyRow(r, { ...x, title: shown(x.title, '历史记录待核对'), detail: shown(x.detail) })),
    )
    const earlier = data.requirements.flatMap(r =>
      r.versions
        .filter(v => v.features.includes(f.id) && (r.draft || v.version !== r.version))
        .map(v => item(fixedRoute('requirements', r.id, v.version), shown(v.title, '需求名称待核对'), `${r.id} · 第 ${v.version} 版`)),
    )
    const original = f.versions
      .map(v => versionBlock({ ...featureFields(v), title: readableText(v.title) ? v.title : '名称待核对' }, `feature/${f.id}/version`))
      .reverse()
      .join('')
    return (
      `${crumb('features', '全部功能', f.role)
      + featureHeading(f, f.id, f.legacy ? badge(f.retired ? '已退出范围' : '历史功能') : '')
      }<div class="split"><div>
        ${flowsHere.length ? section('业务流程', group(flowsHere)) : ''}
        ${section('逐条核对', demandsHere.map(requirementHold).join('') + group(clauses.map(([r, c]) => clauseRow(r, {
        ...c,
        title: shown(c.title, '条款待核对'),
        targets: c.targets.map(t => shown(t, '适用范围待核对')),
      })), hint))}
        ${section(
        '实现依据',
        `${sourceView(f)
        + f.refs.map(ref => refView(ref)).join('')
        }<dl>${pair('使用角色', f.role)}${pair('观察环境', f.environment)}${pair('当时版本', f.baseline)}</dl>${
          !f.source && !f.proof ? '缺少当前实现定位。' : ''
        }${!flowsHere.length ? '<p class="muted">尚未核实完整调用链，需继续追到用户看到的结果。</p>' : ''}`,
      )}
        </div><div>${section(
        '关联需求',
        group(
          [...demandsHere.map(r => item(`req/${r.id}`, shown(r.title, '需求名称待核对'), `${r.id} · ${r.version} · ${r.clauses.length} 条验收条款`)), ...earlier],
          '缺少产品依据。',
        ),
      )}
        ${section('研发任务', taskPanel(directlyLinked, scopeFor('', f.id), noTasks))}
        ${history.length ? section('历史记录', group(history)) : ''}
        ${original ? section('历次记录', original) : ''}</div></div>`
    )
  }
  function modulePage() {
    const selected = parts[1] || 'all'
    const { modules, summary } = featureDirectory()
    const links = [
      ['features', '全部', features.size],
      ...modules.map(m => [`features/${m.index}`, m.title, m.count]),
    ]
    return (
      header('全部功能', link('overview', '业务地图', 'subtle'), summary)
      + tabs(links, selected === 'all' ? 'features' : `features/${selected}`)
      + (modules
        .filter(m => selected === 'all' || selected === String(m.index))
        .map(({ title, named, missing }) => {
          const items = named.map(f => item(
            `feature/${f.id}`,
            f.title,
            [f.role, f.source?.note || f.environment].filter(readableText).join(' · '),
            '',
            'layers',
          )).join('')
          const gap = missing.length
            ? `<div class="feature-gap"><span>所选资料无法确认 ${missing.length} 个功能的名称。</span>
              ${link('sources', '核对项目资料', 'blue')}</div>
              <details><summary>按编号查看这 ${missing.length} 个功能</summary>
              <div class="graph-links">${missing.map(f => link(`feature/${f.id}`, f.id)).join('')}</div></details>`
            : ''
          return section(title, (items ? `<div class="feature-list">${items}</div>` : '') + gap)
        })
        .join('') || empty('没有符合条件的功能。'))
    )
  }
  function stepPage(flow, index) {
    const step = flow.steps[index]
    const f = features.get(flow.feature)
    const file = step.source?.file
    const related = file
      ? featureChecks(f.id).clauses.filter(([, c]) => c.refs.some(x => x.file === file) || c.source?.file === file)
      : []
    return (
      `${crumb(`feature/${f.id}`, f.title, flow.title)
      + header(step.title, badge('代码观察'), step.detail)
      }<div class="split"><div>${section(
        '这一步的结果',
        `<div class="transition"><strong>${esc(step.from || '起点待查')}</strong>${icon('next')}<strong>${esc(step.to || '结果待查')}</strong></div>
        <dl>${pair('执行者', step.actor)}${pair('触发动作', step.title)}${pair('处理方法', step.method)}${pair('异常与恢复', step.exception || '缺少例外处理依据')}</dl>`,
      )}
        ${section('定位原件', refView(step.source) || empty('尚未定位实现。'))}
        ${related.length ? section('相关验收条款', relatedClauses(related)) : ''}</div>
        <div>${section(flow.title, group(flow.steps.map((s, i) => item(`step/${flow.id}/${i}`, `${i + 1} · ${s.title}`, s.actor, i === index ? badge('当前') : '', 'branch'))), link(`flow/${flow.id}`, '查看全图', 'subtle'))}</div></div>`
    )
  }
  function flowPage(flow) {
    const mode = graphTabs.some(([k]) => k === parts[2]) ? parts[2] : 'flow'
    const f = features.get(flow.feature)
    const { demandsHere, clauses, choices, hint } = featureChecks(f.id)
    const links = clauses.length
      ? clauses.map(([r, c]) => link(`clause/${r.id}/${c.id}`, `${r.id} · ${c.title}`))
      : choices.map(r => link(`req/${r.id}`, `${r.id} · ${r.title}`))
    const checks = links.length
      ? `<div class="graph-links"><small>${clauses.length ? '查看条款' : hint}</small>${links.join('')}</div>`
      : ''
    return (
      `${crumb(`feature/${f.id}`, f.title)
      + header(flow.title, '', checks ? '' : hint)
      + tabs(
        graphTabs.map(([key, title]) => [`flow/${flow.id}/${key}`, title]),
        `flow/${flow.id}/${mode}`,
      )
      }<section class="panel board">${demandsHere.map(requirementHold).join('')}${checks}${diagram(mode, flow, f)}</section>`
    )
  }
  function auditSummary(r) {
    if (r.confirmed)
      return '按本人确认的正反例验收，未另派产品审核'
    return Object.keys(auditNames)
      .map(k => `${auditNames[k]} ${auditStatus[r[k]]}`)
      .join(' · ')
  }
  function taskAudit(r) {
    const pending = Object.keys(auditNames).filter(key => r[key] !== 'pass')
    const key = pending.length === 1 && !disputed(r) ? pending[0] : null
    const target = key ? `review/${r.id}/${key}` : `req/${r.id}`
    let summary = '两项需处理'
    if (disputed(r))
      summary = '规则待确认'
    else if (key)
      summary = auditNames[key] + auditStatus[r[key]]
    else if (r.state === r.logic)
      summary = `两项${auditStatus[r.state]}`
    const label = checked(r) ? '两项通过' : `暂停 · ${summary}`
    const detail = `${r.title} · ${disputed(r) ? '规则待确认 · ' : ''}${auditSummary(r)}`
    const color = checked(r) ? 'good' : pending.some(k => r[k] === 'fail') ? 'bad' : 'warn'
    return `<small class="${color}"><a class="audit-brief" href="#${esc(target)}" title="${esc(detail)}" aria-label="${esc(`${label} · ${detail}`)}">${icon(checked(r) ? 'check' : 'lock', 12)}${esc(label)}${icon('right', 12)}</a></small>`
  }
  const auditLink = (r, k) => `<a class="audit ${tone(auditStatus[r[k]])}" href="#review/${esc(r.id)}/${k}">
      <b>${k === 'logic' ? '逻辑闭环' : '状态机'}</b>${esc(auditStatus[r[k]])}${icon('right', 13)}</a>`
  function requirementPage() {
    const active = params.get('audit') || 'all'
    const filter = select(
      'audit',
      '按审核结论筛选',
      [
        ['all', '所有审核结果'],
        ['pending', '待审核'],
        ['disputed', '业务规则待确认'],
        ['fail', '不通过'],
        ['pass', '两项通过'],
        ['state', '状态机待处理'],
        ['logic', '逻辑闭环待处理'],
      ],
      active,
    )
    const match = r =>
      active === 'all'
      || (active === 'pending' && r.reviews.some(a => a.pending))
      || (active === 'disputed' && disputed(r))
      || (active === 'pass'
        ? checked(r)
        : ['logic', 'state'].includes(active)
            ? r[active] !== 'pass'
            : r.state === active || r.logic === active)
    const filtered = data.requirements.filter(match)
    const ongoing = filtered.filter(inProgress)
    const selected = params.get('stage') === 'active' ? 'active' : 'all'
    const rows = selected === 'active' ? ongoing : filtered
    return (
      header('需求中心', filter)
      + tabs([
        [withParam('stage', 'all'), '全部需求', filtered.length],
        [withParam('stage', 'active'), '进行中', ongoing.length],
      ], withParam('stage', selected))
      + (rows.length
        ? `<div class="req-list">${rows
          .map((r) => {
            const labels = r.clauses.map(c => c.status)
            const scope = taskScope(refsFor(r))
            const cited = citedTasks(scope, idsOf(tasks, r.tasks)).length
            const count = [
              r.tasks.length && `${r.tasks.length} 项任务${scope.missing.length ? '可查' : ''}`,
              cited && `条款引用 ${cited} 项任务可查`,
              scope.missing.length && `${scope.missing.length} 项任务缺少原件`,
              scope.pending.length && `${scope.pending.length} 项任务引用待核对`,
            ].filter(Boolean).join(' · ') || '0 项任务'
            return `<article class="panel req-row"><a href="#req/${esc(r.id)}"><small>${esc(r.id)} · ${r.legacy ? '历史需求' : r.draft ? '目标草案' : '版本'} ${esc(r.version)}</small>
          <h2>${esc(r.title)}${icon('right', 17)}</h2><p>${esc(r.detail)}</p></a>
          <div class="req-meta">${badge(data.requirementProgress[r.id])}<small>${r.clauses.length} 条要求 · ${count}</small>${labels.includes('存在缺口') ? badge('存在缺口') : ''}
          ${r.reviews.some(a => a.pending) ? badge('待收讫') : ''}${disputed(r) ? badge('待确认') : ''}${!checked(r) ? badge('暂停执行') : ''}</div>
          <div class="audit-grid">${auditLink(r, 'state')}${auditLink(r, 'logic')}</div></article>`
          })
          .join('')}</div>`
        : empty(!data.requirements.length ? '没有需求记录，请选择需求卡或产品文档。' : '没有符合本次筛选的需求。'))
    )
  }
  function versionBlock(v, base) {
    return `<details><summary>${esc(`第 ${v.version} 版 · ${v.title || ''}`)}<small>${date(v.recordedAt)}</small></summary>
      <p>${esc(v.detail)}</p>${sourceView(v)}<small>${esc(v.baseline)}</small>${link(`${base}/${v.version}`, '查看本版', 'blue')}</details>`
  }
  function recordPage(r, x) {
    const corrections = [x.supersedes, ...x.supersededBy].filter(Boolean)
    return (
      crumb(`req/${r.id}`, r.title)
      + header(x.title, badge('历史记录'), x.detail)
      + section(
        '当时记录',
        `<dl>${pair('版本', x.revision)}${pair('环境', x.environment)}${pair('预期', x.expected)}
        ${pair('实际', x.actual)}${pair('范围限制', x.limitations)}</dl>`
        + `<p>${x.needsReview ? '相关功能或范围已变化。' : ''}仅供追溯，未计入本版验收。</p>${
          x.refs.map(ref => refView(ref)).join('')
        }${refView(r.source, '历史需求卡')}`,
      )
      + section('关联功能', group(idsOf(features, x.features).map(f => item(`feature/${f.id}`, f.title))))
      + (corrections.length
        ? section(
            '订正记录',
            group(r.records.filter(v => corrections.includes(v.id)).map(v => historyRow(r, v))),
          )
        : '')
    )
  }
  function versionPage(row, version, kind) {
    const isFeature = parts[0] === 'feature'
    const v = isFeature ? featureFields(version) : version
    const draft = kind === 'draft'
    const key = isFeature ? 'features' : 'requirements'
    const adopted = []
    for (const t of data.tasks) {
      const contexts = t.contexts.filter(c =>
        c[key].some(ref => ref.id === row.id && String(ref.revision) === v.version),
      )
      if (draft) {
        for (const rd of t.rounds.filter(rd => rd.object === row.id && String(rd.revision) === v.version)) {
          adopted.push(item(`task/${t.id}/round/${rd.round}`, t.title, `第 ${rd.round} 轮`))
        }
      }
      else {
        for (const ctx of contexts)
          adopted.push(item(`task/${t.id}/context/${ctx.revision}`, t.title, `采用记录 ${ctx.revision}`))
        for (const d of v.tasks || []) {
          if (d.task === t.id)
            adopted.push(item(`task/${t.id}/round/${d.round}`, t.title, `交付轮次 ${d.round}`))
        }
      }
    }
    const tag = badge((draft ? '草案 ' : '采用版 ') + v.version)
    return (
      crumb(`${parts[0]}/${row.id}`, isFeature && !readableText(row.title) ? '功能详情' : row.title, row.id)
      + (isFeature ? featureHeading(v, row.id, tag) : header(v.title || row.id, tag, v.detail))
      + section(
        '本版依据',
        `${sourceView(v)
        + refView(v.document, '产品文档')
        + refView(v.design, '原型')
        + (v.changes || []).map(c => refView(c, '功能变更')).join('')
        }<dl>${pair('记录时间', v.recordedAt)}${pair('角色', v.role)}${pair('环境', v.environment)}
        ${pair('版本基线', v.baseline)}${pair('适用范围', v.scope.join('、'))}${pair('验收条件', v.acceptance.join('、'))}
        ${pair('功能标识', v.features.join('、'))}</dl>${v.draftRevision ? link(`req/${row.id}/draft/${v.draftRevision}`, '查看归档时的草案', 'blue') : ''}`,
      )
      + section('采用本版的任务', group(adopted, '没有找到采用本版的任务记录。'))
    )
  }
  function reviewHint(r) {
    if (!checked(r))
      return r.reviews.length ? '暂停执行。请先查看待处理项，补正后再请独立需求审核员复审。' : `暂停执行。${prepareReview}`
    const stage = data.requirementProgress[r.id]
    if (stage === '整项已归档')
      return '整项已归档，可在版本记录中查看采用依据。'
    if (stage === '已交付待归档')
      return '本版已交付。你可以继续迭代，或选择归档范围。'
    if (stage === '已交付')
      return '本版已交付，结果与验证依据见各任务。尚未归档。'
    if (stage === '进行中')
      return '两项审核已通过。请在「功能与任务」查看各项进度和下一步。'
    return '开工前由主会话核对原始回执、任务授权、方案和用例的审核依据。'
  }
  function solutionView(goal) {
    if (!goal?.solutions?.length)
      return ''
    const versions = [...goal.solutions].reverse().map((s) => {
      const heading = `技术方案第 ${esc(s.revision)} 版 · ${esc(s.status)}${s.current ? '' : ' · 历史记录'}`
      const source = refView(s.source, '技术方案原件')
      if (!s.options)
        return `<details><summary>${heading}</summary>${source}</details>`
      const review = s.review
      const chosen = ['已归档', '已采用'].includes(s.status)
      const blocked = s.blockers?.length
      const warning = s.current ? '，原稿仍有阻塞项' : '，当时有阻塞项'
      const retry = s.current ? '<p>解决后请提交新版并重新独立评审。</p>' : ''
      const options = s.options.map(o => `<article class="proof"><h3>${esc(o.id)} · ${esc(o.title)}
        ${o.id === s.choice ? badge(chosen ? '采用' : '推荐') : ''}</h3>
        <dl>${pair('收益', o.benefit)}${pair('代价', o.cost)}${pair('风险', o.risk)}
        ${pair(o.id === s.choice ? '选择理由' : '未选理由', o.reason)}</dl></article>`).join('')
      return `<details${s.current ? ' open' : ''}><summary>${heading}</summary>
        <p>${esc(s.detail)}</p>${source}
        ${blocked ? `<p class="issue"><strong>${s.current ? '采用前须解决' : '历史阻塞'}</strong> ${esc(s.blockers.join('、'))}</p>${retry}` : ''}
        ${options}
        <dl>${pair('适用基线', s.baseline.join('、'))}${pair('前提假设', s.assumptions.join('、'))}
        ${pair('何时重评', s.reconsider)}${pair('如何验证', s.verification)}</dl>
        ${review
    ? `<h3>独立技术评审 · ${review.verdict === 'pass' ? '通过' : '退回'}${review.verdict === 'pass' && blocked ? warning : ''}</h3>
          <dl>${pair('依据', review.basis)}${pair('反例', review.counterexample)}
          ${pair('核验方法', review.verification)}${pair('未决问题', review.issues.join('、'))}</dl>`
    : ''}
        </details>`
    })
    return section('技术方案与决定', `<p>采用或归档技术方案不会授权开工。</p>${versions.join('')}`)
  }

  function reqPage(r) {
    const pending = r.reviews.some(a => a.pending)
    const holdReason = disputed(r)
      ? '业务规则有冲突。请先确认口径，补正需求、独立复审并核对开工决定后再继续。'
      : '补齐状态机和前后端逻辑闭环的独立审核，复核版本和开工决定后才能继续。'
    const approvals = `<div class="audit-grid">${auditLink(r, 'state')}${auditLink(r, 'logic')}</div>
      ${pending ? '<p class="issue">新审核报告待收讫。请打开对应分项核对原件。</p>' : ''}
      ${r.prototypePending ? '<p class="issue">请核收原型并纳入草案，再按实际交稿独立审核。</p>' : ''}
      ${disputeView(r) || (!r.prototypePending && !pending ? `<p class="muted">${reviewHint(r)}</p>` : '')}`
    const taskList = idsOf(tasks, r.tasks)
    const missing = r.clauses.filter(c => c.status !== '已满足').length
    const current = r.versions.length || r.drafts.length
    const version = r.origin && !current ? '已登记，待补充' : (r.draft ? '草案 ' : '版本 ') + r.version
    const versions = (rows, kind) =>
      [...rows]
        .reverse()
        .map(v => versionBlock(v, `req/${r.id}/${kind}`))
        .join('')
    return (
      `${crumb('requirements', '需求中心', r.id)
      + header(r.title, `<div class="req-state">${badge(version)}${badge(data.requirementProgress[r.id])}</div>`, r.detail)
      }<div class="split"><div>
       ${section('需求审核', approvals, !checked(r) ? tip('暂停执行', holdReason) : '')}
       ${solutionView(r)}
       ${section(
        '验收条款',
        group(
          r.clauses.map(c => clauseRow(r, c)),
          '暂未列出可单独验收的条款。',
        ),
        r.clauses.length ? `<small>${missing} 条待核实或修正</small>` : '',
      )}
       ${r.records?.length ? section('历史记录', group(r.records.map(x => historyRow(r, x)))) : ''}
       ${section(
        '功能与任务',
        group(
          idsOf(features, r.features).map(f => item(`feature/${f.id}`, f.title, f.role, '', 'layers')),
          '暂未关联功能。',
        ) + taskPanel(taskList, taskScope(refsFor(r))),
      )}</div>
       <div>${section(
        '采用依据',
        `${sourceView(r)
        + refView(r.document, '产品文档')
        + refView(r.design, '原型')
        + adoptedChanges(r).map(c => refView(c, '功能变更')).join('')
        }<dl>${pair('适用范围', r.scope.join('、'))}${pair('记录来源', r.legacy ? '旧版单卡，需补核本版审核' : r.draft ? '草案，尚未替换正式版' : '所选产品资料')}</dl>`,
      )}
         ${r.origin && current ? section('登记时的原始口径', `<p>${esc(r.origin.detail)}</p>${sourceView(r.origin)}`) : ''}
         ${
      current
        ? section(
            '版本记录',
            r.drafts.length
              ? `<h3>目标草案</h3>${
                versions(r.drafts, 'draft')
              }<h3>已采纳版本</h3>${
                versions(r.versions, 'version') || empty('尚未归档正式版。')}`
              : versions(r.versions, 'version'),
          )
        : ''
      }</div></div>`
    )
  }

  const coverage = {
    success: '成功',
    refusal: '拒绝',
    failure: '失败',
    cancel: '取消',
    duplicate: '重复操作',
    concurrency: '并发',
    trigger: '触发入口',
    authority: '权限',
    write: '写入',
    readback: '回读',
    feedback: '可见反馈',
    recovery: '失败恢复',
  }
  function reviewPage(r, field) {
    const all = r.reviews.slice().reverse()
    const explain
      = field === 'state'
        ? '谁能把记录从哪一步推进到哪一步，失败、重复或同时操作时，最后停在哪里。'
        : '从点击到服务端判断、保存、回读和展示，核对每一步能否得到明确结果。'
    return (
      crumb(`req/${r.id}`, r.title, r.id)
      + header(auditNames[field], badge(auditStatus[r[field]]), explain)
      + disputeView(r)
      + tabs(
        Object.keys(auditNames).map(k => [`review/${r.id}/${k}`, auditNames[k]]),
        `review/${r.id}/${field}`,
      )
      + (all
        .map(a =>
          section(
            `${a.pending ? '待收讫' : a.current ? '本版审核' : '历史审核'} · ${reviewStage[a.stage]} · 草案 ${a.revision}`,
            `<p>${esc(a[field].basis)}</p><dl>${a.goal ? pair('目标达成', [auditStatus[a.goal.status], a.goal.basis, ...a.goal.issues].join(' · ')) : ''}${Object.entries(a[field].coverage)
              .map(([k, v]) => pair(coverage[k] || k, v))
              .join('')}
         ${pair('未解决问题', a[field].issues.join('、') || '未登记问题') || ''}${pair('审核员', a.role)}${pair('独立会话', a.thread)}
         ${pair('审核请求', a.request)}${pair('发起对象', a.task)}${pair('原件编号', a.item)}
         ${pair('适用版本', a.version)}${pair(a.pending ? '收到时间' : '审核时间', a.at)}</dl>
         ${link(`req/${r.id}/draft/${a.revision}`, '查看审核时的依据', 'blue')}`,
            badge(a.pending && a[field].status === 'pass' ? '待收讫' : auditStatus[a[field].status]),
          ),
        )
        .join('')
        || section(
          '需要补审',
          `<p>还没有本版的独立结论。${prepareReview}</p><dl>${Object.entries(coverage)
            .slice(field === 'state' ? 0 : 6, field === 'state' ? 6 : 12)
            .map(([, v]) => pair(v, '待核实'))
            .join('')}</dl>`,
        ))
        + section(
          '审核对象',
          `<dl>${pair('需求', `${r.id} · ${r.version}`)}${pair('范围', r.scope.join('、') || '需要明确适用范围')}</dl>${
            sourceView(r)
          }${refView(r.document, '产品文档')
          }${refView(r.design, '原型')
          }${group(
            r.clauses.map(c => clauseRow(r, c)),
            '请列出验收条件。',
          )}`,
          link(`req/${r.id}`, '需求卡', 'subtle'),
        )
    )
  }

  function readableTime(raw) {
    if (!raw)
      return ''
    return String(raw).replace(
      /^(\d{4}-\d\d-\d\d)T(\d\d:\d\d:\d\d)(?:\.\d+)?(Z|[+-]\d\d:\d\d)$/u,
      (_, day, time, zone) => `${day} ${time} UTC${zone === 'Z' ? '' : zone}`,
    )
  }
  const isFailure = e => e.kind === 'real' && e.valid && e.status === 'fail'
  function proofBlock(e) {
    const label
      = (e.stage === 'integration' ? '联调 · ' : '')
        + (e.kind === 'real' ? '实测记录' : e.kind === 'mock' ? '模拟测试' : '代码观察')
    const verdict = e.valid ? resultLabel[e.status] : e.status === 'untested' ? '未测' : e.kind === 'real' ? '待复验' : '未验证'
    return `<article class="proof${isFailure(e) ? ' failed' : ''}"><h3>${esc(e.target)} · ${label} ${badge(verdict || '未验证')}</h3>
      ${e.reason ? `<p class="issue">${esc(e.reason)}</p>` : ''}
      <dl>${pair('核验时间', readableTime(e.at))}${pair('环境', e.environment)}${pair('输入', e.input)}${pair('预期', e.expected)}
      ${pair('实际', e.actual, 'actual')}${pair('请求', e.request)}${pair('响应', e.response)}${pair('写入', e.write)}${pair('回读', e.readback)}${pair('页面反馈', e.feedback)}
      ${pair('采用版本', e.version)}${pair('任务', e.task)}${pair('交付轮次', e.round)}${pair('用例', e.case)}</dl>
      ${e.assertion ? `<details><summary>核对原始字段</summary><dl>${pair('预期值', e.assertion.expected)}${pair('实测值', e.assertion.actual)}${pair('回读值', e.assertion.readback)}</dl></details>` : ''}
      ${refView(e.source)}
      ${(e.refs || []).map(r => refView(r)).join('')}</article>`
  }
  function clausePage(r, c) {
    const proofs = [...c.evidence].sort((a, b) => Number(isFailure(b)) - Number(isFailure(a)))
    const unmet = Object.keys(c.outcomes).filter(k => c.outcomes[k] !== 'pass')
    const reason
      = c.conflict
        || {
          已满足: '当前版本适用范围内的实测与预期相符。',
          部分完成: `仍需核对 ${unmet.join('、')}。`,
          未验证: '还缺少与当前版本匹配的真实验证记录。仅有代码或模拟结果时，保留为未验证。',
          存在缺口:
          `${Object.keys(c.outcomes)
            .filter(t => c.outcomes[t] === 'fail')
            .join('、')}实测失败。这条要求还没有全部达成。`,
        }[c.status]
    const feature = features.get(c.feature)
    const refs = clauseRefs(r, c)
    const scope = taskScope([refs])
    const related = !refs.ids.length && !refs.pending.length && r.tasks.length
      ? item(`req/${r.id}`, `${r.id} · 查看需求的 ${r.tasks.length} 项任务`, '本条款未单独关联任务。', '', 'list')
      : taskPanel(scope.available.filter(t => r.tasks.includes(t.id)), scope)
    return (
      `${crumb(`req/${r.id}`, r.title, `${r.id} · ${r.version}`)
      + header(c.title, badge(c.status), c.detail || reason)
      + requirementHold(r)
      + (c.conflict && proofs.some(isFailure) ? '<p class="issue">已发现实测失败，业务规则仍待确认。请核对原文和失败记录。</p>' : '')
      }<div class="split"><div>${section(
        '按范围核对',
        `<div class="outcomes">${Object.entries(c.outcomes)
          .map(([t, s]) => `<div><strong>${esc(t)}</strong>${badge(resultLabel[s])}</div>`)
          .join('')}</div>${
          (c.steps || []).map(s => `<p>${esc(s)}</p>`).join('')
        }${(c.examples || [])
          .map(ex => `<dl>${pair('条件', ex.given)}${pair('动作', ex.when)}${pair('预期', ex.then)}</dl>`)
          .join('')}`,
      )}
        ${section('测试与回读', proofs.map(proofBlock).join('') || empty('没有有效的执行原件，请在选定环境实测并回读结果。'))}
        </div><div>${section('产品原文', sourceView(c) || empty('缺少产品依据。'))}
        ${section('实现与证据', (feature ? item(`feature/${feature.id}`, feature.title, '查看业务流程', '', 'flow') : '') + c.refs.map(x => refView(x)).join('') || empty('缺少当前条款的实现定位。'))}
        ${section('相关任务', related)}</div></div>`
    )
  }

  function adopted(key, ref) {
    const row = (key === 'features' ? features : demands).get(ref.id)
    const v = row?.versions.find(x => x.version === String(ref.revision))
    return v
      ? {
          route: fixedRoute(key, ref.id, ref.revision),
          title: `${v.title || ref.id} · 第 ${v.version} 版`,
          version: v,
        }
      : null
  }
  const currentRef = (t, key, id) =>
    (key === 'features' && t.rounds.at(-1)?.features?.find(f => f.id === id))
    || t.contexts.at(-1)?.[key].find(x => x.id === id)
    || (key === 'requirements' && t.release?.id === id ? t.release : null)
  function taskLink(t, key, row) {
    const ref = currentRef(t, key, row.id)
    if (ref) {
      const fixed = adopted(key, ref)
      return fixed ? item(fixed.route, fixed.title, fixed.version.detail) : empty('未找到采用的版本')
    }
    return key === 'features'
      ? item(`feature/${row.id}`, row.title, row.role, '', 'layers')
      : item(`req/${row.id}`, row.title, auditSummary(row))
  }

  function tasksPage() {
    const req = params.get('req') || ''
    const feature = params.get('feature') || ''
    const stage = params.get('stage') || 'all'
    const grid = params.get('view') === 'cards'
    const sort = params.get('sort') || 'open'
    const controls = `<div class="filters">${select('req', '筛选需求', [['', '全部需求'], ...data.requirements.map(d => [d.id, d.title])], req)}
      ${select('feature', '筛选功能', [['', '全部功能'], ...data.features.map(f => [f.id, f.title])], feature)}
      <div class="views">${[
    ['all', '列表', 'list'],
    ['cards', '卡片', 'grid'],
  ]
    .map(
      ([v, t, s]) =>
        `<a title="${t}" aria-label="${t}" aria-pressed="${grid === (v === 'cards')}" href="#${esc(withParam('view', v))}">${icon(s, 16)}</a>`,
    )
    .join('')}</div>
      ${select(
    'sort',
    '排序',
    [
      ['open', '未完成优先'],
      ['recent', '最近记录'],
      ['title', '任务名称'],
    ],
    sort,
  )}</div>`
    const assigned = t => (!req || t.requirements.includes(req)) && (!feature || forTask(t, feature))
    const citation = t => citations.get(t.id)?.find(([r, c]) => (!req || r.id === req) && (!feature || c.feature === feature))
    const filtered = data.tasks.filter(t => assigned(t) || citation(t))
    const isDone = t => ['archived', 'delivered'].includes(t.status)
    const match = (t, key) =>
      key === 'all'
      || (key === 'open' && !isDone(t) && t.status !== 'history')
      || (key === 'done' && isDone(t))
      || (key === 'independent' && !t.requirements.length && (t.status !== 'history' || !citations.has(t.id)))
      || t.status === key
    const scopes = {
      all: '全部',
      open: '未完成',
      done: '已完成',
      ...stageLabels,
      independent: '独立任务',
    }
    const nav = Object.entries(scopes).flatMap(([k, label]) => {
      const count = filtered.filter(t => match(t, k)).length
      return count || stage === k || !Object.hasOwn(stageLabels, k)
        ? [[withParam('stage', k), label, count]]
        : []
    })
    const rows = filtered.filter(t => match(t, stage))
    const gap = stage === 'all' ? taskGap(scopeFor(req, feature)) : ''
    rows.sort((a, b) =>
      sort === 'title'
        ? a.title.localeCompare(b.title, 'zh')
        : (sort === 'open' ? Number(isDone(a)) - Number(isDone(b)) : 0)
          || b.recordedAt.localeCompare(a.recordedAt),
    )
    const taskRows = rows
      .map((t) => {
        const r = demands.get(t.requirements.includes(req) ? req : t.requirements[0])
        const ref = r && currentRef(t, 'requirements', r.id)
        const fixed = ref && adopted('requirements', ref)
        const cited = (!r || !assigned(t)) && citation(t)?.[0]
        return `<article class="workrow"><a href="#task/${esc(t.id)}"><small>${esc(t.id)}</small><b>${esc(t.title)}</b></a>
       <div>${
  cited
    ? `<a href="#req/${esc(cited.id)}">${esc(cited.title)}</a><small>${citationNote}</small>`
    : fixed
      ? `<a href="#${esc(fixed.route)}">${esc(fixed.title)}</a><small>采用记录</small>`
      : r
        ? `<a href="#req/${esc(r.id)}">${esc(r.title)}</a>${taskAudit(r)}`
        : `<span>独立任务</span><small>${esc(taskNext(t) || '旧记录，需补核')}</small>`
  }</div>
       <span>${badge(stageLabels[t.status])}</span><a class="test" href="#task/${esc(t.id)}">${esc(t.stages.testing || '未核实')}${icon('right', 13)}</a>
       <time>${date(t.recordedAt)}</time></article>`
      })
      .join('')
    return (
      header('任务中心', controls)
      + tabs(nav, withParam('stage', stage))
      + (gap ? section('待补充的任务资料', gap) : '')
      + (rows.length
        ? `<div class="worktable ${grid ? 'cards' : ''}">
      <div class="workhead"><span>任务名称</span><span>需求与审核</span><span>任务阶段</span><span>测试记录</span><span>记录日期</span></div>${taskRows}</div>`
        : gap ? '' : `<div class="notice">没有符合条件的任务。${filtered.length !== data.tasks.length || stage !== 'all' ? link('tasks', '清除筛选', 'blue') : ''}</div>`)
    )
  }

  function taskHandoffs(t) {
    return Object.hasOwn(data.repairProgress || {}, t.id) ? data.repairProgress[t.id] : []
  }

  function taskProof(ref, label) {
    if (!ref?.note)
      return refView(ref, label)
    const title = files.get(ref.file)?.title
    return `<p class="issue">${esc([label, title, ref.note, ref.previous && `原摘要 ${ref.previous.slice(0, 10)}`].filter(Boolean).join(' · '))}</p>`
  }

  function taskPage(t, context, round) {
    const s = t.stages
    const handoffs = taskHandoffs(t).map((step) => {
      const source = step.source
      const hint = !source
        ? '尚未登记进展，请核实写入范围。'
        : source.note ? '进展原件未核实，请核对来源后重新选择。' : ''
      return `<article class="proof"><h3>${esc(step.label)}</h3>
        ${hint ? `<p class="issue">${esc(hint)}</p>` : ''}${taskProof(source, '修复进展原件')}</article>`
    }).join('')
    const matches = x => round ? x.round === round.round : !context || x.context === context.revision
    const labels = { development: '开发进度', testing: '测试结果', deployment: '上线状态', acceptance: '业务验收' }
    const log = t.results
      .filter(matches)
      .map(
        (
          row,
          i,
        ) => `<article class="proof"><h3>记录 ${i + 1}<small>${date(row.recordedAt)}</small></h3><p>${esc(row.detail)}</p>
      ${row.gap ? `<p class="issue">仍需核对 · ${esc(row.gap)}</p>` : ''}${refView(row.source)}</article>`,
      )
      .join('')
    const rounds = t.rounds
      .filter(matches)
      .map(
        r => `<details open><summary>第 ${esc(r.round)} 轮 · 目标 ${esc(r.revision)}</summary>
      ${demands.get(r.object)?.drafts.some(v => v.version === String(r.revision)) ? link(`req/${r.object}/draft/${r.revision}`, '查看本轮草案', 'blue') : ''}
      ${r.release ? link(fixedRoute('requirements', r.release.id, r.release.revision), '查看本轮正式版', 'blue') : ''}
      ${(r.features || []).map(f => link(fixedRoute('features', f.id, f.revision), `本轮交付功能 · ${adopted('features', f)?.title || f.id}`, 'blue')).join('')}
      ${!context && r.context ? link(`task/${t.id}/context/${r.context}`, '查看本轮采用记录', 'blue') : ''}
      <dl>${pair('范围', r.scope.join('、'))}${pair('技术方案', r.solution && `第 ${r.solution} 版`)}${pair('开发方案', r.plan)}${pair(r.planBlocked ? '开工前须解决' : '历史阻塞', r.blockers?.join('、'))}${pair('验收用例', r.cases)}
      ${pair('各仓版本', r.baseline.join('、'))}${pair('实现版本', r.implementation.candidate)}
      ${pair('处理方法', r.implementation.methods)}${pair('接口约定', r.implementation.interface)}
      ${pair('数据变化', r.implementation.data)}${pair('选择原因', r.implementation.choices)}</dl>
      ${r.dependencies.map(k => (tasks.has(k) ? item(`task/${k}`, `依赖 ${k} · ${tasks.get(k).title}`, tasks.get(k).stages.next || '查看当时记录', badge(stageLabels[tasks.get(k).status]), 'list') : empty(`还需选择依赖任务 ${k}`))).join('')}
      ${[...r.materials, ...r.refs].map(ref => refView(ref)).join('')}
      ${(r.milestones || []).map(m => `<article class="proof"><h3>${esc(labels[m.kind])} ${badge(m.bound ? resultLabel[m.verdict] : '待复验')}</h3>
      <dl>${pair('环境', m.environment)}${pair('时间', readableTime(m.at))}${pair('实际', m.actual)}</dl>${refView(m.source, labels[m.kind])}</article>`).join('')}
      ${r.checks.map(proofBlock).join('')}
      ${r.reviews.map(v => `<p>${esc(`${v.stage} · ${v.role}`)} <small>${esc(v.thread)}</small></p>`).join('')}</details>`,
      )
      .join('')
    const fixed = (context ? [context] : t.contexts)
      .map(
        ctx => `<details ${context ? 'open' : ''}><summary>采用记录 ${ctx.revision} <small>${date(ctx.recordedAt)}</small></summary>
      ${['features', 'requirements']
    .map(key =>
      ctx[key]
        .map((x) => {
          const entry = adopted(key, x)
          return entry
            ? item(entry.route, entry.title, entry.version.detail) + sourceView(entry.version)
            : empty('未找到当时版本')
        })
        .join(''),
    )
    .join('')}<dl>${pair('当时版本', ctx.baseline.join('、'))}</dl></details>`,
      )
      .join('')
    if (round) {
      return (
        crumb(`task/${t.id}`, t.title)
        + header(t.title, badge(`交付轮次 ${round.round}`))
        + section('本轮依据与实测', rounds)
      )
    }
    if (context) {
      return (
        crumb(`task/${t.id}`, t.title)
        + header(t.title, badge(`采用记录 ${context.revision}`))
        + section('采用依据', fixed)
        + (rounds ? section('对应轮次', rounds) : '')
        + (log ? section('本次采用的补充记录', log) : !rounds ? empty('未关联交付轮次或补充记录。') : '')
      )
    }
    const clauses = citations.get(t.id) || []
    const parents = clauseParents(clauses)
    const citedReqs = parents.filter(r => !t.requirements.includes(r.id))
    const citedFeatures = idsOf(features, [...new Set(clauses.map(([, c]) => c.feature))]).filter(f => !t.features.includes(f.id))
    return (
      `${crumb('tasks', '任务中心', t.id)
      + header(t.title, badge(stageLabels[t.status]), t.detail)
      }<div class="split"><div>${section(
        '当前进度',
        `<p>${esc(taskNext(t) || '保留原任务的调查结果，实际交付进度待核实。')}</p>
      <dl>${Object.entries(labels)
        .map(([k, title]) => pair(title, s[k] || '未记录'))
        .join('')}
      ${s.used == null ? '' : pair('修复批次', `累计 ${s.used} 批`)}</dl>`,
      )}
      ${handoffs ? section('修复接手', handoffs) : ''}
      ${clauses.length ? section('逐条核对', relatedClauses(clauses, parents)) : ''}
      ${t.goal
        ? section('独立任务核验', `<p>${esc(auditSummary(t.goal))}</p>${disputeView(t.goal)}${sourceView(t.goal)}${refView(t.goal.document, '产品文档')}${refView(t.goal.design, '原型')}
      ${t.goal.clauses.map(c => `<p>${esc(c.title)} · ${badge(c.status)}</p>`).join('')}`)
        : ''}
      ${solutionView(t.goal)}
      ${rounds ? section('交付轮次', rounds) : ''}
      ${log ? section('历史与补充记录', log) : t.status === 'history' ? section('历史记录', empty('这条旧任务未登记结果。')) : ''}
      ${t.issues.length ? section('缺陷记录', t.issues.map(i => `<p>${esc(i.title || i.problem)} · ${esc(i.status)}</p><dl>${pair('负责人', i.owner)}${pair('原因', i.cause)}</dl>${i.refs.map(x => taskProof(x, '缺陷依据')).join('')}`).join('')) : ''}
      </div><div>${section(
        '需求与审核',
        group(
          idsOf(demands, t.requirements).map(r => taskLink(t, 'requirements', r))
            .concat(citedReqs.map(r => item(`req/${r.id}`, r.title, citationNote))),
          '独立任务，尚未关联需求。',
        ),
      )}
      ${section(
        '关联功能',
        group(
          idsOf(features, t.features).map(f => taskLink(t, 'features', f))
            .concat(citedFeatures.map(f => item(`feature/${f.id}`, featureLabel(f, f.id), citationNote, '', 'layers'))),
          '尚未关联功能。',
        ),
      )}
      ${section('记录来源', refView(t.source) + fixed || empty('没有来源定位。'))}</div></div>`
    )
  }

  const versionOf = s => s.version || '未记录提交'
  function sourcesPage(src) {
    if (!src) {
      return (
        `${header('项目资料', badge('只读'), '只读取这次选定的文件。切换来源时请重新选择目录并核对版本。')
        + section(
          '已列出的来源',
          group(
            data.sources.map(s =>
              item(
                `sources/${s.id}`,
                s.label,
                [
                  kindLabels[s.kind] || s.kind,
                  versionOf(s),
                  `${s.count} 份文件`,
                  s.conflicts ? `${s.conflicts} 项冲突` : '',
                  s.skipped ? `${s.skipped} 项跳过` : '',
                  s.truncated ? '已达读取上限' : '',
                ]
                  .filter(Boolean)
                  .join(' · '),
                badge(s.status),
                'folder',
              ),
            ),
          ),
        )
        }<small>本次版本 ${esc(snapshot.slice(0, 12))} · 已连接的本机文件会定期复核。外部系统撤权需重新核实，本地副本无法实时感知。</small>`
      )
    }
    const docs = data.files.filter(f => f.source === src.id)
    return (
      crumb('sources', '项目资料')
      + header(
        src.label,
        badge(src.status),
        [kindLabels[src.kind], versionOf(src), `${src.count} 份文件`].filter(Boolean).join(' · '),
      )
      + section(
        '来源与版本',
        `<dl>${pair('资料版本', src.version)}${pair('本机仓库', src.head)}
        ${pair('未读取', `${src.skipped} 项跳过，${src.conflicts} 项冲突${src.truncated ? '，已达到读取上限' : ''}`)}</dl>`,
      )
      + section(
        '所选文件',
        group(
          docs.map(f =>
            item(
              `file/${f.key}`,
              f.title,
              f.id.slice(src.id.length + 1),
              `<small>${f.sha256.slice(0, 10)}</small>`,
              f.kind === 'code' ? 'code' : 'doc',
            ),
          ),
          '没有可读的文件，请重新选择来源。',
        ),
      )
    )
  }

  function riskPage(index) {
    const targets = data.riskLinks?.[index] || []
    const cards = new Set()
    const work = new Set()
    const cited = []
    const clauses = new Set()
    const sourcesHere = new Set()
    const refs = new Set()
    for (const target of targets) {
      if (target.kind === 'source') {
        refs.add(refView(target.source))
      }
      else if (target.kind === 'task') {
        const t = tasks.get(target.id)
        work.add(t)
        const ids = t.stages.requirement ? [t.stages.requirement] : t.requirements
        idsOf(demands, ids).forEach(r => cards.add(r))
      }
      else if (target.kind === 'clause' || target.kind === 'requirement') {
        const r = demands.get(target.id)
        cards.add(r)
        const c = r.clauses.find(row => row.id === target.clause)
        if (c)
          clauses.add(clauseRow(r, c))
        cited.push(...(c ? [clauseRefs(r, c)] : refsFor(r)))
        idsOf(tasks, c ? r.tasks.filter(id => clauseRefs(r, c).ids.includes(id)) : r.tasks).forEach(t => work.add(t))
      }
      else {
        sourcesHere.add(target.kind)
      }
    }
    const reviews = [...cards].map(r =>
      `<div class="risk-card">${item(`req/${r.id}`, `${r.id} · ${r.title}`, r.conflict || '', '', 'doc')}
        <div class="audit-grid">${auditLink(r, 'state')}${auditLink(r, 'logic')}</div></div>`)
    const workLinks = [...work].map(t =>
      item(`task/${t.id}`, `${t.id} · ${t.title}`, t.goal ? auditSummary(t.goal) : '', badge(stageLabels[t.status]), 'list'))
    const scope = taskScope(cited)
    workLinks.push(...citedTasks(scope, [...work]).map(citationRow))
    const gap = taskGap(scope)
    for (const r of [...cards, ...[...work].map(t => t.goal).filter(Boolean)]) {
      for (const ref of [r.document || r.source, r.design, ...adoptedChanges(r)]) {
        if (ref)
          refs.add(refView(ref, ref === r.design ? '原型' : '需求依据'))
      }
    }
    for (const t of work) {
      const rd = t.rounds.at(-1)
      if (rd) {
        for (const ref of [...rd.materials, ...rd.refs, ...rd.checks.map(c => c.source)]) {
          if (ref?.note)
            refs.add(refView(ref, '交付依据'))
        }
      }
    }
    for (const kind of sourcesHere) {
      const relevant = data.sources.filter(s => s.kind === kind)
      if (relevant.length) {
        refs.add(group(relevant.map(s => item(`sources/${s.id}`, s.label, versionOf(s), badge(s.status), 'folder'))))
      }
      else {
        refs.add(empty(kind === 'product'
          ? '未选入可核对的产品资料。请补充需求原文或产品文档。'
          : '未选入可核对的服务端资料。请补充对应接口的处理实现。'))
      }
    }
    return (
      crumb('progress', '项目进展')
      + header(`待核对事项 ${index + 1}`, '', data.risks[index])
      + (reviews.length ? section('关联需求与独立审核', reviews.join('')) : '')
      + (clauses.size ? section('验收条款', group([...clauses])) : '')
      + (workLinks.length || gap ? section('关联任务', workLinks.join('') + gap) : '')
      + section('核对依据', [...refs].join('') || empty(targets.length
        ? '请在关联记录中核对原件。'
        : '这条记录未指定关联对象。请从所选资料核对出处。'), link('sources', '全部来源', 'subtle'))
    )
  }

  function relatedToFile(file) {
    const hits = new Map()
    function add(route, name, refs) {
      if (refs.some(r => r?.file === file.id)) {
        const [kind, id] = route.split('/')
        const level = { feature: '功能', req: '需求', record: '历史记录', clause: '验收条款', task: '任务', step: '流程步骤' }
        hits.set(route, item(route, name, `${level[kind]} · ${id}`))
      }
    }
    for (const f of data.features) {
      add(`feature/${f.id}`, f.title, [...sourceRefs(f), ...f.refs])
      for (const v of f.versions)
        add(fixedRoute('features', f.id, v.version), `${v.title} · 第 ${v.version} 版`, sourceRefs(v))
    }
    for (const flow of data.flows)
      flow.steps.forEach((s, i) => add(`step/${flow.id}/${i}`, `${flow.title} · ${s.title}`, [s.source]))
    for (const r of data.requirements) {
      add(`req/${r.id}`, r.title, [...sourceRefs(r), r.origin?.source, r.document, r.design, ...(r.solutions || []).map(s => s.source), ...adoptedChanges(r)])
      for (const v of r.versions) {
        add(fixedRoute('requirements', r.id, v.version), `${v.title} · 第 ${v.version} 版`, [
          ...sourceRefs(v),
          v.document,
          v.design,
          ...(v.changes || []),
        ])
      }
      for (const v of r.drafts) {
        add(`req/${r.id}/draft/${v.version}`, `${v.title} · 草案 ${v.version}`, [
          v.source,
          v.document,
          v.design,
          ...(v.changes || []),
        ])
      }
      for (const x of r.records || []) add(`record/${r.id}/${x.id}`, `${x.title} · 历史记录`, x.refs)
      for (const c of r.clauses) {
        add(`clause/${r.id}/${c.id}`, c.title, [
          c.source,
          ...c.refs,
          ...c.evidence.flatMap(e => [e.source, ...(e.refs || [])]),
        ])
      }
    }
    for (const t of data.tasks) {
      const proofs = [...taskHandoffs(t).map(step => step.source), ...t.issues.flatMap(issue => issue.refs)]
      add(`task/${t.id}`, t.title, [
        t.source,
        t.goal?.source,
        t.goal?.design,
        t.goal?.document,
        ...(t.goal?.solutions || []).map(s => s.source),
        ...proofs.filter(ref => !ref?.note),
      ])
      for (const row of [...t.results, ...t.rounds]) {
        const refs = row.checks
          ? [...row.refs, ...row.materials, ...row.checks.map(c => c.source), ...(row.milestones || []).map(m => m.source)]
          : [row.source]
        add(
          `task/${t.id}${row.round ? `/round/${row.round}` : row.context ? `/context/${row.context}` : ''}`,
          t.title + (row.round ? ` · 第 ${row.round} 轮` : row.context ? ` · 采用记录 ${row.context}` : ''),
          refs,
        )
      }
    }
    const endpoints = data.leads.filter(l => l.ref.split('#')[0] === file.id)
    for (const caller of data.leads) {
      if (
        !endpoints.some(
          e =>
            caller.value === e.value
            && e.kind !== caller.kind
            && ['api-call', 'http'].includes(e.kind)
            && ['http', 'api-call'].includes(caller.kind),
        )
      ) {
        continue
      }
      const [id, line] = caller.ref.split('#L')
      const other = files.get(id)
      if (other) {
        hits.set(
          caller.ref,
          item(`file/${other.key}/${line}`, caller.value, `同路径线索 · ${other.title}`, '', 'code'),
        )
      }
    }
    return group([...hits.values()], '尚无关联记录。')
  }
  function markdown(text) {
    const html = window.marked.parse(text, { async: false })
    const content = window.DOMPurify.sanitize(html, {
      RETURN_DOM_FRAGMENT: true,
      ALLOWED_TAGS: [
        'p',
        'a',
        'strong',
        'b',
        'em',
        'i',
        'del',
        'ul',
        'ol',
        'li',
        'blockquote',
        'code',
        'pre',
        'br',
        'hr',
        'table',
        'thead',
        'tbody',
        'tr',
        'th',
        'td',
        'h1',
        'h2',
        'h3',
        'h4',
        'h5',
        'h6',
        'details',
        'summary',
      ],
      ALLOWED_ATTR: ['class', 'href'],
      ALLOW_DATA_ATTR: false,
    })
    for (const a of content.querySelectorAll('a')) {
      if (!/^#file\/[0-9a-f]{20}(?:\/[1-9]\d*)?$/.test(a.getAttribute('href') || ''))
        a.replaceWith(a.textContent)
    }
    for (const n of content.querySelectorAll('[class]')) {
      if (!n.matches('pre>code.language-mermaid'))
        n.removeAttribute('class')
    }
    const result = document.createElement('div')
    result.append(content)
    return result.innerHTML
  }
  async function filePage(file, line, my) {
    const url = `/api/atlas/file?id=${file.key}&snapshot=${snapshot}`
    const src = sources.get(file.source)
    const raw = Number.isInteger(line) && line > 0 && line <= file.lines
    let body = ''
    if (file.kind === 'attachment') {
      const blob = await fetchBound(url, my, true)
      if (my !== generation)
        return ''
      imageUrl = URL.createObjectURL(blob)
      body
        = blob.type === 'application/pdf'
          ? `<a class="blue" href="${imageUrl}" download="${esc(file.title)}">下载已核对的 PDF</a>`
          : `<img class="attachment" src="${imageUrl}" alt="${esc(file.title)}">`
    }
    else {
      const payload = await fetchBound(url, my)
      if (my !== generation)
        return ''
      if (payload.snapshot !== snapshot || payload.key !== file.key)
        throw new Error('文件版本已变')
      const content = payload.text
      if (file.kind === 'document' && !raw) {
        body = `<article class="document">${markdown(content)}</article>`
      }
      else {
        const lines = content.split(/\r?\n/)
        const currentLine = raw ? line : 1
        const first = lines.length > 700 ? Math.max(1, currentLine - 100) : 1
        const end = lines.length > 700 ? Math.min(currentLine + 225, lines.length) : lines.length
        body = `<div class="code-view" tabindex="0" aria-label="原文行号">${lines
          .slice(first - 1, end)
          .map(
            (text, i) =>
              `<div class="line" ${first + i === line ? 'id="target"' : ''}><a href="#file/${file.key}/${first + i}">${first + i}</a><code>${esc(text)}</code></div>`,
          )
          .join('')}</div>
          <div class="line-nav">${first > 1 ? link(`file/${file.key}/${first - 1}`, '前一段') : ''}${end < lines.length ? link(`file/${file.key}/${end + 1}`, '后一段') : ''}</div>`
      }
    }
    const view
      = file.kind === 'document'
        ? link(`file/${file.key}${raw ? '' : '/1'}`, raw ? '排版阅读' : '按行查看', 'blue')
        : ''
    return (
      `${crumb(`sources/${src.id}`, src.label)
      + header(file.title, view, `${file.id} · ${versionOf(src)}`)
      }<div class="split read-file"><div class="panel file">${body}</div><aside>${section('从这里反查', relatedToFile(file))}
        ${section('原件信息', `<dl>${pair('来源', src.label)}${pair('版本', src.version)}${pair('文件摘要', file.sha256)}</dl><small>摘要按原始字节计算。未选择的外部链接只显示断点。</small>`)}</aside></div>`
    )
  }

  function searchIndex() {
    const list = []
    const add = (id, title, kind, text) => list.push({ id, title, kind, text: `${kind} ${JSON.stringify(text)}` })
    for (const f of data.features) {
      const { versions, ...current } = f
      add(`feature/${f.id}`, featureLabel(f, f.id), '功能', current)
      for (const v of versions)
        add(fixedRoute('features', f.id, v.version), featureLabel(v, f.id), `功能 · 第 ${v.version} 版`, v)
    }
    for (const t of data.tasks) add(`task/${t.id}`, t.title, `任务 · ${t.id}`, [stageLabels[t.status], t])
    for (const r of data.requirements) {
      add(`req/${r.id}`, r.title, `需求 · ${r.id}`, [r.id, r.detail, auditSummary(r), r.conflict, r.sourceText, r.origin, r.solutions, ...sourceRefs(r)])
      if (r.reviews.length) {
        for (const [key, name] of Object.entries(auditNames)) {
          const records = r.reviews.map(a => [reviewStage[a.stage], a.pending ? '待收讫' : '', a.thread, a.request, a[key]])
          add(`review/${r.id}/${key}`, r.title, `${name} · ${auditStatus[r[key]]}`, [r.id, records])
        }
      }
      for (const v of r.versions)
        add(fixedRoute('requirements', r.id, v.version), v.title, `需求 · 第 ${v.version} 版`, v)
      for (const v of r.drafts)
        add(`req/${r.id}/draft/${v.version}`, v.title, `草案 · 第 ${v.version} 版`, v)
      for (const x of r.records || []) add(`record/${r.id}/${x.id}`, x.title, '历史记录', x)
      for (const c of r.clauses) add(`clause/${r.id}/${c.id}`, c.title, `条款 · ${r.id} · ${c.status}`, [r.id, c])
    }
    for (const f of data.flows)
      f.steps.forEach((s, i) => add(`step/${f.id}/${i}`, s.title, `流程 · ${f.title}`, s))
    for (const file of data.files)
      add(`file/${file.key}`, file.title, `资料 · ${sources.get(file.source).label}`, file.id)
    for (const lead of data.leads) {
      const [id, line] = lead.ref.split('#L')
      const file = files.get(id)
      if (file && !list.some(x => x.id === `file/${file.key}/${line}`))
        add(`file/${file.key}/${line}`, lead.value, `定位 · ${file.title}`, lead.kind)
    }
    list.push(
      ...[
        ['overview', '业务地图'],
        ['progress', '项目进展'],
        ['requirements', '需求中心'],
        ['tasks', '任务中心'],
        ['sources', '项目资料'],
      ].map(([id, title]) => ({ id, title, text: title, kind: '入口' })),
    )
    return list
  }
  function results() {
    if (!data)
      return
    const q = query.value.trim()
    if (!searchItems)
      searchItems = searchIndex()
    const index = byId(searchItems)
    let matches = searchItems.slice(-5)
    if (q) {
      const fuzzy = window.RequirementSearch.search(searchItems, q)
        .map(hit => index.get(hit.id))
        .filter(Boolean)
      const term = q.toLowerCase()
      const kinds = ['req', 'task', 'feature']
      const identifiers = kinds.map(kind => index.get(`${kind}/${q}`)).filter(Boolean)
      const cards = kinds.flatMap(kind =>
        searchItems.filter(it => it.id.toLowerCase() === `${kind}/${term}`))
      const titles = searchItems.filter(it => it.title.toLowerCase().includes(term))
      matches = [...new Set([...identifiers, ...cards, ...titles, ...fuzzy])]
    }
    $('matches').innerHTML = group(
      matches.slice(0, 50).map(hit => item(hit.id, hit.title, hit.kind, '', 'search')),
      '未找到匹配。可以换个关键词或直接查资料名称。',
    )
  }
  function indexPage() {
    const [name, id, sub] = parts
    const f = features.get(id)
    const r = demands.get(id)
    const flow = flows.get(id)
    const t = tasks.get(id)
    if (name === 'overview')
      return overview()
    if ((name === 'req' || name === 'feature') && sub) {
      const row = name === 'feature' ? f : r
      const versions = sub === 'draft' ? row?.drafts : sub === 'version' ? row?.versions : null
      const v = versions?.find(x => x.version === parts[3])
      return v ? versionPage(row, v, sub) : header('未找到当时版本') + empty('请核对采用的修订号与原件。')
    }
    if (name === 'features')
      return modulePage()
    if (name === 'progress')
      return progressPage()
    if (name === 'feature' && f)
      return featurePage(f)
    if (name === 'requirements')
      return requirementPage()
    if (name === 'req' && r)
      return reqPage(r)
    if (name === 'record' && r) {
      const x = r.records?.find(x => x.id === sub)
      if (x)
        return recordPage(r, x)
    }
    if (name === 'clause' && r) {
      const c = r.clauses.find(c => c.id === sub)
      if (c)
        return clausePage(r, c)
    }
    if (name === 'review' && r && Object.hasOwn(auditNames, sub))
      return reviewPage(r, sub)
    if (name === 'tasks')
      return tasksPage()
    if (name === 'task' && sub === 'context') {
      const context = t?.contexts.find(c => String(c.revision) === parts[3])
      return context ? taskPage(t, context) : header('未找到采用记录') + empty('请核对任务及当时采用的修订。')
    }
    if (name === 'task' && sub === 'round') {
      const round = t?.rounds.find(r => String(r.round) === parts[3])
      return round ? taskPage(t, null, round) : header('未找到交付轮次') + empty('请核对任务和交付轮次。')
    }
    if (name === 'task' && t)
      return taskPage(t)
    if (name === 'step' && flow && Number.isInteger(+sub) && flow.steps[+sub])
      return stepPage(flow, +sub)
    if (name === 'flow' && flow)
      return flowPage(flow)
    if (name === 'sources')
      return sourcesPage(sources.get(id))
    if (name === 'saved') {
      return (
        header('本次收藏', '', '仅保留在当前阅读器中，刷新或失去访问权限时清空。')
        + section(
          '已收藏的页面',
          group(
            [...bookmarks].map(([path, title]) => item(path, title, '', '', 'pin')),
            '打开详情，点击右上角的星标即可收藏。',
          ),
        )
      )
    }
    if (name === 'change' && Number.isInteger(+id) && data.changes[+id]) {
      const change = data.changes[+id]
      const related = tasks.get(change.task)
      const feature = features.get(change.feature)
      return (
        crumb('progress', '项目进展')
        + header(change.title, '', change.date)
        + section(
          '变化与依据',
          `<p>${esc(change.detail || '已记录变化，未提供具体说明。')}</p>${
            refView(change.source)
          }${related ? item(`task/${related.id}`, related.title, '查看原任务', '', 'list') : ''
          }${feature ? item(`feature/${feature.id}`, feature.title, '查看关联功能', '', 'layers') : ''}`,
        )
      )
    }
    if (name === 'risk' && Number.isInteger(+id) && data.risks[+id])
      return riskPage(+id)
    return (
      header('未找到当前记录')
      + empty('请重新核对来源、记录编号和版本。')
      + link('overview', '返回业务地图', 'blue')
    )
  }

  const graphBoxes = () => [...main.querySelectorAll('div.graph,pre:has(>code.language-mermaid)')]
  async function renderGraphs(my, boxes) {
    if (!boxes.length)
      return
    if (!diagrams) {
      window.mermaid.initialize({
        startOnLoad: false,
        securityLevel: 'strict',
        htmlLabels: false,
        theme: 'base',
        themeVariables: {
          fontFamily: 'system-ui, sans-serif',
          fontSize: '15px',
          primaryColor: '#eef4ff',
          primaryBorderColor: '#759cff',
          primaryTextColor: '#192b50',
          lineColor: '#718dc5',
          edgeLabelBackground: '#fff',
        },
        flowchart: { htmlLabels: false, useMaxWidth: true, curve: 'basis' },
      })
    }
    for (const box of boxes) {
      if (my !== generation)
        return
      const code = box.textContent.trim()
      if (
        code.length > 12000
        || /%%\s*\{|^---|\b(?:click|classDef|linkStyle|style|href)\s|<\w|javascript:|data:|https?:\/\/|url\s*\(/im.test(
          code,
        )
      ) {
        continue
      }
      const key = `diagram${++diagrams}`
      try {
        const target = document.createElement('div')
        target.className = 'render-target'
        box.after(target)
        const { svg } = await window.mermaid.render(key, code, target).finally(() => target.remove())
        if (my !== generation)
          return
        const safe = window.DOMPurify.sanitize(svg, {
          USE_PROFILES: { svg: true, svgFilters: true },
          FORBID_TAGS: ['a', 'image', 'foreignObject'],
        })
        const el = document.createElement('div')
        el.className = 'graph'
        el.innerHTML = safe
        if (el.querySelector('svg'))
          box.replaceWith(el)
      }
      catch {
        document.getElementById(`d${key}`)?.remove()
        if (my === generation)
          box.prepend('图未能渲染，请核对原文。\n')
      }
      finally {
        box.style.height = ''
      }
    }
  }

  // An invalidated page never gets a late response from its previous view.
  function resetView() {
    generation++
    checking = null
    lookupId++
    active?.abort()
    if (imageUrl) {
      URL.revokeObjectURL(imageUrl)
      imageUrl = null
    }
    if (search.open)
      search.close()
    $('matches').replaceChildren()
    query.value = ''
    main.replaceChildren()
    main.style.removeProperty('padding-bottom')
  }
  function clearSnapshot() {
    resetView()
    window.RequirementSearch?.search([], '')
    searchItems = data = files = sources = features = demands = tasks = citations = flows = null
    bookmarks.clear()
    topbar.replaceChildren()
    document.title = '资料已暂停显示'
  }
  function locked(message) {
    hiddenPins = []
    renderedVisit = null
    positions.clear()
    clearSnapshot()
    main.innerHTML = `<div class="notice" role="alert">${icon('lock', 26)}<h1>资料已暂停显示</h1>
      <p>${esc(message)}</p><p>请恢复本机访问并重新核对所选来源。如果版本或目录已变，请重新选择资料后打开新版地图。</p>
      ${snapshot ? `<small>所选版本 ${esc(snapshot.slice(0, 12))}</small>` : ''}
      <button type="button" data-retry>重新核对所选资料</button></div>`
  }
  async function fetchBound(url, my, blob = false) {
    const controller = new AbortController()
    const parent = active.signal
    const abort = () => controller.abort()
    parent.addEventListener('abort', abort, { once: true })
    const timer = setTimeout(abort, 12000)
    try {
      const headers = blob ? {} : { Accept: 'application/json' }
      const response = await fetch(url, { signal: controller.signal, cache: 'no-store', credentials: 'omit', headers })
      if (!response.ok) {
        // Pin only the current first denial. A retry never adopts another version.
        if (response.status === 409 && url === '/api/atlas' && !snapshot) {
          const denial = await response.json().catch(() => null)
          const selected = denial?.snapshot
          if (my === generation && !controller.signal.aborted
            && typeof selected === 'string' && /^[a-f0-9]{64}$/.test(selected)) {
            snapshot = selected
          }
        }
        throw new Error('所选资料无法访问或版本已变化。')
      }
      const payload = blob ? await response.blob() : await response.json()
      if (generation !== my || parent.aborted || controller.signal.aborted)
        throw new Error('已离开当前页面。')
      return payload
    }
    finally {
      clearTimeout(timer)
      parent.removeEventListener('abort', abort)
    }
  }
  function loadSnapshot(payload) {
    data = payload
    snapshot = data.snapshot
    features = byId(data.features)
    demands = byId(data.requirements)
    files = byId(data.files)
    tasks = byId(data.tasks)
    citations = new Map()
    for (const r of data.requirements) {
      for (const c of r.clauses) {
        for (const id of clauseRefs(r, c).ids) {
          if (!citations.has(id))
            citations.set(id, [])
          citations.get(id).push([r, c])
        }
      }
    }
    sources = byId(data.sources)
    flows = byId(data.flows)
    if (hiddenPins.length) {
      const titles = new Map(searchIndex().map(x => [x.id, x.title]))
      for (const key of hiddenPins)
        bookmarks.set(key, titles.get(key) || titles.get(key.split('/').slice(0, 2).join('/')) || '查看详情')
      hiddenPins = []
    }
  }
  // At the end of a detail page, fit the whole title below the sticky bar
  // or leave enough room to scroll it past. Never adjust the reader's scroll.
  function fitDetailEnd() {
    const title = main.querySelector(':scope > .crumb + .heading > .title')?.getBoundingClientRect()
    if (!title)
      return
    const content = main.lastElementChild.getBoundingClientRect().bottom - title.top
    const room = document.documentElement.clientHeight - topbar.getBoundingClientRect().bottom - content
    const gap = 16
    main.style.paddingBottom = room >= 2 * gap
      ? `min(var(--page-end), ${Math.floor(room - gap)}px)`
      : `max(var(--page-end), ${Math.ceil(room + title.height)}px)`
  }
  // Center within the visible part of the code pane, leaving the breadcrumb
  // in place. On short screens the last lines need room to scroll up, too.
  function locateSourceLine(target, saved) {
    const code = target.parentElement
    const top = code.getBoundingClientRect().top + code.clientTop + window.scrollY
    const room = document.documentElement.clientHeight - top - 8
    const visible = Math.min(code.clientHeight, Math.max(target.offsetHeight, room))
    const offset = target.offsetTop - code.firstElementChild.offsetTop
    const y = offset - (visible - target.offsetHeight) / 2
    if (visible < code.clientHeight && y > code.scrollHeight - code.clientHeight) {
      // A short file sizes the pane to its content. Keep the extra space inside.
      if (code.scrollHeight === code.clientHeight)
        code.style.height = `${code.offsetHeight}px`
      code.style.paddingBottom = `${Math.ceil(code.clientHeight - visible)}px`
    }
    if (!saved)
      code.scrollTop = y
  }
  const focusTargets = () => document.querySelectorAll(':is(#top, #content) :is(a, button, select, summary, [tabindex])')
  let paused = false
  async function display(reselect = false, restore = 0) {
    if (document.hidden || (paused && !reselect))
      return
    rememberView()
    const visit = history.state?.visit || crypto.randomUUID()
    if (!history.state?.visit)
      history.replaceState({ visit }, '')
    resetView()
    const my = generation
    active = new AbortController()
    const slow = setTimeout(() => {
      if (my === generation && !main.firstChild)
        main.innerHTML = '<p class="loading" role="status">正在核对版本…</p>'
    }, 300)
    try {
      if (!data) {
        const payload = await fetchBound(`/api/atlas${reselect && snapshot ? `?reselect=${snapshot}` : ''}`, my)
        if (my !== generation)
          return
        if (snapshot && payload.snapshot !== snapshot)
          throw new Error('地图已更新，请重新加载。')
        loadSnapshot(payload)
      }
      else {
        const { snapshot: seen } = await fetchBound(`/api/atlas/check?snapshot=${snapshot}`, my)
        if (seen !== snapshot)
          throw new Error('来源版本不一致。')
      }
      if (my !== generation)
        return
      paused = false
      const route = location.hash.slice(1) || 'overview'
      current = route
      const [path, queryString] = current.split('?')
      parts = path.split('/').map((p) => {
        try {
          return decodeURIComponent(p)
        }
        catch {
          return ''
        }
      })
      params = new URLSearchParams(queryString)
      navigation()
      let html
      if (parts[0] === 'file') {
        const file = data.files.find(f => f.key === parts[1])
        if (file)
          html = await filePage(file, Number(parts[2]), my)
      }
      if (my !== generation)
        return
      main.innerHTML = html || indexPage()
      renderedVisit = visit
      const resume = positions.get(visit)
      const boxes = graphBoxes()
      if (resume) {
        main.querySelectorAll('details').forEach((el, i) => {
          el.open = resume.expanded[i] ?? el.open
        })
        // Reserve the previous layout before the single scroll. Late loads must
        // never move the reader back after they have scrolled or left this visit.
        const image = main.querySelector('img.attachment')
        if (image && resume.image) {
          image.width = resume.image.width
          image.height = resume.image.height
        }
        boxes.forEach((box, i) => {
          if (resume.graphHeights[i])
            box.style.height = resume.graphHeights[i]
        })
      }
      const target = $('target')
      if (target)
        locateSourceLine(target, resume?.code)
      fitDetailEnd()
      const focus = (resume && focusTargets()[resume.focus]) || main
      focus.focus({ preventScroll: true })
      main.querySelector('.tabs [aria-current]')?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
      if (resume?.code)
        main.querySelector('.code-view')?.scrollTo(resume.code.x, resume.code.y)
      window.scrollTo(0, resume?.y ?? restore)
      // Keep a partially visible title clear of the bar without moving a saved view.
      if (!resume && window.scrollY) {
        const title = main.querySelector('.title')?.getBoundingClientRect()
        const edge = topbar.getBoundingClientRect().bottom
        if (title && title.top < edge && title.bottom > edge)
          window.scrollBy(0, title.top - edge - 16)
      }
      void renderGraphs(my, boxes)
    }
    catch (err) {
      if (my !== generation)
        return
      paused = true
      locked(
        err.name === 'AbortError'
          ? '核对超时。'
          : err instanceof TypeError
            ? '连接中断或资料未能读取。'
            : err.message,
      )
    }
    finally {
      clearTimeout(slow)
    }
  }
  async function verify() {
    if (!data || paused || document.hidden)
      return false
    const my = generation
    const request = fetchBound(`/api/atlas/check?snapshot=${snapshot}`, my)
    checking = request
    try {
      const result = await request
      if (result.snapshot !== snapshot)
        throw new Error('所选资料已变化')
      return my === generation && request === checking
    }
    catch {
      // Only the latest success may render, but any failed check invalidates this view.
      if (my === generation) {
        paused = true
        locked('无法核实当前访问权限和资料版本。')
      }
    }
    finally {
      if (request === checking)
        checking = null
    }
  }
  // On popstate, history.state already belongs to the destination. Save the
  // outgoing DOM under its own entry ID, keeping only geometry and indices in memory.
  function rememberView() {
    if (!renderedVisit)
      return
    const code = main.querySelector('.code-view')
    const image = main.querySelector('img.attachment')
    positions.set(renderedVisit, {
      y: window.scrollY,
      code: code && { x: code.scrollLeft, y: code.scrollTop },
      image: image && (image.naturalWidth
        ? { width: image.naturalWidth, height: image.naturalHeight }
        : positions.get(renderedVisit)?.image),
      graphHeights: graphBoxes().map(box =>
        box.style.height || (box.querySelector('svg') ? `${box.getBoundingClientRect().height}px` : '')),
      expanded: [...main.querySelectorAll('details')].map(el => el.open),
      focus: [...focusTargets()].indexOf(document.activeElement),
    })
    renderedVisit = null
  }
  function navigate(route) {
    if (route === current) {
      if (search.open)
        search.close()
      return
    }
    history.pushState({ back: true, visit: crypto.randomUUID() }, '', `#${route}`)
    void display(false, route.startsWith('overview/') && parts[0] === 'overview' ? window.scrollY : 0)
  }
  function lookup() {
    if (!data)
      return
    search.showModal()
    query.focus()
    void matching()
  }
  async function matching(openFirst = false) {
    const id = ++lookupId
    $('matches').textContent = '正在核对资料…'
    if ((await verify()) && id === lookupId && search.open) {
      results()
      if (openFirst)
        $('matches').querySelector('a')?.click()
    }
  }
  query.addEventListener('input', () => void matching())
  query.addEventListener('keydown', (e) => {
    const first = $('matches').querySelector('a')
    if (e.key === 'Enter' && !e.isComposing) {
      e.preventDefault()
      if (first)
        first.click()
      else void matching(true)
    }
    if (e.key === 'ArrowDown' && first) {
      e.preventDefault()
      first.focus()
    }
  })
  search.addEventListener('click', (e) => {
    if (e.target === search)
      search.close()
  })
  document.addEventListener('keydown', (e) => {
    if (
      (e.key.toLowerCase() === 'k' && (e.ctrlKey || e.metaKey))
      || (e.key === '/' && !search.open && e.target.tagName !== 'INPUT')
    ) {
      e.preventDefault()
      lookup()
    }
  })
  document.addEventListener('click', (e) => {
    const a = e.target.closest('a[href^="#"]')
    if (a && !e.ctrlKey && !e.metaKey && !e.shiftKey && !e.altKey) {
      e.preventDefault()
      if (a.classList.contains('skip')) {
        main.focus()
        return
      }
      navigate(a.hash.slice(1))
      return
    }
    const b = e.target.closest('button')
    if (!b)
      return
    if (b.hasAttribute('data-search'))
      lookup()
    if (b.hasAttribute('data-close'))
      search.close()
    if (b.hasAttribute('data-retry'))
      void display(true)
    if (b.hasAttribute('data-back')) {
      if (history.state?.back)
        history.back()
      else navigate(main.querySelector('.crumb>a')?.hash.slice(1) || 'overview')
    }
    if (b.hasAttribute('data-pin') && data) {
      if (bookmarks.has(current))
        bookmarks.delete(current)
      else bookmarks.set(current, main.querySelector('h1').textContent)
      b.setAttribute('aria-pressed', String(bookmarks.has(current)))
      b.querySelector('span').textContent = bookmarks.has(current) ? '已收藏' : '收藏'
    }
  })
  document.addEventListener('change', (e) => {
    const field = e.target.dataset.filter
    if (!field)
      return
    const value = e.target.value
    navigate(field === 'flow' ? `overview/${parts[1] || 'flow'}/${value}` : withParam(field, value))
  })
  new ResizeObserver(fitDetailEnd).observe(main)
  window.addEventListener('resize', fitDetailEnd)
  history.scrollRestoration = 'manual'
  window.addEventListener('popstate', () => void display())
  window.addEventListener('hashchange', () => {
    if (!history.state?.visit)
      void display()
  })
  window.addEventListener('offline', () => {
    paused = true
    locked('网络连接已中断。')
  })
  function hide() {
    if (data) {
      rememberView()
      hiddenPins = [...bookmarks.keys()]
    }
    clearSnapshot()
  }
  window.addEventListener('pagehide', hide)
  window.addEventListener('pageshow', (e) => {
    if (e.persisted)
      void display()
  })
  document.addEventListener('visibilitychange', () => {
    if (document.hidden)
      hide()
    else if (paused)
      locked('重新打开前请核对来源。')
    else void display()
  })
  setInterval(() => {
    // The search already checks this snapshot. A timer must neither supersede
    // an in-flight lookup nor rebuild unchanged links under keyboard focus.
    if (!checking)
      void verify()
  }, 15000)
  void display()
})()
