import { api, esc, modal, options, toast } from './ui.js'

const hours = (ms) => (ms == null ? '—' : (ms / 3600000).toFixed(2) + ' h')
const pct = (n) => (n == null ? '—' : (n * 100).toFixed(1) + '%')
const bar = (n) => `<div class="bar"><i style="width:${Math.max(0, Math.min(n, 1)) * 100}%"></i></div>`
const choices = (all, items) =>
  options({
    '': all,
    ...Object.fromEntries(
      [...new Set(items.filter(Boolean))].sort((a, b) => a.localeCompare(b, 'zh')).map((k) => [k, k]),
    ),
  })
const codeTags = (v) => (/^HNT\d+$/i.test(v.name) ? 'HNT' : /^T\d+$/i.test(v.name) ? 'T' : '其他')
const done = (g) =>
  g.capped ? '已达上限' : g.missing ? '待核对' : g.variants.some((v) => v.days) ? '采集中' : '暂无记录'
function ratioText(g) {
  return g.capped
    ? '已达上限'
    : g.missing
      ? '有效时长待核'
      : g.remainingMs < 36000
        ? '余量不足 0.01 h'
        : '还差 ' + hours(g.remainingMs)
}
function instructions(sop) {
  if (!sop) return ''
  return `<details class="wb-sop"><summary>动作要求、物料清单和示范视频</summary>
    <div class="stack"><b>${esc(sop.title)}</b><p>${esc(sop.action)}</p>
    <p><b>物料清单　</b>${esc(sop.materials)}</p><small>${esc(sop.guidance)}</small>
    <a href="${esc(sop.url)}" target="_blank" rel="noopener noreferrer">在飞书查看示范 ↗</a>
    <small>${esc(sop.demo)}</small></div></details>`
}
function variants(g) {
  return g.variants
    .map(
      (
        v,
      ) => `<article class="wb-variant"><header><b>${esc(v.name)}</b><small>${v.days ? v.days + ' 天有记录' : '同步范围内暂无记录'} · ID ${esc(v.id)}</small></header>
    <div class="wb-metrics"><span>上传 <b>${hours(v.uploadedMs)}</b></span><span>严格有效 <b>${hours(v.strictMs)}</b></span><span>有效率 <b>${pct(v.rate)}</b></span><span>待筛 <b>${v.pending} 条</b></span></div>
    ${bar(v.rate || 0)}${v.missing ? '<small>部分时长缺失</small>' : ''}</article>`,
    )
    .join('')
}

