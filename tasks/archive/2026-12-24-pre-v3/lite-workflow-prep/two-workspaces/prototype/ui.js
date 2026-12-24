import { features, modules, requirements, sceneNames } from './data.js'

const icons = {
  search: '<circle cx="10.5" cy="10.5" r="7.5"/><path d="m16 16 5 5"/>',
  arrow: '<path d="m9 6 6 6-6 6"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
  back: '<path d="M20 12H4m7-7-7 7 7 7"/>',
  swap: '<path d="M3 8h17l-4-4m5 12H4l4 4"/>',
  check: '<path d="m5 12 4.5 4.5L19 7"/>',
  close: '<path d="M6 6l12 12M6 18 18 6"/>',
  person: '<circle cx="12" cy="7" r="4"/><path d="M3.5 21c0-8 17-8 17 0"/>',
  doc: '<path d="M5 2h10l4 4v16H5zM14 2v6h5M9 12h6m-6 5h4"/>',
  shield: '<path d="m12 2 8 3v7q0 6-8 10-8-4-8-10V5zM8.5 12l2.5 2.5 5-5"/>',
  chart: '<path d="M3 3v18h18M6 15l5-6 4 3 6-8m-5 0h5v5"/>',
  bell: '<path d="M3 18c0-2 2-2.5 2-6V9a7 7 0 0 1 14 0v3c0 3.5 2 4 2 6zM10 21h4"/>',
  layers: '<path d="m2 7 10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5"/>',
  clock: '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 3"/>',
  alert: '<circle cx="12" cy="12" r="10"/><path d="M12 6v7m0 4v.5"/>',
  copy: '<rect x="8" y="8" width="13" height="13" rx="2"/><path d="M15 4V3H3v12h1"/>',
  link: '<path d="m9 15 6-6m-4-2 2-2a4.5 4.5 0 0 1 6 6l-2 2m-4 4-2 2a4.5 4.5 0 0 1-6-6l2-2"/>',
  flow: '<path d="M2 12h19m-6-5 6 5-6 5"/>',
  list: '<path d="M4 6h1m3 0h12M4 12h1m3 0h12M4 18h1m3 0h12"/>',
  play: '<path d="M7 4v16l12-8z"/>',
  monitor: '<rect x="2" y="3" width="20" height="14" rx="2"/><path d="M12 17v4m-5 0h10"/>',
  mobile: '<rect x="6" y="2" width="12" height="20" rx="2"/><path d="M11 18h2"/>',
}
export const icon = (name, size = 16) => `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${icons[name] || icons.arrow}</svg>`
export const esc = v => String(v ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]))
export const badge = (label, color = 'gray', dot = false) => `<span class="badge ${color} ${dot ? 'dot' : ''}">${label}</span>`
export const link = (url, label, cls = 'text-link', attr = '') => `<a href="${esc(url)}" class="${cls}" ${attr}>${label}</a>`
export const go = (url, label, cls = 'text-link') => link(url, `${label} ${icon('arrow')}`, cls)
export const btn = (action, label, cls = 'btn', attrs = '') => `<button type="button" data-action="${action}" class="${cls}" ${attrs}>${label}</button>`
export const locked = (label, why) => btn('blocked', label, 'btn locked', `aria-disabled="true" data-tip="${esc(why)}" aria-description="${esc(why)}"`)
export const select = (key, label, opts, value, cls = '') => `<label class="select ${cls}"><select id="${key}" aria-label="${label}">${Object.entries(opts).sort(([a], [b]) => Number(!b) - Number(!a)).map(([v, t]) => `<option value="${esc(v)}" ${String(value) === v ? 'selected' : ''}>${t}</option>`).join('')}</select>${icon('down', 14)}</label>`
export const expander = (id, title, content, open = false, cls = '') => `<details id="${id}" class="${cls}" ${open ? 'open' : ''}><summary>${title}${icon('down')}</summary>${content}</details>`
export const panel = (title, body, aside = '', id = '', cls = '') => `<section ${id ? `id="${id}"` : ''} class="panel ${cls}"><div class="panel-head"><h2>${title}</h2>${aside}</div>${body}</section>`
export const row = (title, copy, id = '') => `<div class="info-row" ${id ? `id="${id}"` : ''}><strong>${title}</strong><div>${copy}</div></div>`
export const symbol = m => `<span class="symbol ${modules[m][3]}">${icon(modules[m][2], 21)}</span>`
export const fullId = (id, title) => `<span class="code" data-tip="${esc(`${id} · ${title}`)}">${id}</span>`
export const crumbs = parts => `<div class="crumb-line"><nav aria-label="当前位置" class="crumb">${parts.map(([label, path]) => path ? link(path, label, '') : `<span>${label}</span>`).join(icon('arrow', 13))}</nav>${history.state?.lwBack ? btn('back', `${icon('back', 15)} 返回`, 'back') : ''}</div>`
export const questions = (items, source) => `<details class="panel questions" ${matchMedia('(min-width: 801px)').matches ? 'open' : ''}><summary><h2>你可能想了解</h2>${icon('down')}</summary><div class="question-list">${items.map(([text, url]) => go(url, text, 'question')).join('')}</div><div class="source">依据 ${source}</div></details>`
// A branch per row keeps the trigger attached to both states on small screens.
export function transitions(rows, label = '状态流转') {
  return `<div class="transitions" role="group" aria-label="${label}">${rows.map(([from, event, to, color = 'blue', url]) => {
    const path = `<span class="state-start">${from}</span><span class="state-event">${event}</span><strong class="state-end ${color}">${to}${url ? icon('arrow', 13) : ''}</strong>`
    return url ? link(url, path, 'state-step') : `<div class="state-step">${path}</div>`
  }).join('')}</div>`
}
export const note = (text, cls = 'soft') => `<div class="note ${cls}">${text}</div>`
export const copyButton = (text, label = '复制意见') => btn('copy', icon('copy') + label, 'btn small', `data-copy="${esc(text)}"`)
export const share = () => btn('share', `${icon('link')}复制链接`, 'btn small')
export const scenePicker = s => `<div class="scene-picker"><span>${icon('play', 15)}演示进度</span>${select('scene', '切换 R17 演示进度', sceneNames, s)}<small>仅切换星禾样例，不执行审批或归档。</small></div>`
export const navItems = { overview: '项目全景', business: '业务中心', catalog: '功能中心', tech: '技术架构', versions: '版本历史' }

