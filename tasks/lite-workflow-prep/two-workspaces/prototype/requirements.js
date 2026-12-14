import { modules, rules, stages, taskId, tasks, taskState } from './data.js'

import { archivePage, recordPage, rulePage } from './evidence.js'

import { archiveUrl, badge, btn, copyButton, evidenceUrl, expander, featureLinks, featureUrl, fullId, go, icon, link, locked, note, P, panel, questions, R, reqCrumbs, row, ruleUrl, scenePicker, select, share, transitions } from './ui.js'

const groups = { open: '未完成', pending: '待归档', archived: '已归档', all: '全部需求' }
export const groupNames = { ...groups, stopped: '已终止' }
export const defaultFilters = { group: 'open', area: '', phase: '', order: 'mine', mine: false }
// 同一套条件用于清单、页签预告和「只看需要我决定的」。
function matchesFilters(r, { group, area, phase, mine }) {
  const current = r.group === 'open' ? String(r.stage) : r.group
  return (group === 'all' || group === r.group) && (!area || r.areas.includes(area))
    && (!phase || current === phase) && (!mine || r.mine)
}
export function filtered(ctx) {
  const { order } = ctx.filters
  const items = Object.entries(ctx.reqs).filter(([,r]) => matchesFilters(r, ctx.filters))
  if (order === 'asc')
    items.sort(([a], [b]) => a.localeCompare(b))
  if (order === 'desc')
    items.sort(([a], [b]) => b.localeCompare(a))
  if (order === 'stage') {
    const rank = r => ({ archived: 5, pending: 4, stopped: -1 })[r.group] ?? r.stage
    items.sort(([,a], [,b]) => rank(b) - rank(a))
  }
  if (order === 'mine')
    items.sort(([,a], [,b]) => Number(!!b.mine) - Number(!!a.mine))
  return items
}
function progress(r) {
  if (r.group === 'stopped')
    return '<div class="stopped-progress">止于定规则阶段，未进入开发</div>'
  const complete = r.group !== 'open'
  const label = complete ? '验收已完成' : `当前阶段 ${stages[r.stage]}`
  return `<div class="progress" role="img" aria-label="${label}">${stages.map((t, i) => {
    const passed = complete || i < r.stage
    return `<span class="${passed ? 'passed' : i === r.stage ? `current ${r.color}` : ''}"><i>${passed ? icon('check', 12) : ''}</i>${t}</span>`
  }).join('')}</div>`
}
function listItem(id, r) {
  return link(R(id), `<div class="product"><h2>${fullId(id, r.name)} ${r.name}</h2><p>${r.goal}</p><small>${r.areas.map(k => modules[k][0]).join('　·　')}</small></div>
    <div class="progress-cell"><div>${badge(r.status, r.color, true)} <span>${r.note}</span></div>${progress(r)}</div>
    <div class="next"><div>${icon('person', 17)}${r.who}</div><strong>${r.next}</strong><small>${r.hint}</small></div>${icon('arrow', 22)}`, 'req-line', `id="row-${id}" data-focus-tip="${id} · ${r.name}"`)
}
function home(ctx) {
  const { reqs, filters: a } = ctx
  const list = filtered(ctx)
  const count = overrides => Object.values(reqs).filter(r => matchesFilters(r, { ...a, ...overrides })).length
  const totals = Object.fromEntries(Object.keys(groupNames).map(group => [group, count({ group })]))
  const mine = count({ mine: true })
  const n = list.length
  const any = !!(a.mine || a.area || a.phase)
  const summary = {
    open: `${n ? `还有 ${n} 条需求没做完${mine ? `，其中 ${mine} 条等你决定` : ''}。` : '目前没有未完成的需求。'}${totals.pending ? `另有 ${totals.pending} 条待归档。` : ''}`,
    pending: n ? `${n} 条需求已完成整项复核，等你决定是否归档。` : '整项复核通过后，由你决定什么时候归档。',
    archived: n ? `已有 ${n} 条需求归档，可查当时的决定和项目变更。` : '归档成功后，可以在这里追溯项目变更。',
    all: `共 ${n} 条需求${totals.stopped ? `，含 ${totals.stopped} 条已终止的历史需求` : ''}。`,
  }
  const filteredText = `筛选后有 ${n} 条${a.group === 'all' ? '' : groups[a.group]}需求${a.group === 'all' && totals.stopped ? `，含 ${totals.stopped} 条已终止` : ''}。`
  const tabs = Object.entries(groups).map(([k, t]) => {
    const chosen = a.group === k
    const tip = k === 'all' && totals.stopped ? `包含 ${totals.stopped} 条已终止的需求，只在「全部需求」里保留。` : ''
    return btn('group', `<span>${t}</span>${badge(totals[k], chosen ? 'green' : 'gray')}`, 'tab', `aria-pressed="${chosen}" data-group="${k}" aria-label="${t} ${totals[k]} 条"${tip ? ` data-tip="${tip}" aria-description="${tip}"` : ''}`)
  }).join('')
  const filters = `${select('area', '按模块筛选', { '': '全部模块', ...Object.fromEntries(Object.entries(modules).map(([id, m]) => [id, m[0]])) }, a.area)}
    ${select('phase', '按阶段筛选', { '': '全部阶段', ...stages, 'pending': '待归档', 'archived': '已归档', 'stopped': '已终止' }, a.phase)}
    ${select('order', '排序', { mine: '待我决定优先', desc: '编号从新到旧', asc: '编号从旧到新', stage: '阶段从后到前' }, a.order)}`
  const alt = totals.open ? 'open' : totals.pending ? 'pending' : 'all'
  const destination = Object.keys(groups).find(k => totals[k] && totals[k] === totals.all)
  const jump = g => btn('group', `查看${groups[g]}（${totals[g]}）`, 'text-link', `data-group="${g}"`)
  const empty = any
    ? `<span>${destination ? `符合条件的需求在「${groups[destination]}」里。` : '没有符合条件的需求。'}</span>${destination ? jump(destination) : ''}${btn('reset', '清除筛选', 'text-link')}`
    : `<span>${a.group === 'all' ? '还没有产品需求。' : `目前没有${groups[a.group]}的需求。`}</span>${totals[alt] ? jump(alt) : ''}`
  return `<div class="page-head home-heading"><div><h1>需求中心</h1><p class="list-summary"><span role="status">${any ? filteredText : summary[a.group]}</span>${any && n ? btn('reset', '清除筛选', 'text-link') : ''}</p></div>
    <label class="mine"><input type="checkbox" id="mine" ${a.mine ? 'checked' : ''}>只看需要我决定的 ${badge(mine, 'blue')}</label></div>
    ${ctx.message ? note(`${ctx.message} ${btn('show-pending', '查看待归档', 'text-link')}`) : ''}
    <section class="panel listing" aria-label="产品需求清单">
      <div class="list-tools"><div class="tabs" role="group" aria-label="按需求状态查看">${tabs}</div><div class="filters">${filters}</div></div>
      <div class="table-labels"><span>产品需求</span><span>当前进展</span><span>${a.group === 'archived' ? '归档记录' : '下一步'}</span></div>
      ${list.map(([id, r]) => listItem(id, r)).join('') || `<div class="empty">${empty}</div>`}
    </section>`
}
const ask = (r, v, items) => questions(items, `${r} ${v} · 星禾示例`)
function titleBar(ctx, actions = '') {
  const { r, reqs, v } = ctx
  const item = reqs[r]
  const draft = v !== 'V1'
  const phase = item.group === 'open' ? badge(stages[item.stage] + (item.stage === 3 ? '中' : ''), 'green', true) : ''
  return `${reqCrumbs(r)}<div class="page-head detail-head"><div><h1>${item.name} ${draft ? badge(v === 'V2' ? '下版草案' : '历史版本', 'orange') : phase + badge(item.status, item.color, true)}</h1>
  <div class="chips"><small>涉及功能</small>${featureLinks(item.features)}</div></div>
  <div class="actions">${r === 'R17' ? select('version', '需求版本', { V1: 'V1 · 本轮采用', V2: 'V2 · 下版草案', V0: 'V0 · 历史版本' }, v) : badge(`V1 · ${r === 'R15' || r === 'R16' ? '历史版本' : '本轮采用'}`)}${actions}</div></div>`
}
function reviewGraph(r, key) {
  if (key === 'state') {
    const states = {
      R17: [
        ['待审', '店长取消', '仍待审', 'gray', ruleUrl('C02')],
        ['待审', '核对通过', '已撤回', 'green', ruleUrl('C03')],
        ['已办结', '迟到撤回', '保持办结', 'orange', ruleUrl('C03')],
        ['已撤回', '重复提交', '保持撤回', 'gray', ruleUrl('C04')],
      ],
      R18: [
        ['待审', '要求补件', '待补件', 'orange'],
        ['待补件', '原单重提', '重新待审', 'blue', R('R18', 'timing')],
        ['已办结', '再次重提', '保持办结', 'gray'],
      ],
      R19: [
        ['待审', '未满 24 小时', '等待', 'gray'],
        ['待审', '满 24 小时', '已提醒', 'green', R('R19', 'cases')],
        ['已提醒', '再次触发', '不再提醒', 'gray'],
        ['已办结', '到达时限', '不提醒', 'gray'],
      ],
    }
    return transitions(states[r], `${r} 状态流转`)
  }
  const paths = {
    R17: [
      ['店长点击', '核对编号', '确认框', 'blue', ruleUrl('C02')],
      ['确认撤回', '服务端校验', '返回结果', 'green', ruleUrl('C03')],
      ['网络中断', '查原结果', '刷新两端', 'orange', ruleUrl('C04')],
    ],
    R18: [
      ['同一张单', '列表按首次', '26 小时', 'orange', R('R18', 'timing')],
      ['同一张单', '报表按重提', '2 小时', 'orange', R('R18', 'timing')],
    ],
    R19: [
      ['定时检查', '再查状态', '仍待审', 'blue'],
      ['查接收人', '按最新分配', '当前审核员', 'blue'],
      ['发送前', '按单去重', '只发一次', 'green', R('R19', 'cases')],
    ],
  }
  return transitions(paths[r], `${r} 处理与反馈`)
}
function reviews(r, s) {
  const waiting = r === 'R18'
  const content = [
    ['状态机', '每个状态可以做什么，怎么结束。', 'state', r === 'R17' ? '本人、本店、待审才能撤回。取消仍待审，审核先完成则保留办结结果。' : waiting ? '待补件在原单上重新进入待审，不允许从已办结回退。' : '进入待审后开始计时，转交时只认当前审核员。办结后停止。'],
    ['前后端逻辑闭环', '从点击、处理到刷新，结果能否对上。', 'loop', r === 'R17' ? '确认才发请求。服务端核对并去重，各端刷新，断网先查结果。' : waiting ? '列表按首次提交计时，报表按重新提交计时。同一单显示的处理时长不一致。' : '发送前再查状态和审核员。重复触发只发一次，办结后不发。'],
  ]
  return panel('需求规则审核', `<div class="reviews">${content.map(([t, d, k, review], i) => {
    const blocked = waiting && i === 1
    const verdict = blocked ? '审核受阻' : '已通过'
    const recover = blocked ? '产品经理统一计时起点，更新列表与报表用例，再独立送审。' : '无未决问题。如规则变更，暂停关联工作，按新版本重审。'
    return expander(k, `<div><b>${t}</b><small>${d}</small></div>${badge(verdict, blocked ? 'orange' : 'green')}`, `<div class="review-detail"><b>${r} V1 · ${t}审核</b><p>${review}</p>${reviewGraph(r, k)}<p>${recover}</p>${expander(`${k}-raw`, '查看原始记录', `<p>${r}-V1-${i ? 'FE-BE' : 'FSM'} · 独立${i ? '交互' : '状态'}审核员 · ${verdict}</p><p>${review}${blocked ? '计时口径待确认。' : '未发现未决规则问题。'}</p>`)}</div>`)
  }).join('')}${note(waiting ? '闭环审核受阻，相关开发已暂停。' : r === 'R17' && s < 2 ? '规则审核通过，仍需按实际表现验收。' : '两项规则审核均已通过，实测另行核对。')}</div>`, '<small>V1</small>', 'reviews', 'review-card')
}
function story() {
  const body = `<div class="why"><p>店长提交后发现填错了，现行流程只能等待审核员处理。</p>
    <strong>希望在审核前由本人撤回，减少来回沟通。</strong>
    <div>${badge('本次允许', 'green')}<span>只撤回本人在本店提交、仍待审核的申请。成功后只通知申请人。</span>
    ${badge('本次不做')}<span>不能代撤，不能改已审核的单。本轮不设 30 分钟时限。</span></div></div>`
  return panel('为什么做', body, '', 'overview', 'why-panel')
}
function flow(s) {
  const nodes = Object.entries(rules).map(([id, [title, hint]], i) => {
    const red = i === 1 && s < 2
    return `${i ? `<div class="connector">${i === 3 ? '<small>符合</small>' : ''}${icon('flow', 23)}</div>` : ''}
      ${link(ruleUrl(id), `<b>${title}${i === 1 ? icon('arrow', 13) : ''}</b><small>${hint}</small>`, `flow-node ${red ? 'red' : i === 3 || i === 1 ? 'green' : ''}`, `data-tip="${id} · ${title}"`)}`
  }).join('')
  return panel('撤回时会发生什么？', `<div class="flow"><div class="nodes">${nodes}
    <div class="cancel-branch">取消后保持原状</div><div class="denied-branch">审核已完成，保留审核结果。</div></div>
    <small>断网时先查结果，再决定是否重试。重复点击不会重复撤回或通知。</small></div>`, btn('start-walk', `${icon('play', 14)}试走撤回流程`, 'text-link', 'aria-haspopup="dialog"'), 'flow', 'flow-panel')
}
function statusBox(s) {
  const passed = s >= 2
  const [headline, copy] = [
    ['手机端跳过了二次确认', '店长还没核对申请，就可能直接撤回。'],
    ['手机端已修复，等独立复验', '修复包已交付。没有同版通过证据前，保留原缺口。'],
    ['两端均已通过实测', '独立复核人还需核对本轮全部交付。'],
    ['整项复核已通过', '本轮范围已完成，等待你决定是否整项归档。'],
  ][s]
  return panel('这条需求的任务与验收', `<div class="status-body">
    ${link(ruleUrl(), `<strong>${headline}</strong><p>${copy}</p><div class="verdicts"><span>${icon('check')}电脑端通过</span><span class="${passed ? '' : 'danger'}">${icon(passed ? 'check' : 'close')}手机端${passed ? '通过' : s ? '待复验' : '失败'}</span></div>`, `verdict ${passed ? '' : 'fail'}`)}
    <div class="task-short">${link(R('R17', 'T07'), s ? 'T07 已修复' : 'T07 修复中', 'sub-link')} <i>·</i> ${link(R('R17', 'T08'), passed ? 'T08 复验通过' : s ? 'T08 等待独立复验' : 'T08 修复后独立复验', 'sub-link')}</div>
    ${go(ruleUrl(), '查看二次确认的实测证据和修复进度', 'text-link wide')}</div>`, link(R('R17', 'tasks'), `已完成 ${Math.min(8, 6 + s)} / 8 项任务`, 'sub-link'), 'delivery', 'status-box')
}
function taskList(s) {
  const one = (i) => {
    const [name, role, desc, rule] = tasks[i]
    const id = taskId(i)
    const related = [go(ruleUrl(rule), rules[rule][0]), go(R('R17', 'reviews'), '两项规则审核'), go(R('R17', 'cases'), '用例审核记录'), go(ruleUrl(rule), '重新校验'), go(ruleUrl(rule), '撤回结果'), go(evidenceUrl(), '手机端首轮实测'), go(ruleUrl('C02', 'repair'), '修复与联调'), s >= 2 ? go(evidenceUrl('mobile', 'T08'), '独立复验记录') : go(ruleUrl('C02', 'repair'), '复验条件')][i]
    return expander(id, `<b>${id}\u3000${name}</b>${badge(...taskState(i, s))}`, `<div class="task-body"><small>${role} · R17 V1</small><p>${desc}</p>${i === 6 && s ? '<p>修复包 1.9-rc2 已完成代码复审和联调，交独立测试工程师。</p>' : ''}${related}</div>`)
  }
  const rest = tasks.map((_, i) => i).filter(i => taskState(i, s)[0] === '已完成')
  return panel('本需求的任务', `<div class="padded">${[6, 7].filter(i => !rest.includes(i)).map(one).join('')}${expander('finished', `已完成的任务（${rest.length}）`, rest.map(one).join(''), s >= 2)}</div>`, `${rest.length} / 8 项`, 'tasks')
}
function acceptance(s) {
  const pass = s >= 2
  return panel('验收明细', `<div class="padded">
    ${[...new Set(['C02', ...Object.keys(rules)])].map(id => row(rules[id][0], `${badge(!pass && id === 'C02' ? '存在缺口' : '已满足', !pass && id === 'C02' ? 'red' : 'green')} ${go(ruleUrl(id, 'results'), id === 'C02' ? (pass ? '电脑通过，手机独立复验通过' : s ? '已修复，手机端待复验' : '手机失败，电脑通过') : '两端实测通过')}`)).join('')}
    ${expander('cases', '验收用例审核 · 已通过', `<p>R17 V1 · T03 · 验收负责人已核对用例。确认和取消必须分开执行，两端均须实测。</p><p>覆盖他人、跨店、已审核、并发审核、断网重试、重复点击和迟到响应。以各端实际记录判断交付结果。</p>`)}
    ${expander('review-all', `整项独立复核 · ${s === 3 ? '已通过' : '待完成'}`, `<p>${s === 3 ? 'R17 V1 · 第 1 轮 · 复核人林宁。已逐项核对 C01 至 C04 两端实测、T08 补验记录及三项模块变更。无遗留问题，等待本人决定。' : '两端全部必验项通过后，由未参与修复和复验的复核人独立核对整项范围。'}</p>`)}
  </div>`, go(archiveUrl(), '看归档条件'), 'acceptance')
}
function development() {
  return panel('本轮资料', `<div class="padded">
    ${expander('original', '需求原话与背景', '<p>「店长填错时想撤回。」门店店长在审核前发现填报错误，只能另行联系审核员。期望本人核对后自行撤回。</p>')}
    ${expander('scope', '影响的功能与现行依据', `${row('申请管理', `${featureLinks(['query'])}\u3000增加本人撤回入口。`) + row('审核处理', `${featureLinks(['queue', 'review'])}\u3000保留抢先完成的结果。`) + row('消息通知', `${featureLinks(['result'])}\u3000撤回成功仅通知一次。`)}<small>以上为拟议变化。点击功能查看现行说明 1.8。</small>`)}
    ${expander('implementation', '研发方案、依赖与实际改动', row('实现方案', '统一确认组件，服务端按操作编号去重，刷新两端待办。') + row('依赖', '申请与审核状态、门店身份、消息服务。') + row('首轮改动', '实现撤回入口、权限核对与结果通知。手机端的确认时点需单独核对。') + go(P('tech', 'query', 'components'), '查看现行查询架构'))}
  </div>`, share(), 'sources')
}
function req17(ctx) {
  const s = ctx.scene
  const pass = s >= 2
  const qs = ask('R17', 'V1', [
    ['这次改动影响哪些功能？', R('R17', 'scope')],
    pass ? ['手机端复验结果如何？', evidenceUrl('mobile', 'T08', 'actual')] : ['为什么手机端没通过？', evidenceUrl('mobile', 'T06', 'actual')],
    pass ? ['整项交付复核到哪了？', R('R17', 'review-all')] : ['还有哪些任务没有完成？', R('R17', 'tasks')],
    [s === 3 ? '归档后会更新什么？' : '距离归档还差什么？', archiveUrl(s === 3 ? 'changes' : 'gate')],
  ])
  const sections = ['overview', 'flow', 'tasks', 'acceptance', 'reviews', 'sources']
  const chapters = `<nav class="chapters" aria-label="本需求章节">${sections.map((k, i) => link(R('R17', k), ['产品目标', '撤回流程', '任务清单', '验收明细', '规则审核', '本轮资料'][i], '')).join('')}</nav>`
  return `${titleBar(ctx, go(archiveUrl(), '看归档条件', 'btn'))}
    <div class="columns detail-grid">${story()}${statusBox(s)}${flow(s)}${reviews('R17', s)}
      ${chapters}<div class="columns detail-more">
        <div class="stack">${taskList(s)}${acceptance(s)}${development()}</div>
        <div class="stack">${qs}${scenePicker(s)}</div>
      </div>
    </div>`
}
function otherVersion(ctx) {
  const v = ctx.v
  const draft = v === 'V2'
  const url = id => R('R17', id, { v })
  const qa = [[draft ? '30 分钟从哪算起？' : '最初想解决什么？', url('overview')], ['这一版能用于验收吗？', url('acceptance')], ['和本轮规则有什么区别？', url('scope')]]
  return `${titleBar(ctx)}${note(draft ? 'V2 仍是草案。30 分钟限制没有纳入本轮 V1。' : 'V0 是讨论时的历史版本，已由 V1 取代。', 'orange')}
    <div class="columns"><div class="stack">${panel(draft ? '撤回时间限制' : '最初的撤回想法', `<div class="padded">${row('产品目标', draft ? '拟从提交成功时开始计时，30 分钟内允许撤回。审核员先处理完时仍以审核结果为准。' : '让填错的店长有机会在审核前自行纠正。最初未明确由谁撤回。', 'overview')}${row('版本差异', draft ? 'V1 没有 30 分钟限制。V2 需要另行核对临界时刻与断网恢复。' : 'V1 限本人、本店且仍待审。V0 没有明确这些边界。', 'scope')}${row('撤回流程', draft ? '选择申请 → 判断时间与状态 → 二次确认 → 重新核对。' : '从申请详情提出撤回，确认方式尚未确定。', 'flow')}${row('审核', draft ? '状态机与前后端逻辑闭环均待审核。' : '早期讨论稿，未进入独立审核。', 'reviews')}${row('任务', '还没安排开发。', 'tasks')}${row('验收', '未验证。本版没有可用的实测记录，不能用于本轮交付。', 'acceptance')}${row('资料来源', `R17 ${v} · ${draft ? '下版讨论稿' : '历史原话'}`, 'sources')}</div>`, share())}</div>${ask('R17', v, qa)}</div>`
}
function early(ctx) {
  const r = ctx.r
  const is19 = r === 'R19'
  const jump = id => R(r, id)
  const qs = is19 ? [['什么时候提醒谁？', jump('rule')], ['怎样才算验收通过？', jump('cases')], ['这次开工包含什么？', jump('permission')], ['暂缓会怎样？', jump('later')]] : [['为什么保留原单号？', jump('why')], ['计时起点有什么分歧？', jump('timing')], ['谁来解除审核阻塞？', jump('loop')], ['现行做法是什么？', featureUrl('duration', 'outcome')]]
  const intro = is19 ? '「待办超过一天，很容易漏掉。」让当前审核员及时收到一次提醒。' : '「每次补件都换单号，前后记录对不上。」店长需要沿原申请补齐资料并再次提交。'
  const propose = is19 ? '进入待审 → 满 24 小时 → 再查状态和当前审核员 → 仅提醒一次。已办结不发，改派后只发给当前审核员。' : '审核员退回并写明缺件 → 店长在原单补齐 → 重新提交 → 沿原编号回到待审，保留每次记录。'
  const block = is19
    ? panel('有两件事等你分别决定', `<div class="padded">${row('1　验收条件', `<p>未满 24 小时不提醒，满时仍待审只发一次。改派只提醒当前人，办结或重复触发不再发。</p><p>建议同意以上用例。仅确认怎样算做好，仍需单独决定是否开工。</p>${copyButton('星禾 R19 V1 · 我同意上述验收用例，覆盖未满、满 24 小时、改派、办结和重复触发。本意见仅确认用例。', '复制用例意见')}`, 'cases')}
    ${row('2　范围与开工', `<p>建议本轮只做待审计时与站内提醒，不发短信，不升级到主管。若同意开工，按这个范围安排开发。</p>${copyButton('星禾 R19 V1 · 验收条件确认后，我同意本轮仅做待审计时与站内单次提醒，并按此范围开工。', '复制开工意见')}`, 'permission')}
    ${row('也可以暂缓', `<p>保留当前方案，暂不安排开发。可在可信对话中补充意见。</p>${copyButton('星禾 R19 V1 · 暂缓决定，保持待确认。', '复制暂缓意见')}`, 'later')}
    ${note('复制不会批准用例或开工。需在可信对话中分别确认，核实回执后才可改变状态。')}</div>`, badge('等你确认', 'blue'))
    : panel('计时起点还没定', `<div class="padded">
    ${row('沿用首次提交', '周一 9 点提交，周二 9 点补齐，周二 11 点办结，共 26 小时。包含店长补件时间。')}
    ${row('从重提开始', '同一张单只计重提后的 2 小时，便于核对审核效率。')}
    ${row('建议与下一步', `<p>建议保留首次提交时间，审核用时从重提开始。产品经理需统一列表与报表口径，补上用例后重新送审。</p>${copyButton('星禾 R18 V1 · 建议保留原单号与首次提交时间，审核时长按重提时间计算。请产品经理统一口径后重审。', '复制跟进意见')}`)}
    ${locked('安排开发', '计时起点有分歧。产品经理统一口径并通过两项审核后才能安排开发，示例只读。')}</div>`, badge('待确认', 'orange'), 'timing')
  return `${titleBar(ctx, share())}<div class="columns"><div class="stack">${panel('为什么做', `<div class="padded"><p>${intro}</p>${row('本轮规则', propose, 'rule')}</div>`, '', 'why')}${block}${panel('任务与验收', `<div class="padded">${row('开发', `还没安排开发。${is19 ? '等待你确认用例和开工范围。' : '计时规则定稿前暂停相关工作。'}`)}${row('实际验收', '未验证。尚无执行记录。')}</div>`)}</div><div class="stack">${reviews(r, ctx.scene)}${ask(r, 'V1', qs)}</div></div>`
}
function historic(ctx) {
  const archived = ctx.r === 'R16'
  const id = ctx.r
  return `${titleBar(ctx, share())}<div class="columns">${panel(archived ? '整项归档记录' : '终止记录', `<div class="padded">${row('当时的目标', ctx.reqs[id].goal, 'why')}${row('本人决定', archived ? 'R16 V1 · 第 1 轮，全部必验项及独立复核已通过。本人已确认整项归档，纳入说明 1.8。' : '站内待办已能满足日常需要，停止短信方案。未归档，未更改项目说明。', 'record')}${row('正式资料', archived ? go(featureUrl('export'), '查看 1.8 的导出明细') : go(featureUrl('todo'), '查看现行待办规则'), 'source')}</div>`)}${ask(id, 'V1', [['当时为什么提出？', R(id, 'why')], ['最后怎么决定的？', R(id, 'record')], ['现行规则在哪里？', featureUrl(archived ? 'export' : 'todo', 'conditions')]])}</div>`
}
export function requirementsPage(ctx) {
  const { r, v, rule, record, device, view } = ctx
  if (!r)
    return rule || record || device || view || v ? undefined : home(ctx)
  if (!Object.hasOwn(ctx.reqs, r) || !['V1', 'V2', 'V0'].includes(v))
    return
  if ((rule || record || device || view || v !== 'V1') && r !== 'R17')
    return
  if (v !== 'V1')
    return (rule || device || record || view) ? undefined : otherVersion(ctx)
  if (view)
    return view === 'archive' && !rule && !record && !device ? archivePage(ctx) : undefined
  if (rule && !Object.hasOwn(rules, rule))
    return
  if (device || record)
    return rule && ['mobile', 'desktop'].includes(device) && (record === 'T06' || (record === 'T08' && device === 'mobile' && rule === 'C02')) ? recordPage(ctx) : undefined
  if (rule)
    return rulePage(ctx)
  if (r === 'R17')
    return req17(ctx)
  return ['R19', 'R18'].includes(r) ? early(ctx) : historic(ctx)
}
