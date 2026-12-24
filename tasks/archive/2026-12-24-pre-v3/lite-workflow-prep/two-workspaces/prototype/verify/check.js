const $ = id => document.getElementById(id)
const page = $('page')
const sync = $('sync')
const zoom = $('scale')
const left = $('left')
const right = $('right')
const device = $('device')
const art = $('art')
const iframe = document.querySelector('iframe')
const links = ['project', 'requirements', 'requirements?project=xinghe&r=R17&v=V1', 'requirements?project=xinghe&r=R17&v=V1&rule=C02', 'requirements?project=xinghe&r=R17&v=V1&view=archive']
const extras = ['requirements-home', 'requirement-path', 'project-path']
const params = new URLSearchParams(location.search)
const scene = $('scenario')
scene.value = ['0', '1', '2', '3'].includes(params.get('scene')) ? params.get('scene') : '0'
page.value = String(Math.max(1, Math.min(8, Number.parseInt(params.get('page')) || 1)))
let mode = params.get('mode') === 'phone' ? 'phone' : 'desktop'
let busy = false
function info() {
  const n = Number(page.value)
  const pdf = n <= 5
  return { n, pdf, w: pdf ? 1320 : n === 6 ? 1620 : 2160, h: pdf ? 930 : n === 6 ? 1025 : 1536, img: `/verify/${pdf ? `design-${n}` : extras[n - 6]}.png`, url: `/${links[pdf ? n - 1 : n === 8 ? 0 : 1]}` }
}
function layout() {
  const { w, h, pdf } = info()
  const phone = mode === 'phone'
  const tw = phone ? 390 : 1276
  const th = phone ? 844 : 796
  const fit = (panel, width, height) => Math.min((panel.clientWidth - 30) / width, (panel.clientHeight - 30) / height)
  let a = zoom.value === 'fit' ? fit(left, w, h) : +zoom.value
  let b = zoom.value === 'fit' ? fit(right, tw, th) : +zoom.value
  if (!phone && pdf)
    a = b = Math.min(a, b)
  if (phone && zoom.value === 'fit')
    b = Math.min(1, b)
  function size(box, el, width, height, scale) {
    el.width = width
    el.height = height
    el.style.transform = `scale(${scale})`
    box.style.width = `${width * scale}px`
    box.style.height = `${height * scale}px`
  }
  size(art.parentNode, art, w, h, a)
  size(device, iframe, tw, th, b)
  device.style.marginTop = `${!phone && pdf ? 59 * b : Math.max(0, (right.clientHeight - th * b - 30) / 2)}px`
  art.parentNode.style.marginTop = (!phone && pdf ? '0' : `${Math.max(0, (left.clientHeight - h * a - 30) / 2)}px`)
  $('target').textContent = `本机 · ${phone ? '手机' : '电脑'} ${tw} × ${th} · ${Math.round(b * 100)}%`
  readPosition()
}
function readPosition() {
  const doc = iframe.contentDocument
  if (!doc?.body)
    return
  const y = Math.round(iframe.contentWindow.scrollY)
  const max = Math.max(0, doc.documentElement.scrollHeight - iframe.clientHeight)
  $('position').textContent = `右侧滚动 ${y} / ${max} px`
  if (iframe.contentWindow.location.protocol === 'http:') {
    $('live').href = iframe.contentWindow.location.href
    $('live').title = '独立页面使用浏览器保存的示例进度，与核验页分开。'
  }
}
function align(from) {
  readPosition()
  if (!sync.checked || busy)
    return
  const win = iframe.contentWindow
  if (!win?.document?.documentElement)
    return
  const track = el => Math.max(0, el.scrollHeight - el.clientHeight)
  const artRange = track(left)
  const outer = track(right)
  const inner = Math.max(0, win.document.documentElement.scrollHeight - iframe.clientHeight)
  if (!artRange || (!outer && !inner))
    return
  busy = true
  if (from === 'left') {
    const amount = left.scrollTop / artRange * (outer + inner)
    right.scrollTop = Math.min(amount, outer)
    win.scrollTo(0, Math.max(0, amount - outer))
  }
  else {
    left.scrollTop = artRange * (right.scrollTop + win.scrollY) / (outer + inner)
  }
  requestAnimationFrame(() => {
    busy = false
    readPosition()
  })
}
function show() {
  const { n, pdf, w, h, img, url } = info()
  document.body.className = mode
  document.querySelectorAll('[data-mode]').forEach(b => b.setAttribute('aria-pressed', b.dataset.mode === mode))
  $('source').textContent = `${pdf ? `PDF 第 ${n} 页` : `${extras[n - 6]}.png`} · ${w} × ${h}`
  $('notice').textContent = (pdf ? '左侧保留 PDF 原页。右侧仅呈现产品区域，已省略看稿外框、页眉与底部翻页条。' : n === 6 ? '需求中心原图与可交互清单对照。原图白色外框仅用于展示。' : '左侧为阅读路径，右侧从首页开始，可逐步进入对应内容。') + ([2, 6].includes(n) ? ' 右侧四个页签显示筛选后的数量，全部需求含已终止。' : '') + (mode === 'phone' ? ' 手机为响应式适配，原稿未另给手机稿。' : '')
  $('note').textContent = '右侧可点击、搜索及内部滚动。原稿完整显示时保持原位，放大后按可滚动范围同步。'
  $('raw').href = pdf ? `/verify/source.pdf#page=${n}` : img
  $('live').href = url
  art.src = img
  $('scenario-label').hidden = ![2, 3, 4, 5, 6, 7].includes(n)
  iframe.dataset.scene = scene.value
  iframe.src = url
  left.scrollTop = right.scrollTop = 0
  left.scrollLeft = right.scrollLeft = 0
  history.replaceState(null, '', `/verify?page=${n}&mode=${mode}${scene.value === '0' ? '' : `&scene=${scene.value}`}`)
  layout()
}
new MutationObserver(() => {
  if (!['0', '1', '2', '3'].includes(iframe.dataset.scene) || iframe.dataset.scene === scene.value)
    return
  scene.value = iframe.dataset.scene
  const url = new URL(location.href)
  if (scene.value === '0')
    url.searchParams.delete('scene')
  else url.searchParams.set('scene', scene.value)
  history.replaceState(null, '', url)
}).observe(iframe, { attributes: true, attributeFilter: ['data-scene'] })
let observer
iframe.onload = () => {
  const win = iframe.contentWindow
  win.addEventListener('scroll', () => align('right'), { passive: true })
  observer?.disconnect()
  observer = new MutationObserver(() => requestAnimationFrame(readPosition))
  observer.observe(win.document.body, { childList: true, subtree: true })
  readPosition()
}
left.onscroll = () => align('left')
right.onscroll = () => align('right')
page.onchange = show
scene.onchange = show
zoom.onchange = layout
sync.onchange = () => align('right')
$('reset').onclick = () => {
  zoom.value = 'fit'
  scene.value = '0'
  sync.checked = true
  show()
}
document.querySelectorAll('[data-mode]').forEach(b => b.onclick = () => {
  mode = b.dataset.mode
  show()
})
new ResizeObserver(layout).observe(document.querySelector('main'))
window.addEventListener('resize', layout)
show()