export async function tasks(el, keep = {}) {
  const r = await api('/work/tasks')
  const labels = r.groups.flatMap((g) => g.tags)
  const items = r.groups.sort(
    (a, b) =>
      Number(!!b.sop) - Number(!!a.sop) ||
      Number(b.variants.some((v) => v.days)) - Number(a.variants.some((v) => v.days)) ||
      a.code.localeCompare(b.code, 'zh', { numeric: true }),
  )
  const linked = items.filter((g) => g.sop)
  const scenes = [...new Set(linked.map((g) => g.scenario).filter(Boolean))]
  const byId = new Map(items.flatMap((g) => g.variants.map((v) => [v.id, g])))
  const active = (g) => r.assignments.filter((a) => byId.get(a.task_id) === g)
  el.innerHTML = `<section class="panel stack wb">
  <header><h2>任务场景库</h2><div class="toolbar"><span class="badge">${byId.size} 个任务 · ${items.length} 类</span><a href="#xdata">更新云端数据 →</a></div></header>
  <small>全场景已同步的 ${r.covered} 个采集日 · ${r.first} 至 ${r.last}。T 与 HNT 数字后缀相同，共用 10 h 严格有效上限。各编号分别计算效率。未拉取的日期不计入进度。</small>
  ${
    linked.length
      ? `<div class="wb-scenes">${scenes
          .map((scene, i) => {
            const subset = linked.filter((g) => g.scenario === scene)
            return `<button data-section="${i}" aria-pressed="false"><b>${esc(scene)}</b><small>${subset.length} 项 · 已达上限 ${subset.filter((g) => g.capped).length}</small></button>`
          })
          .join('')}</div>`
      : ''
  }
  <div class="toolbar wb-tabs">${[
    ['', '全部进度'],
    ['open', '可分配'],
    ['full', '已达上限'],
    ['active', '已分配'],
  ]
    .map(([k, v]) => `<button data-state="${k}">${v}</button>`)
    .join('')}</div>
  <div class="toolbar"><select aria-label="任务来源" data-source>${linked.length ? `<option value="sop">飞书清单 · ${linked.length} 项</option>` : ''}<option value="all">全部云端 · ${byId.size} 个编号</option></select><input type="search" aria-label="搜索任务" placeholder="任务编号、场景或标签"><select aria-label="任务场景" data-scene>${choices(
    '全部场景',
    items.map((g) => g.scenario || '未标注'),
  )}</select>
    <select aria-label="任务标签" data-tag>${choices('全部标签', labels)}</select><select aria-label="任务前缀" data-prefix>${choices(
      '全部前缀',
      items.flatMap((g) => g.variants.map(codeTags)),
    )}</select>
    <small data-count></small></div>
  <div class="wb-grid" data-library></div></section>`
  const find = (q) => el.querySelector(q),
    list = find('[data-library]')
  const controls = {
    q: find('input'),
    source: find('[data-source]'),
    scenario: find('[data-scene]'),
    tag: find('[data-tag]'),
    prefix: find('[data-prefix]'),
  }
  let status = keep.status || ''
  function state() {
    return { status, ...Object.fromEntries(Object.entries(controls).map(([k, v]) => [k, v.value])) }
  }
  function draw() {
    const { q, scenario, tag, prefix, source } = state()
    const shown = items.filter((g) => {
      if (
        (source === 'sop' && !g.sop) ||
        (status === 'full' && !g.capped) ||
        (status === 'open' && (g.capped || g.missing)) ||
        (status === 'active' && !active(g).length)
      )
        return false
      if (
        (scenario && (g.scenario || '未标注') !== scenario) ||
        (tag && !g.tags.includes(tag)) ||
        (prefix && !g.variants.some((v) => codeTags(v) === prefix))
      )
        return false
      return [
        g.code,
        g.title,
        g.scenario,
        ...g.tags,
        ...g.variants.map((v) => v.name),
        ...active(g).map((a) => a.person),
      ]
        .join(' ')
        .toLowerCase()
        .includes(q.trim().toLowerCase())
    })
    el.querySelectorAll('[data-state]').forEach((b) => {
      b.classList.toggle('primary', b.dataset.state === status)
      b.setAttribute('aria-pressed', String(b.dataset.state === status))
    })
    for (const b of el.querySelectorAll('[data-section]'))
      b.setAttribute('aria-pressed', String(scenes[+b.dataset.section] === scenario))
    find('[data-count]').textContent =
      shown.length + ' 类 · ' + shown.filter((g) => g.capped).length + ' 类已满'
    list.innerHTML =
      shown
        .map(
          (g, i) => `<button class="wb-card ${g.capped ? 'wb-full' : ''}" data-task="${i}">
   <header><b>${esc(g.title || g.code)}</b><small>${done(g)}</small></header>
   <small>${esc(g.variants.map((v) => v.name).join(' / '))}</small>
   ${
     g.scenario || g.tags.length
       ? `<span class="wb-tags">${[g.scenario, ...g.tags.slice(0, 2)]
           .filter(Boolean)
           .map((k) => `<span class="badge">${esc(k)}</span>`)
           .join('')}</span>`
       : ''
   }
   ${bar(g.strictMs / r.capMs)}
   <header><span>${hours(g.strictMs)} / 10 h</span><small>${active(g).length ? '已派 ' + active(g).length + ' 项' : ratioText(g)}</small></header>
   </button>`,
        )
        .join('') || '<p class="empty">没有符合条件的场景</p>'
    list.onclick = (e) => {
      const b = e.target.closest('[data-task]')
      if (b) open(shown[b.dataset.task])
    }
  }
  for (const [key, control] of Object.entries(controls)) {
    if (keep[key]) control.value = keep[key]
    control.oninput = draw
  }
  el.querySelectorAll('[data-state]').forEach(
    (b) =>
      (b.onclick = () => {
        status = b.dataset.state
        draw()
      }),
  )
  for (const b of el.querySelectorAll('[data-section]'))
    b.onclick = () => {
      const name = scenes[+b.dataset.section]
      controls.scenario.value = controls.scenario.value === name ? '' : name
      draw()
    }
  function open(g) {
    const assigned = active(g)
    const box = modal(
      (g.title || g.code) + ' · 任务场景',
      `<div class="stack wb">
   <header><b>上限进度　${hours(g.strictMs)} / 10 h</b><span class="badge">${ratioText(g)}</span></header>
   ${bar(g.strictMs / r.capMs)}
   <small>${esc([g.scenario, ...g.tags].filter(Boolean).join(' · ') || '场景和标签尚未填写')}　同类只合计上限进度，待筛结果可能改变进度。</small>
   ${instructions(g.sop)}${variants(g)}
   <h3>当前分配 · ${assigned.length} 项</h3>
   ${assigned
     .map(
       (
         a,
       ) => `<div class="wb-variant"><div class="toolbar"><b>${esc(a.person)}</b>${a.day} · ${esc(a.shift)} · ${esc(a.task_name)}
   ${a.scheduled ? `<a href="#schedules?day=${a.day}&name=${encodeURIComponent(a.account)}">查看排班 →</a>` : r.editable ? `<button data-close="${a.id}">已完成</button><button data-close="${a.id}">撤回</button>` : ''}</div><small>${esc(a.note)}</small></div>`,
     )
     .join('')}
   ${
     r.editable
       ? `<details data-meta><summary>编辑场景和标签</summary><form class="stack">
   <label>任务名称<input name="title" maxlength="100" value="${esc(g.title)}"></label>
   <label>所属场景<input name="scenario" maxlength="100" value="${esc(g.scenario)}"></label>
   <label>标签（逗号分隔）<input name="tags" maxlength="240" value="${esc(g.tags.join('，'))}"></label>
   <button>保存场景</button></form></details>
   ${
     g.capped || g.missing
       ? '<div class="field-note">暂停分配，请选择其他任务。</div>'
       : `<p>选择任务编号，在排班中指定设备、人员和时间。</p><div class="toolbar">${g.variants.map((v) => `<a class="btn primary" data-dispatch href="#schedules?task=${encodeURIComponent(v.id)}">安排 ${esc(v.name)} →</a>`).join('')}</div>`
   }`
       : ''
   }</div>`,
    )
    const change = async (path, body) => {
      box.inert = true
      try {
        await api('/work/' + path, body)
        const saved = state()
        box.close()
        if (el.isConnected) await tasks(el, saved)
        toast('已更新任务')
      } finally {
        box.inert = false
      }
    }
    for (const f of box.querySelectorAll('form'))
      f.onsubmit = (e) => {
        e.preventDefault()
        const d = Object.fromEntries(new FormData(f))
        return change('labels', { family: g.key, ...d })
      }
    for (const b of box.querySelectorAll('[data-close]'))
      b.onclick = () =>
        change('assign/' + b.dataset.close, { state: b.textContent === '撤回' ? '已撤回' : '已完成' })
  }
  draw()
}