export function address(path, params = {}, id = '') {
  const u = new URLSearchParams()
  for (const [k, v] of Object.entries({ project: 'xinghe', ...params })) {
    if (v != null && v !== '')
      u.set(k, v)
  }
  return `/${path}?${u}${id ? `#${id}` : ''}`
}
export const P = (view = 'overview', f = '', id = '', extra = {}) => address('project', { v: '1.8', view: view === 'overview' ? '' : view, f, ...extra }, id)
export const R = (r = '', id = '', params = {}) => address('requirements', { r, v: r ? 'V1' : '', ...params }, id)
export const ruleUrl = (rule = 'C02', id = '') => R('R17', id, { rule })
export const evidenceUrl = (device = 'mobile', record = 'T06', id = '', rule = 'C02') => R('R17', id, { rule, device, record })
export const archiveUrl = (id = '') => R('R17', id, { view: 'archive' })
export const featureUrl = (f, id = '') => P('feature', f, id)
export const featureLinks = list => list.map(k => link(featureUrl(k), features[k][0], 'chip', `data-tip="星禾 · 现行说明 1.8 · ${features[k][0]}"`)).join('')
export const reqCrumbs = (r, more = []) => crumbs([['需求中心', R()], [more.length ? `${r} V1 · ${requirements(0)[r].name}` : r, more.length ? R(r) : ''], ...more])
export function header(ctx, other) {
  const { project, view, scene, empty } = ctx
  const name = project ? '项目' : '需求'
  const to = project ? '需求' : '项目'
  const active = ({ module: 'catalog', feature: 'catalog', component: 'tech' })[view] || view || 'overview'
  const logo = `<svg width="33" height="36" viewBox="0 0 34 36" aria-hidden="true"><path fill="currentColor" d="M1 3 11 8v10l11 6v11L1 24z"/><path fill="var(--light-accent)" d="M15 10 33 0v11l-10 6-8-4zm7 14 11-6v11l-11 6z"/></svg>`
  return `<header class="bar"><div class="wrap">
    ${link(empty ? address(project ? 'project' : 'requirements', { project: 'empty' }) : project ? P() : R(), `${logo}<b>${name}工作台</b>`, 'brand')}
    ${btn('chooser', (empty ? '未选择项目' : '星禾门店运营') + icon('down', 15), 'project-name', 'aria-haspopup="dialog"')}
    <button class="sample" data-action="example" aria-haspopup="dialog" aria-label="星禾示例数据与演示说明">示例${scene && !empty && !project ? '<span class="scene-label"> · 进度已切换</span>' : ''}</button>
    ${project && !empty ? `<nav class="nav">${Object.entries(navItems).map(([k, t]) => link(P(k), t, active === k ? 'active' : '', active === k ? 'aria-current="page"' : '')).join('')}</nav>` : ''}
    <div class="tools">${!empty ? btn('search', `${icon('search', 18)}<span>搜索${project ? '现行功能' : '产品需求'}</span>`, 'open-search', `aria-label="搜索${project ? '现行功能' : '产品需求'}" aria-haspopup="dialog" aria-keyshortcuts="Meta+k Control+k /" data-tip="搜索${project ? '现行功能' : '产品需求'} · ⌘ K / Ctrl K"`) : ''}
    ${link(other, `${icon('swap', 18)}<span>去${to}工作台</span><b>${to}</b>`, 'switcher', 'data-switch="true"')}</div>
  </div></header>`
}
