import { features, moduleFor, modules } from './data.js'

import { badge, btn, crumbs, esc, expander, featureLinks, featureUrl, go, icon, link, navItems, note, P, panel, questions, R, row, share, symbol, transitions } from './ui.js'

const modUrl = m => P('module', '', '', { m })
const techUrl = f => P('tech', f, 'components')
const topics = [
  ['谁能提交申请？', featureUrl('submit', 'conditions'), '门店店长 · 申请管理', 'person', 'blue'],
  ['被退回后怎么办？', P('business', '', 'supply'), '查看补件分支与重新提交条件', 'layers', 'purple'],
  ['怎么计算处理时长？', featureUrl('duration', 'outcome'), '运营主管 · 时效分析', 'clock', 'orange'],
  ['申请提交后能自己撤回吗？', featureUrl('query', 'withdraw')],
]
const q = items => questions(items, '星禾 · 现行说明 1.8')
const trail = (...parts) => crumbs([['项目全景', P()], ...parts])
function overviewQuestions() {
  return `<details class="panel picks" ${matchMedia('(min-width: 801px)').matches ? 'open' : ''}><summary><h2>想查什么？</h2>${icon('down')}</summary><div>${topics.slice(0, 3).map(([t, u, d, i, c]) => link(u, `<span class="symbol ${c}">${icon(i, 21)}</span><div><b>${t}</b><small>${d}</small></div>${icon('arrow')}`, 'pick')).join('')}</div>
${link(topics[3][1], `<b>${topics[3][0]}</b><p>现行说明 1.8 未提供这个功能。<br>线上实际情况需要另查运行记录。</p>`, 'answer blue')}</details>`
}
const journey = [
  ['提交申请', '门店店长', 'submit', '填写资料并确认提交，系统分配申请编号。'],
  ['进入待审', '系统分配', 'queue', '按门店所属区域分给审核员，生成一条待办。'],
  ['通过或驳回', '区域审核员', 'review', '审核材料，记录审核意见。缺资料时走补件分支。'],
  ['收到结果', '申请人', 'result', '从审核结果通知回到原申请查看详情。'],
  ['统计办结时效', '运营主管', 'duration', '按门店和日期统计已办结单据的处理时长。'],
]
function track() {
  return `<div class="track">${journey.map(([title, who, f], i) => link(P('business', '', `step-${f}`), `<span>${i + 1}</span><div><b>${title}</b><small>${who}</small></div>`, 'track-step')).join(icon('flow', 25))}</div>`
}
function related(ctx, m = ctx.m, f = ctx.f) {
  return Object.entries(ctx.reqs).filter(([,r]) => ['open', 'pending'].includes(r.group) && (!m || r.areas.includes(m)) && (!f || r.features.includes(f)))
}
function scopeOf(r, m, f) {
  return r.features.filter(k => (!m || moduleFor(k) === m) && (!f || f === k)).map(k => features[k][0]).join('、')
}
function mapCard(m, ctx) {
  const [name, who,,,items] = modules[m]
  const labels = items.map(k => features[k][0].replace('通过或驳回', '审批').replace('审核结果通知', '审核结果'))
  const short = ({ apply: ['暂存', '提交', '查询'], check: ['待审', '审批', '补件'], notice: ['待办', '结果', '已读'], stats: ['统计', '时长', '导出'] })[m]
  const card = link(modUrl(m), `<div>${symbol(m)}<div><strong>${name}</strong><small>${who}</small></div>${icon('arrow')}</div><p><span class="module-full">${labels.join(' · ')}</span><span class="module-short">${short.join(' · ')}</span></p>`, 'module-box')
  const pins = ctx.impact
    ? related(ctx, m).sort(([a], [b]) => a.localeCompare(b)).map(([id, r]) => {
        const title = esc(`${id} · ${r.name}（V1） · ${r.status} · 拟改动${scopeOf(r, m)}`)
        return link(R(id), id, `map-pin ${r.color}`, `aria-label="${title}" data-tip="${title}"`)
      }).join('')
    : ''
  return `<div class="map-unit ${m}">${card}${pins ? `<div class="map-pins" role="group" aria-label="${name}的在研需求">${pins}</div>` : ''}</div>`
}
function overview(ctx) {
  const legend = ctx.impact ? related(ctx).map(([,r]) => `<span class="legend-item ${r.color}">${r.status}</span>`).join('') : ''
  const caption = ctx.impact
    ? `<div class="map-caption with-pins"><div class="map-legend"><b>拟议改动</b>${legend}</div>${go(P('overview', '', 'impact'), '查看影响清单')}</div>`
    : '<p class="map-caption">选择模块后，依次查看功能、使用条件、操作结果和原文。</p>'
  const map = `<div class="map${ctx.impact ? ' with-impact' : ''}">
    <svg class="wires" viewBox="0 0 800 300" preserveAspectRatio="none" aria-hidden="true">
    <g stroke="#8aa7ff" stroke-width="1.8" stroke-dasharray="4 4" fill="none"><path d="M235 68h33c31 0 15 70 57 74M235 231h33c31 0 15-80 57-84M565 68h-33c-31 0-15 70-57 74M565 231h-33c-31 0-15-80-57-84"/></g>
    <g fill="#6785ed"><circle cx="268" cy="68" r="3.5"/><circle cx="532" cy="68" r="3.5"/><circle cx="268" cy="231" r="3.5"/><circle cx="532" cy="231" r="3.5"/></g></svg>
    ${mapCard('apply', ctx)}${mapCard('check', ctx)}
    ${link(P('business'), '<img src="/store.svg" width="180" height="115" alt=""><strong>星禾门店运营</strong><span>查看业务主线</span>', 'store')}
    ${mapCard('notice', ctx)}${mapCard('stats', ctx)}
    </div>${caption}`
  return `<div class="columns panorama">${panel('系统全景 <small>4 个模块 &nbsp;/&nbsp; 12 个功能</small>', map, link(P('catalog'), '按模块查看'), 'map', 'map-panel')}${overviewQuestions()}</div>${ctx.impact ? impact(ctx) : ''}
    ${panel('业务主线 <small>正常办结</small>', track(), link(P('business'), '查看业务流程图'), 'mainline', 'line-panel')}`
}
function impact(ctx) {
  const list = related(ctx)
  const overlap = (!ctx.m || ctx.m === 'apply') && list.some(([r]) => r === 'R17') && list.some(([r]) => r === 'R18')
  return panel('拟议改动 <small>不改变现行说明 1.8</small>', `<div class="impact-list">${list.map(([id, r]) => link(R(id), `${badge('拟议', 'green')}<b>${id} · ${r.name}</b><span>V1</span><span>${scopeOf(r, ctx.m, ctx.f)}</span>${badge(r.status, r.color, true)}${icon('arrow')}`, 'impact-item')).join('') || '<p>当前可查看的需求中，没有关联这项功能的拟议改动。</p>'}</div>${overlap ? '<p class="overlap">R17 和 R18 都涉及「查询申请」，改动可能交叉，还需核对具体规则。</p>' : ''}`, btn('impact', '关闭影响层', 'text-link'), 'impact', 'impact')
}
function business() {
  return `${panel('从提交到办结', track(), link(featureUrl('query'), '查询申请'), 'route', 'line-panel')}
    <div class="columns"><div class="stack">${panel('角色交接', `<div class="padded">${journey.map(([title, who, f, d], i) => row(`${i + 1}\u3000${who}`, `${go(featureUrl(f), title)}<p>${d}</p>`, `step-${f}`)).join('')}</div>`)}
      ${panel('退回与补件', `<div class="padded">${transitions([
        ['待审', '列出缺少的材料', '待补件', 'orange', featureUrl('supplement')],
        ['待补件', '店长补齐并重提', '新单待审', 'blue', featureUrl('submit')],
        ['新单待审', '再次审核', '办结或补件', 'green', featureUrl('review')],
      ], '退回补件分支')}${row('区域审核员', '写明缺少哪些材料，退回给原申请人。原单进入待补件。')}${row('门店店长', '查看补件通知，补齐所列材料后重新提交。现行流程会生成新单号。')}${row('系统', '重新分配待审，新单单独计时。')}<div class="chips">${featureLinks(['supplement', 'submit', 'query'])}</div></div>`, '', 'supply')}</div>${q([topics[0], topics[1], topics[2], topics[3]])}</div>`
}
function directory(m) {
  const keys = m ? [m] : Object.keys(modules)
  const items = keys.map((k) => {
    const [name, who,,,ids] = modules[k]
    return panel(`${symbol(k)}${name}<small>${who}</small>`, `<div class="directory">${ids.map(f => link(featureUrl(f), `<div><b>${features[f][0]}</b><small>${features[f][1]}</small></div>${icon('arrow', 19)}`, 'dir-item')).join('')}</div>`, m ? `<small>${ids.length} 项现行功能</small>` : go(modUrl(k), '查看模块'), k)
  }).join('')
  const qs = m === 'apply' ? [['谁可以提交申请？', topics[0][1]], ['提交后还能撤回吗？', topics[3][1]], topics[1], ['谁能看见我的草稿？', featureUrl('draft', 'outcome')]] : m ? modules[m][4].map(f => [`${features[f][0]}有什么条件？`, featureUrl(f, 'conditions')]) : topics
  return `<div class="columns"><div class="stack">${items}${m ? panel('在业务流程中的位置', `<div class="padded">${row('操作角色', modules[m][1])}${row('主要职责', ({ apply: '准备材料、发起申请、跟进审核结果。', check: '受理待审申请，做出决定或要求补件。', notice: '交接待办，告知处理结果。', stats: '核对各门店办结件数和处理时长。' })[m])}${go(P('business'), '查看业务流程图')}</div>`) : ''}</div>${q(qs)}</div>`
}
const components = {
  page: ['门店与运营客户端', '展示当前角色可用的页面，保留筛选条件与异常提示。'],
  service: ['业务服务', '根据身份和门店校验权限，分别处理读取与写入。'],
  data: ['业务数据', '按门店和申请编号保存状态、时间及必要的操作记录。'],
}
const layerNames = { apply: ['门店申请页', '申请服务', '申请与草稿表'], check: ['区域审核页', '审核服务', '申请与审核记录'], notice: ['消息中心', '消息服务', '通知与已读记录'], stats: ['时效报表页', '统计服务', '办结时效视图'] }
const techTopics = [['查询申请会读取什么？', techUrl('query')], ['补件由哪个服务处理？', techUrl('supplement')], ['在哪里查看结果？', featureUrl('result', 'entry')]]
// Architecture view and function drill-down share the same component links.
const componentUrl = (f, component, m) => P('component', f, '', { component, m })
// 直接复用页面名称和链接，搜索结果只涉及项目现行说明。
export function projectShortcuts(term) {
  const result = (title, desc, url) => link(url, `<b>${title}</b>${badge('1.8', 'blue')}<small>${desc}</small>`, 'hit-head')
  const alias = { 审批: 'review', 审核申请: 'review', 补件: 'supplement', 查申请: 'query', 办结时效: 'duration', 导出报表: 'export' }
  const feature = Object.hasOwn(alias, term) && alias[term]
  if (feature)
    return result(features[feature][0], features[feature][1], featureUrl(feature))
  const places = [
    ['系统全景', ['系统全景图', '项目全景'], '查看四个业务模块和使用角色。', P()],
    ['业务流程', ['业务流程图', '业务主线', '业务中心'], '查看正常办结和退回补件。', P('business')],
    ['功能架构', ['功能架构图', '功能目录', '功能中心'], '按模块查找现行功能。', P('catalog')],
    ['技术架构', ['系统架构图', '系统架构', '架构图', '技术架构图'], '从页面、服务或数据源反查功能。', P('tech')],
    ['版本历史', ['历史版本', '归档记录'], '查看现行版本的来源和历史。', P('versions')],
  ]
  const place = places.find(([title, aliases]) => title === term || aliases.includes(term))
  if (place)
    return result(place[0], place[2], place[3])
  for (const [m, [title, role,,,ids]] of Object.entries(modules)) {
    if (title === term)
      return result(title, `${role} · ${ids.map(f => features[f][0]).join('、')}`, modUrl(m))
    const index = layerNames[m].indexOf(term)
    if (index >= 0)
      return result(term, `${title} · 查看组件职责、关联功能和依据`, componentUrl('', Object.keys(components)[index], m))
  }
  const diagrams = [
    ['功能流程', ['功能流程图', '流程图', '操作流程'], f => featureUrl(f, 'process')],
    ['状态流转', ['状态机', '状态图', '状态流转图'], f => featureUrl(f, f === 'query' ? 'process' : 'states')],
    ['调用时序', ['调用时序图', '时序图', '时序'], f => P('tech', f, 'sequence')],
    ['数据流', ['数据流图'], f => P('tech', f, 'dataflow')],
  ]
  for (const [label, aliases, url] of diagrams) {
    const suffix = [label, ...aliases].find(x => term.endsWith(x))
    if (!suffix)
      continue
    const name = term.slice(0, -suffix.length).replace(/的$/, '')
    const hits = Object.entries(features).filter(([id, item]) => !name || item[0] === name || alias[name] === id)
    if (hits.length)
      return hits.map(([f, [title]]) => result(`${title} · ${label}`, modules[moduleFor(f)][0], url(f))).join('')
  }
  return ''
}
function architecture() {
  const rows = Object.entries(modules).map(([m, [name, role,,,fs]]) => {
    const chain = Object.keys(components).map((key, i) => link(componentUrl('', key, m), `<small>${['客户端', '服务', '数据源'][i]}</small><b>${layerNames[m][i]}</b>`, 'tech-node')).join(icon('flow', 20))
    return `<div class="system-layer">${link(modUrl(m), `${symbol(m)}<div><b>${name}</b><small>${role}</small></div>`, 'layer-label')}<div class="tech-path">${chain}</div><div class="layer-links">${fs.map(k => go(techUrl(k), features[k][0])).join('')}</div></div>`
  }).join('')
  return `${panel('系统架构', `<div class="system-map">${rows}</div>`, '<small>选择组件反查功能，选择功能查看调用时序和数据流</small>', 'components')}
    <div class="columns">${panel('业务如何衔接', `<div class="padded">${transitions([
      ['店长提交', '分配待审申请', '区域审核', 'blue', techUrl('queue')],
      ['审核处理', '通知申请人', '消息中心', 'green', techUrl('result')],
      ['已办结', '按门店汇总', '时效分析', 'orange', techUrl('duration')],
    ], '跨模块业务关系')}</div>`, go(P('business'), '查看业务流程'))}${q(techTopics)}</div>`
}
const actions = {
  draft: ['保存草稿', '写入个人草稿', '草稿编号', '保留编辑入口'],
  submit: ['提交材料', '生成申请与编号', '待审状态', '显示提交结果'],
  query: ['按条件查询', '读取本店申请', '匹配的申请记录', '展示申请详情'],
  queue: ['查看待审', '读取分配记录', '当前待审单', '按时间排序'],
  review: ['提交审核意见', '校验并保存结果', '最新状态', '移出待审列表'],
  supplement: ['退回补件', '保存缺少的材料', '待补件状态', '显示补件要求'],
  todo: ['打开待办', '读取当前待办', '所属单号', '前往对应申请'],
  result: ['查看通知', '读取审核结果', '意见与单号', '显示处理结果'],
  read: ['打开未读消息', '更新已读状态', '剩余未读数', '刷新未读标记'],
  report: ['选择日期与门店', '查询办结明细', '按门店汇总', '显示办结件数'],
  duration: ['查询处理时长', '读取起止时间', '办结与待审时间', '显示用时'],
  export: ['申请导出', '查询授权范围', '办结明细', '生成明细表'],
}
function sequence(f, names) {
  const cols = names.map(n => `<b>${n}</b>`).join('')
  const steps = actions[f].map((msg, i) => `<div class="call-step ${i === 1 || i === 2 ? 'second' : ''} ${i > 1 ? 'response' : ''}"><span>${i + 1}\u3000${msg}</span></div>`).join('')
  return `<div class="lifelines" role="group" aria-label="${features[f][0]}的调用时序"><div class="actors">${cols}</div>${steps}</div>
  <p class="tech-caption">按编号从上往下读。服务端先核对访问权限，虚线表示返回的结果。</p>`
}
function dataflow(f, names) {
  const [request, process, reply, display] = actions[f]
  return transitions([
    [names[0], request, names[1], 'blue'],
    [names[1], process, names[2], 'purple'],
    [names[2], reply, names[1], 'green'],
    [names[1], display, names[0], 'green'],
  ], `${features[f][0]}的数据流`)
}
function tech(ctx) {
  if (!ctx.f && !ctx.component)
    return architecture()
  const f = ctx.f
  const m = f ? moduleFor(f) : ctx.m
  const names = layerNames[m]
  const comp = ctx.component
  const [name, who,,,functions] = modules[m]
  if (comp) {
    const idx = Object.keys(components).indexOf(comp)
    const jump = id => P('component', f, id, { component: comp, m: f ? undefined : m })
    const back = f ? go(techUrl(f), '回到功能对应的技术图') : go(P('tech'), '回到系统架构')
    const prompts = [['这个组件负责什么？', jump('responsibility')], ['哪些功能依赖这个组件？', jump('related')], ['架构依据在哪里？', jump('component-source')]]
    const source = `<p>${name} · ${names.join(' → ')}。</p><p>服务对象为${who}。${f ? features[f][3] : `支持${functions.map(k => features[k][0]).join('、')}。`}</p>`
    return `<div class="columns"><div class="stack">${panel(names[idx], `<div class="padded">${row('组件职责', components[comp][1], 'responsibility')}${row('关联功能', `<div class="chips">${featureLinks(functions)}</div>`, 'related')}${row('设计依据', `架构清单 1.8 · ${name} · ${components[comp][0]}`)}${expander('component-source', '查看组件原件', source)}</div>`, share())}${back}</div>${q(prompts)}</div>`
  }
  const prompts = [
    [`谁能使用「${features[f][0]}」？`, featureUrl(f, 'conditions')],
    ['按什么顺序处理？', P('tech', f, 'sequence')],
    ['哪些数据会返回？', P('tech', f, 'dataflow')],
    ['遇到异常怎么办？', featureUrl(f, 'exception')],
  ]
  const nodes = Object.keys(components).map((k, i) => link(componentUrl(f, k), `<small>${['客户端', '服务', '数据源'][i]}</small><b>${names[i]}</b>`, 'tech-node')).join(icon('flow', 24))
  return `<div class="columns"><div class="stack">${panel('按功能查看', `<div class="padded chips">${Object.entries(features).map(([k, item]) => link(techUrl(k), item[0], `chip ${k === f ? 'chosen' : ''}`)).join('')}</div>`)}
    ${panel(`${features[f][0]}的实现`, `<div class="padded"><div class="tech-path">${nodes}</div><p>点击组件可反查关联功能和来源。</p>
    ${expander('sequence', '调用时序', sequence(f, names) + note(`例外处理\u3000${features[f][4]}`))}
    ${expander('dataflow', '数据流', dataflow(f, names) + note(features[f][3]))}
    ${expander('source', '架构原件', `<p>架构清单 1.8 · ${features[f][5]}\u3000${names.join(' / ')}。${features[f][2]}</p>`)}</div>`, go(featureUrl(f), '查看功能'), 'components')}</div>${q(prompts)}</div>`
}
function featureStates(f) {
  const apply = [
    ['个人草稿', '店长提交', '待审', 'blue', featureUrl('submit')],
    ['待审', '材料不全', '待补件', 'orange', featureUrl('supplement')],
    ['待补件', '新编号重提', '新单待审', 'blue', featureUrl('submit')],
    ['待审', '审核结束', '通过或驳回', 'green', featureUrl('review')],
  ]
  const notify = [
    ['待发送', '送达接收人', '未读', 'blue'],
    ['未读', '本人打开', '已读', 'green', featureUrl('read')],
    ['已读', '重复打开', '保持已读', 'gray'],
  ]
  const states = {
    query: [
      ['输入条件', '有记录', '查看详情', 'green'],
      ['输入条件', '无记录', '调整条件', 'gray'],
      ['读取失败', '保留条件', '联网重试', 'orange'],
    ],
    draft: [['编辑中', '暂存成功', '个人草稿', 'blue'], ['编辑中', '保存失败', '保留输入', 'orange'], apply[0]],
    read: notify.slice(1),
    export: [['选择范围', '有办结明细', '生成报表', 'green'], ['选择范围', '没有记录', '调整条件', 'gray'], ['导出失败', '重试', '重新导出', 'orange']],
    report: [['待审', '办结', '计入统计', 'green'], ['未办结', '查询报表', '暂不统计', 'gray']],
    duration: [['进入待审', '通过或驳回', '计算用时', 'green'], ['待补件', '新号重提', '新单计时', 'blue', featureUrl('supplement')], ['缺少时间', '无法计算', '待核实', 'orange']],
  }
  const branches = states[f] || (moduleFor(f) === 'notice' ? notify : apply)
  return transitions(branches.map(([a, b, c, h, url]) => [a, b, c, h, url === featureUrl(f) ? null : url]), `${features[f][0]}的状态流转`)
}
function detail(f) {
  const [title, entry, condition, result, exception, code] = features[f]
  const query = f === 'query'
  const withdrawal = '现行说明 1.8 未提供自行撤回。'
  return `<div class="columns"><div class="stack">${panel('使用规则', `<div class="padded">
    ${query ? `<div class="answer blue" id="withdraw"><strong>${withdrawal}</strong><p>店长可以查看自己提交的申请。填错后需等审核员处理。</p></div>` : ''}
    ${row('操作入口', entry, 'entry')}${row('使用条件', condition, 'conditions')}${row('正常结果', result, 'outcome')}${row('例外处理', exception, 'exception')}
    ${row('线上情况', '待核实。缺少目标环境的部署与运行记录。', 'online')}
    ${expander('original', '查看规则原件', `<p>星禾门店运营 · 现行说明 1.8 · ${code}</p><p>${condition}${result}${exception}${query ? withdrawal : ''}</p>`)}
    </div>`, share())}
    ${panel('操作流程', `<div class="padded"><div class="simple-flow">${entry.split(' → ').map(n => `<b>${n}</b>`).join(icon('flow', 20))}</div>
    ${query ? featureStates(f) : expander('states', '查看状态图', featureStates(f))}
    </div>`, go(techUrl(f), '查看技术实现'), 'process')}</div>
    <div class="stack">${q([...(query ? [topics[3]] : []), ['谁可以使用这项功能？', featureUrl(f, 'conditions')], ['出现异常怎么办？', featureUrl(f, 'exception')], ['这个功能怎么实现？', techUrl(f)], ['线上已经可用了吗？', featureUrl(f, 'online')]])}
    ${panel('同一模块', `<div class="padded chips">${featureLinks(modules[moduleFor(f)][4].filter(k => k !== f))}</div>`)}</div></div>`
}
function versions() {
  return `<div class="columns">${panel('项目说明变更', `<div class="padded">
    ${row('1.8 · 现行', `新增按门店导出办结明细，其他 11 项功能沿用 1.7。<div class="actions">${go(featureUrl('export'), '查看导出明细')}${go(R('R16', 'record'), 'R16 V1 归档记录')}</div>`, 'current')}
    ${expander('previous', '1.7 · 历史说明', `<p>星禾最初核实的业务基线。办结统计和处理时长可查，尚无导出明细。</p>${Object.values(modules).map(([name,,,,fs]) => row(name, fs.filter(k => k !== 'export').map(k => features[k][0]).join('、'))).join('')}`)}
    ${row('版本与上线', '项目说明记录已确认的业务规则。目标环境的部署和运行情况仍待核实。', 'deploy')}</div>`)}
    ${q([['1.8 增加了什么？', P('versions', '', 'current')], ['改动前有哪些功能？', P('versions', '', 'previous')], ['这次变更来自哪条需求？', R('R16', 'record')]])}</div>`
}
export function projectPage(ctx) {
  const { view: v, m, f, component, impact: on } = ctx
  if (!Object.hasOwn(navItems, v) && !['module', 'feature', 'component'].includes(v))
    return
  if ((m && !Object.hasOwn(modules, m)) || (f && !Object.hasOwn(features, f)))
    return
  if ((v === 'module' && !m) || (v === 'feature' && !f))
    return
  if (v === 'component' && (!Object.hasOwn(components, component) || !!f === !!m))
    return
  if ((component && v !== 'component') || (m && !['component', 'module'].includes(v)) || (f && !['component', 'tech', 'feature'].includes(v)))
    return
  let title = navItems[v]
  let lead = ''
  let body = ''
  let bc = v === 'overview' ? '' : trail([title])
  switch (v) {
    case 'overview':
      lead = '店长发起申请，区域审核员处理，申请人收到结果，运营主管查看办结时效。'
      body = overview(ctx)
      break
    case 'business':
      lead = '从店长提交到运营主管核对时效，按步骤查看交接与例外。'
      body = business()
      break
    case 'catalog':
      lead = '4 个模块，共 12 项现行功能。选择功能查看操作条件和结果。'
      body = directory()
      break
    case 'module':
      title = modules[m][0]
      bc = trail([title])
      lead = `${modules[m][1]} · ${modules[m][4].length} 项现行功能`
      body = directory(m)
      break
    case 'feature':
      title = features[f][0]
      bc = trail([modules[moduleFor(f)][0], modUrl(moduleFor(f))], [title])
      lead = `${modules[moduleFor(f)][1]} · ${features[f][5]}`
      body = detail(f)
      break
    case 'tech':
      if (f) {
        title = `${features[f][0]}的技术实现`
        bc = trail(['技术架构', P('tech')], [features[f][0]])
      }
      lead = f ? '先看哪些组件配合，再展开调用时序和数据流。' : '从业务模块找到页面、服务和数据源，也可以直接选择具体功能。'
      body = tech(ctx)
      break
    case 'component':
      title = layerNames[m || moduleFor(f)][Object.keys(components).indexOf(component)]
      bc = trail(['技术架构', f ? techUrl(f) : P('tech')], [title])
      lead = f ? `关联功能 · ${features[f][0]}` : `关联模块 · ${modules[m][0]}`
      body = tech(ctx)
      break
    case 'versions':
      lead = '保留每次整项归档带来的正式变化。'
      body = versions()
      break
  }
  const toggle = v === 'versions' ? '' : btn('impact', '<i></i>查看在研影响', 'toggle', `role="switch" aria-checked="${on}"`)
  return `${bc}<div class="page-head"><div><h1>${title} ${badge('现行说明 1.8', 'blue')}</h1><p>${lead}</p></div>${toggle}</div>${on && toggle && v !== 'overview' ? impact(ctx) : ''}${body}`
}