export async function myTasks(el) {
  const jobs = await api('/work/mine')
  if (jobs.length)
    el.querySelector('.welcome').insertAdjacentHTML(
      'afterend',
      `<section class="panel stack"><h2>我的采集任务</h2>${jobs.map((a) => `<div><b>${a.day} · ${a.shift} · ${esc(a.task_name)}　${esc(a.title)}</b><p>${esc(a.note)}</p>${instructions(a.sop)}${a.blocked ? '<span class="badge">暂停采集，请联系领班改派</span>' : ''}</div>`).join('')}</section>`,
    )
}
export async function devices(el) {
  const params = new URLSearchParams(location.hash.split('?')[1])
  if (params.has('downtime')) {
    const { downtime } = await import('./downtime.js')
    return downtime(el, params)
  }
  if (params.has('life')) {
    const { life } = await import('./device-life.js')
    return life(el, params)
  }
  const { equipment } = await import('./equipment.js')
  return equipment(el, params)
}

export function recordingSummary(el) {
  el.innerHTML = `<summary>单台设备录制满 8 小时</summary><div class="stack" data-output></div>`
  const area = el.querySelector('[data-output]')
  async function render(query = '') {
    const r = await api('/work/devices' + query)
    area.innerHTML = `<form class="toolbar"><input type="date" name="start" required aria-label="起始日期" value="${r.start}">至<input type="date" name="end" required aria-label="结束日期" value="${r.end}"><button class="primary">查询</button></form>
    <small>按已同步且时长完整的非停产日统计。各设备显示达到 8 小时的天数和占比。</small>
    <div class="wb-grid">${
      Object.entries(r.devices)
        .map(([id, name]) => {
          const records = r.entries.filter(
            (d) => d.device === id && !d.missing && !r.stops.includes(d.day),
          )
          const hits = records.filter((d) => d.uploadedMs >= 28800000).length
          return `<div class="wb-card"><header><b>${esc(name)}</b><span>${hits} / ${records.length} 天</span></header>${bar(hits / (records.length || 1))}<small>满 8 h 占比　${records.length ? pct(hits / records.length) : '—'}</small></div>`
        })
        .join('') || '<small>所选日期没有设备记录</small>'
    }</div>`
    area.querySelector('form').onsubmit = (e) => {
      e.preventDefault()
      return render('?' + new URLSearchParams(new FormData(e.target)))
    }
  }
  el.ontoggle = () => {
    if (el.open && !area.children.length) return render()
  }
}

export function dailyShare(r) {
  const valid = r.daily.filter((d) => d.strictMs != null && !d.missing)
  const total = valid.reduce((s, d) => s + d.strictMs, 0)
  const max = Math.max(1, ...valid.map((d) => d.uploadedMs || 0))
  return `<section class="panel stack wb"><header><h2>每日产出占比</h2><small>蓝色为上传，绿色为严格有效。占比按当前筛选范围内的严格有效总时长计算。</small></header>
  <div class="wb-shares">${r.daily.map((d) => (d.strictMs == null || d.missing ? `<div>${d.day}　${d.missing ? '时长缺失' : '未同步'}</div>` : `<div class="wb-share"><span>${d.day}</span><div class="bar"><i style="width:${(100 * d.uploadedMs) / max}%"></i><i style="width:${(100 * d.strictMs) / max}%"></i></div><small>有效 ${hours(d.strictMs)} / 上传 ${hours(d.uploadedMs)} · 有效率 ${pct(d.rate)}</small><b>${total ? pct(d.strictMs / total) : '—'}</b></div>`)).join('')}</div></section>`
}
