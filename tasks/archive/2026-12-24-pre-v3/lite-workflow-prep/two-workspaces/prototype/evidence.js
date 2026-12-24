import { changes, modules, rules, tasks, taskState } from './data.js'

import { archiveUrl, badge, btn, copyButton, evidenceUrl, expander, go, icon, link, locked, note, P, panel, questions, R, reqCrumbs, row, ruleUrl, scenePicker, share, symbol } from './ui.js'

const ask = (id, items) => questions(items, `星禾 · R17 V1 · ${id}`)
const rec = (rule, d, round = 'T06', id = '') => evidenceUrl(d, round, id, rule)
// Preview only. This state is local to the dialog and never changes a test result.
const situations = { normal: '正常撤回', race: '审核抢先', lost: '确认后断网' }
const walkPages = {
  start: ['待审', '这是你在星禾南店提交的申请。还在等待审核，可以发起撤回。', 'blue'],
  confirm: ['确认撤回这张申请？', '请核对门店和申请编号。取消会保留原申请。', 'blue'],
  canceled: ['已取消，申请仍待审', '没有发送撤回请求，没有写入变更，也不会发通知。', 'gray'],
  success: ['已撤回', '系统重新核对了申请人、门店和状态。申请已从待审列表移除，只通知申请人一次。', 'green'],
  race: ['审核员已先通过', '确认时系统重新读取了状态，保留已通过的结果。两端刷新，没有撤回，也没有发送撤回通知。', 'orange'],
  lost: ['暂时不知道是否撤回成功', '确认后网络中断。先恢复网络，查询刚才那次操作的结果，避免再次提交。', 'orange'],
  recovered: ['已查到原结果，撤回成功', '网络恢复后，两端按最新结果刷新。没有重新发起撤回，共写入一次，只通知申请人一次。', 'green'],
}
export function walkthrough(situation, step) {
  const [heading, description, color] = walkPages[step]
  const finish = !['start', 'confirm', 'lost'].includes(step)
  const command = (to, label, primary = true) => btn('walk', label, primary ? 'btn primary' : 'btn', `data-step="${to}" data-case="${situation}"`)
  const actions = step === 'start'
    ? command('confirm', '撤回申请')
    : step === 'confirm'
      ? command('canceled', '取消', false) + command(situation === 'normal' ? 'success' : situation, '确认撤回')
      : step === 'lost' ? command('recovered', '恢复网络，查询原结果') : command('start', '再走一次', false) + btn('dismiss', '完成体验', 'btn primary')
  const phase = step === 'start' ? 0 : step === 'confirm' ? 1 : step === 'lost' ? 2 : 3
  const steps = ['选中申请', '二次确认', step === 'canceled' ? '未提交' : '重新核对', '结果']
  return `<div class="walk-body">
    <div class="walk-options" role="group" aria-label="选择要演示的情况">${Object.entries(situations).map(([k, name]) => btn('walk', name, 'walk-option', `data-step="start" data-case="${k}" aria-pressed="${situation === k}"`)).join('')}</div>
    <div class="walk-route">${steps.map((label, i) => `<span class="${i === phase ? 'here' : i < phase && !(i === 2 && step === 'canceled') ? 'done' : ''}">${label}</span>`).join(icon('flow', 19))}</div>
    <section aria-live="polite" class="walk-sheet ${color}"><small>星禾南店\u3000/\u3000申请 SH-1048</small>
      <h3 tabindex="-1">${heading}</h3><p>${description}</p>
      ${step === 'confirm' && situation !== 'normal' ? `<small>${situation === 'race' ? '这次模拟审核员在你确认前刚好完成审核。' : '这次模拟确认后手机收不到处理结果。'}</small>` : ''}
      <div class="actions">${actions}</div></section>
    <div class="walk-info"><small>R17 V1 · 预期流程演示，不改变验收结果。</small>${finish ? go(evidenceUrl('mobile', 'T06', 'actual'), '看手机端首轮实测') : ''}</div>
  </div>`
}
function demoBox() {
  return `<div class="mock"><div class="mock-card" id="mock-card">
    <div><b>确认撤回这张申请？</b><small>预期交互示意</small></div>
    <p>申请编号\u3000SH-1048</p><div class="actions">${btn('cancel-demo', '取消', 'btn')}${btn('confirm-demo', '确认撤回', 'btn primary')}</div></div></div>`
}
function expected(rule) {
  const data = rules[rule]
  return `<div class="panel expected" id="expected"><div><h2>应该怎么做？</h2>${data.slice(3, 6).map(t => `<p>${t}</p>`).join('')}<small>来源\u2002/\u2002R17\u3000·\u3000V1\u3000·\u3000业务规则 ${rule}</small></div>
  ${rule === 'C02' ? demoBox() : `<div class="mock"><div class="mock-card"><small>流程中的位置</small><h2>${data[0]}</h2><p>${data[1]}</p>${go(R('R17', 'flow'), '查看完整撤回流程')}</div></div>`}</div>`
}
function results(rule, s) {
  const check = rule === 'C02'
  const pass = check && s >= 2
  const line = (d) => {
    const mobile = d === 'mobile'
    const fail = mobile && check && !pass
    const text = fail ? '刚点「撤回申请」就发出了请求，店长没有机会核对。' : mobile && pass ? '修复后先核对编号。取消未发请求，确认后仅提交一次。' : rules[rule][6]
    const label = mobile ? '手机端' : '电脑端'
    return `<div class="result-row" id="${d}"><b>${label}</b>${badge(fail ? '失败' : '通过', fail ? 'red' : 'green', true)}<div>${text}${mobile && pass ? `<small>独立复验 T08\u3000${link(rec(rule, d), '回看首轮失败 T06')}</small>` : fail && s === 1 ? '<small>已修复，待同版独立复验。</small>' : ''}</div>${link(rec(rule, d, mobile && pass ? 'T08' : 'T06'), `查看证据 ${icon('arrow')}`, `text-link ${fail ? 'danger' : ''}`, `aria-label="${label}查看证据"`)}</div>`
  }
  return panel('实际结果 <small>同一条规则，分别核对两个端。</small>', `<div class="padded">${line('desktop')}${line('mobile')}</div>`, `<small>${pass ? '首轮 T06 · 复验 T08' : '首轮执行记录　·　T06'}</small>`, 'results', 'results')
}
function repair(s) {
  const detail = [
    [s ? '修复包已完成独立代码复审和联调，交付复验。' : '修复工程师跟进。修复后须独立复审、联调并复核结果。'],
    [s >= 2 ? '独立测试工程师已重新核对修复包，未再发现跳过确认。' : s === 1 ? '修复包已就绪。独立核对确认、取消、重试及通知次数。' : '由新的测试工程师复测。未取得同版证据前保留失败。'],
  ]
  return panel('这条规则接下来谁处理？', `<div class="repairs">${[6, 7].map((i, j) => link(j && s >= 2 ? evidenceUrl('mobile', 'T08') : R('R17', `T0${i + 1}`), `<div><b><span>T0${i + 1}</span>${tasks[i][0]}</b>${badge(...taskState(i, s))}</div><p>${detail[j][0]}</p>`, 'repair-item')).join('')}</div>`, link(R('R17'), '返回 R17 需求详情'), 'repair')
}
export function rulePage({ scene: s, rule: k }) {
  const data = rules[k]
  const check = k === 'C02'
  const pass = !check || s >= 2
  const qs = [[check && pass ? '独立复验核对了什么？' : '手机端实际发生了什么？', rec(k, 'mobile', check && pass ? 'T08' : 'T06', 'actual')], ['电脑端是怎么测的？', rec(k, 'desktop', 'T06', 'steps')], ['这一条应该怎么做？', ruleUrl(k, 'expected')], check ? ['谁负责修复与复验？', ruleUrl(k, 'repair')] : ['回到流程看前后步骤', R('R17', 'flow')]]
  return `${reqCrumbs('R17', [[`${k} · ${data[0]}`]])}<div class="page-head"><h1 id="rule-title">${data[2]} ${badge(pass ? '已满足' : '存在缺口', pass ? 'green' : 'red', true)}</h1><span>本轮采用 V1\u2002/\u2002${check && pass ? '独立复验' : '首轮实测'}\u2002/\u2002测试环境</span></div>
    ${expected(k)}${results(k, s)}
    ${check ? repair(s) : panel('关联任务', `<div class="padded chips">${tasks.map((t, i) => t[3] === k || i === 5 ? go(R('R17', `T0${i + 1}`), `T0${i + 1} ${t[0]}`) : '').join('')}</div>`, go(R('R17', 'flow'), '回到撤回流程'))}
    <div class="columns"><div class="stack">${check ? scenePicker(s) : ''}${panel('核对依据', `<div class="padded actions">${go(R('R17', 'cases'), '验收用例审核')}${go(R('R17', 'state'), '状态机审核')}${go(R('R17', 'loop'), '前后端逻辑闭环审核')}</div>`, share())}</div>${ask(k, qs)}</div>`
}
const actions = {
  C01: '用本人账号查看待审申请，再分别切换门店、申请人和已办结状态。',
  C02: '打开待审单 SH-1048，点「撤回申请」，准备核对编号并选择取消。',
  C03: '保持一端显示待审，另一端先完成审核。在未刷新的页面发起撤回，核对最终结果。',
  C04: '撤回请求发出后断网，再次点击并恢复网络。核对重试结果和迟到的待审响应。',
}
const traces = {
  C01: ['本人 · 本店 · 待审　显示入口', '跨店 / 非本人 / 已审核　不显示入口'],
  C02: ['显示确认框 · SH-1048', '选择取消 · 请求 0 次 · 仍待审', '再次打开 · 核对 SH-1048 并确认', '请求 1 次 · 写入 1 次 · 通知 1 次'],
  C03: ['审核员先通过 · 已办结', '重新校验拒绝撤回 · 两端刷新为已通过'],
  C04: ['重试前查询 · 已撤回', '共写入 1 次 · 通知 1 次 · 迟到响应被忽略'],
}
export function recordPage({ scene: s, rule: k, device: d, record: t }) {
  const mobile = d === 'mobile'
  const label = mobile ? '手机端' : '电脑端'
  const repeat = t === 'T08'
  const fail = k === 'C02' && mobile && !repeat
  const title = label + (repeat ? '独立复验' : '首轮实测')
  const rule = rules[k]
  const build = repeat ? '1.9-rc2' : '1.9-rc1'
  const info = reqCrumbs('R17', [[`${k} · ${rule[0]}`, ruleUrl(k)], [title]])
  if (repeat && s < 2)
    return `${info}<div class="page-head"><h1>这条复验记录尚不可用</h1></div>${note('当前样例尚未取得 T08 实测证据。请核对演示进度，不能用首轮结果代替。')}${scenePicker(s)}`
  const actual = fail ? '刚点「撤回申请」就发出了请求。没有展示编号，也没有机会取消，申请被直接撤回。' : repeat ? '先显示 SH-1048，取消后仍待审且没有请求。再次打开并明确确认，仅撤回一次。' : rule[6]
  const events = fail ? ['点击撤回申请 · 未展示确认框', '发出撤回请求 1 次 · 已撤回 · 通知 1 次'] : repeat ? [...traces.C02, '断网重试、迟到响应 · 未重复处理'] : traces[k]
  const time = repeat ? '12 月 13 日 16:40' : mobile ? '12 月 12 日 14:20' : '12 月 12 日 13:35'
  const source = `R17-V1-${k}-${d}-${t}`
  const later = fail
    ? panel('同版最新进展', `<div class="padded"><p>${['T07 修复中。待修复和联调完成后，由独立测试工程师复验。', 'T07 已修复，T08 尚未复验。手机端缺口仍保留。', 'T08 独立复验通过，原缺口已解决。整项交付仍待独立复核。', 'T08 独立复验和整项复核均已通过，等待本人决定归档。'][s]}</p>
    ${s >= 2 ? go(evidenceUrl('mobile', 'T08'), '查看 T08 独立复验') : go(ruleUrl(k, 'repair'), '查看修复与复验任务')}</div>`, badge(s < 2 ? '存在缺口' : '已解决', s < 2 ? 'red' : 'green'), 'latest')
    : repeat ? note(go(rec(k, d), '回看手机端首轮失败 T06')) : ''
  const qs = [['当时怎么操作？', rec(k, d, t, 'steps')], ['实测和约定一致吗？', rec(k, d, t, 'actual')], ['查看哪一份原始记录？', rec(k, d, t, 'raw')], fail ? ['后来处理到哪一步了？', rec(k, d, t, 'latest')] : ['这条规则还要求什么？', ruleUrl(k, 'expected')]]
  const latest = fail && s >= 2 ? go(rec(k, d, 'T08', 'actual'), '已解决，查看独立复验 T08', 'text-link latest-result') : ''
  return `${info}<div class="page-head"><div><h1>${title} ${badge(fail ? '首轮失败' : '通过', fail ? 'red' : 'green', true)}</h1><p>R17 V1\u3000/\u3000${k} ${rule[0]}\u3000/\u3000${t}\u3000·\u3000${time}</p>${latest}</div>${share()}</div>
    <div class="columns"><div class="stack">${panel('执行记录', `<div class="padded">
     ${row('测试环境', `星禾测试环境 · ${build} · ${mobile ? '手机端 / iOS 18' : '电脑端 / Chrome'} · ${repeat ? '独立测试工程师 何晓' : '测试工程师 陈澄'}`)}
     ${row('前置条件', '每个用例独立使用星禾南店的 SH-1048，店长本人提交，初始状态为待审。')}
     ${row('操作步骤', actions[k] + (repeat ? '再试确认、断网重试和重复点击。' : k === 'C02' && !fail ? '重新打开，核对后再确认撤回。' : ''), 'steps')}
     ${row('约定结果', rule.slice(3, 6).join(''), 'expected')}
     ${row('实际结果', `<strong class="${fail ? 'danger' : 'success'}">${actual}</strong>`, 'actual')}
     ${expander('raw', `查看原始记录 · ${t}`, `<div class="trace"><b>${source}</b><p>${time}\u3000${build}\u3000SH-1048</p>${events.map((e, i) => `<p>0${i + 1}\u3000${e}</p>`).join('')}<small>星禾示例 · 执行记录原件</small></div>`)}</div>`, badge('测试环境'))}
    ${scenePicker(s)}</div><div class="stack">${later}${ask(`${k} · ${t}`, qs)}${go(ruleUrl(k, 'results'), '返回各端实测结果')}</div></div>`
}
export function archivePage({ scene: s }) {
  const ready = s === 3
  const why = [
    '手机端跳过二次确认。先修复并独立复验，再核对整项交付。项目说明保持原样。',
    '手机端已修复，仍缺独立复验证据。复验与整项复核通过前，保留原缺口。',
    '两端必验项已通过，等待独立复核人核对本轮范围与证据。',
    '本轮必验项和整项独立复核均已通过，尚未归档。你可以稍后决定，项目说明仍为 1.8。',
  ][s]
  const current = s < 2 ? 0 : ready ? 2 : 1
  const steps = [
    ['修复并复验', s >= 2 ? '两端通过' : s === 1 ? '已修复，等独立复验' : '手机端还有缺口'],
    ['独立复核整项交付', ready ? '整项复核通过' : '核对范围和必验结果'],
    ['等你明确确认', ready ? '决定是否整项归档' : '指定需求、版本和范围'],
    ['整项归档成功后', '项目更新，旧版仍可追溯'],
  ]
  const destinations = [ruleUrl('C02', 'repair'), R('R17', 'review-all'), archiveUrl('owner'), archiveUrl('sync')]
  const track = steps.map(([title, desc], i) => {
    const active = i === current
    const color = i < current ? 'green' : active ? ['red', 'orange', 'orange', 'blue'][s] : 'gray'
    return link(destinations[i], `<span>${i < current ? icon('check', 16) : i + 1}</span><div><b>${title}</b><small>${active ? '当前 · ' : ''}${desc}</small></div>`, `track-step ${color}`, active ? 'aria-current="step"' : '')
  }).join(icon('flow', 22))
  return `${reqCrumbs('R17', [['交付归档']])}<div class="page-head"><h1>归档预览 ${badge('V1\u2002·\u2002整项需求')}</h1><span>现行说明 1.8\u2002/\u2002本页仅预览</span></div>
    <div class="gate ${ready ? 'green' : s === 2 ? 'orange' : 'red'}" id="gate">${icon(ready ? 'check' : 'alert', 25)}<div><h2>${ready ? '待你决定是否归档' : '暂时不能归档'}</h2><p>${why}</p></div>${go(s < 2 ? evidenceUrl('mobile', 'T06', 'actual') : R('R17', 'review-all'), s < 2 ? '回看失败原因' : '核对整项复核', 'btn')}</div>
    <div class="columns archive-grid">${panel('归档成功后，项目将更新哪些内容？', `<div class="padded">${Object.entries(changes).map(([k, text]) => `<div class="change">${symbol(k)}<b>${modules[k][0]}</b><p>${text}</p></div>`).join('')}</div>`, '<small>拟更新 3 个模块</small>', 'changes')}
    ${panel('哪些内容不会同步？', `<div class="excluded">${[
      ['V2 草案的 30 分钟限制', '还未采用，继续留在对应的需求版本里。'],
      ['开发任务和测试过程', '可以回到需求查证，项目只收录正式变化。'],
      ['线上是否已经可用', '上线情况另查部署版本和实际运行记录。'],
    ].map(([a, b], i) => link([R('R17', 'overview', { v: 'V2' }), R('R17', 'acceptance'), P('versions', '', 'deploy')][i], `<b>${a}</b><small>${b}</small>`, '')).join('')}</div>`, '', 'excluded')}</div>
    ${panel('从当前状态到写入项目', `<div class="track archive-track">${track}</div>`, '<small>你可以选择稍后再归档。</small>', 'sequence', 'line-panel')}
    <div class="columns"><div class="stack">${panel('整项交付核对', `<div class="padded">
      ${row('来源与目标', '星禾门店运营 · R17 V1 · 第 1 轮 · 项目说明 1.8 → 拟合入 1.9')}
      ${row('交付证据', `<div class="actions">${go(R('R17', 'acceptance'), '全部必验项')}${go(evidenceUrl('mobile', s < 2 ? 'T06' : 'T08'), s < 2 ? '手机端首轮失败' : '独立复验通过')}${go(R('R17', 'review-all'), ready ? '独立复核通过' : '待独立复核')}</div>`)}
      ${row('本人决定', `<p>${ready ? '未决问题为零。确认前请核对项目、版本和全部三个模块。' : '交付尚未核验完毕，当前不能发起归档确认。'}</p>${ready ? copyButton('星禾门店运营 · R17 V1 第 1 轮 · 拟整项归档到 1.9，范围为申请管理、审核处理和消息通知。待本人明确决定。', '复制待确认范围') : locked('核对归档范围', ['手机端首轮失败。修复、独立复验和整项复核通过后才可核对。', '修复后还未复验。独立复验和整项复核通过后才可核对。', '仍待整项独立复核。复核通过后才可核对。'][s])}`, 'owner')}
      ${expander('sync', '版本变化或同步中断怎么办？', '<p>版本变化、同一规则被多人更改或本人撤回决定时，先暂停，重新核对受影响的内容。</p><p>只有整项归档成功才更新项目的功能、规则、图和引用。若同步中断则标记「同步待核对」，仍显示 1.8。按原记录恢复，不能重复写入或覆盖更新的决定。</p>')}
    </div>`, share())}</div><div class="stack">${ask('整项交付', [[ready ? '已满足哪些条件？' : '现在还差什么？', archiveUrl('gate')], ['项目会更新哪里？', archiveUrl('changes')], ['谁来决定归档？', archiveUrl('owner')], ['中途版本变化怎么办？', archiveUrl('sync')]])}${scenePicker(s)}</div></div>`
}
