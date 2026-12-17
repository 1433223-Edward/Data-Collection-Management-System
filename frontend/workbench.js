import { api, esc, modal, options, today, toast } from './ui.js'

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
   ${
     r.editable
       ? `<details data-meta><summary>编辑场景和标签</summary><form class="stack">
   <label>任务名称<input name="title" maxlength="100" value="${esc(g.title)}"></label>
   <label>所属场景<input name="scenario" maxlength="100" value="${esc(g.scenario)}"></label>
   <label>标签（逗号分隔）<input name="tags" maxlength="240" value="${esc(g.tags.join('，'))}"></label>
   <button>保存场景</button></form></details>
   <h3>当前分配 · ${assigned.length} 项</h3>
   ${assigned.map((a) => `<div class="wb-variant"><div class="toolbar"><b>${esc(a.person)}</b>${a.day} · ${a.shift} · ${esc(a.task_name)}<div class="grow"></div><button data-close="${a.id}">已完成</button><button data-close="${a.id}">撤回</button></div><small>${esc(a.note)}</small></div>`).join('')}
   ${
     g.capped || g.missing
       ? '<div class="field-note">暂停分配，请选择其他任务。已分配的任务请核对后撤回或结束。</div>'
       : !r.people.length
         ? '<small>尚无在岗采集员，请先关联人员名单。</small>'
         : `<form data-dispatch class="stack"><div class="grid">
   <label>任务编号<select required name="task_id">${options(Object.fromEntries(g.variants.map((v) => [v.id, v.name])), g.variants.find((v) => codeTags(v) === 'HNT')?.id)}</select></label>
   <label>采集员<select required name="account">${options({ '': '请选择采集员', ...Object.fromEntries(r.people.map((p) => [p.account, p.name + ' · ' + p.account + (p.linked ? '' : '（未绑定）')])) })}</select></label>
   <label>采集日期<input type="date" name="day" required value="${today()}"></label>
   <label>班次<select name="shift">${['全天', '早班', '中班', '晚班', '临时班'].map((k) => `<option>${k}</option>`).join('')}</select></label></div>
   <input name="note" aria-label="任务说明" placeholder="任务说明（可选）" maxlength="300">
   <small>仅分配本地任务，不修改排班或云端数据。已绑定人员会在首页和站内信收到任务。</small>
   <button class="primary">分配任务</button></form>`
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
        return f.hasAttribute('data-dispatch')
          ? change('assign', d)
          : change('labels', { family: g.key, ...d })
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
const shiftText = (slots) =>
  slots
    .map((s) =>
      [
        s.shift,
        s.action,
        s.planned ? '计划 ' + s.planned : '',
        s.period ? '到场 ' + s.period : s.minutes ? '到场 ' + s.minutes + ' 分钟' : '',
      ]
        .filter(Boolean)
        .join(' · '),
    )
    .join('，') || '无排班登记'
export async function devices(el, query = '') {
  const r = await api('/work/devices' + query)
  const ids = Object.keys(r.devices).sort((a, b) =>
    r.devices[a].localeCompare(r.devices[b], 'zh', { numeric: true }),
  )
  const stats = (id) => {
    const records = r.entries.filter((d) => d.device === id && !d.missing && !r.stops.includes(d.day))
    const hits = records.filter((d) => d.uploadedMs >= 28800000).length
    return `<button class="wb-card" data-device="${esc(id)}"><header><b>${esc(r.devices[id])}</b><span>${hits} / ${records.length} 天</span></header>${bar(hits / (records.length || 1))}<small>满 8 h 占比　${records.length ? pct(hits / records.length) : '—'}</small></button>`
  }
  el.innerHTML = `<section class="panel stack wb">
  <header><h2>单台设备录制满 8 小时</h2><a href="#overview">运营总览 →</a></header>
  <form class="toolbar"><input type="date" name="start" required aria-label="起始日期" value="${r.start}">至<input type="date" name="end" required aria-label="结束日期" value="${r.end}"><button class="primary">查询</button><button type="button" data-latest>最近同步</button></form>
  <small>${r.fieldSite ? esc(r.fieldSite) + '名单内人员' : '当前场景'} · 已同步 ${r.days.length} 天。按上传时长计算，分母为该设备有完整数据的非停产日。点击设备查看明细。</small>
  <div class="wb-grid">${ids.map(stats).join('') || '<small>所选日期没有设备采集记录</small>'}</div>
  </section>
  <section class="panel stack wb">
    <header><h2>逐日明细</h2><div class="toolbar">
      <select aria-label="设备月份" data-month></select>
      <select aria-label="选择设备" data-machine>${options({ '': '全部设备', ...Object.fromEntries(ids.map((id) => [id, r.devices[id]])) })}</select>
      <button type="button" data-hits aria-pressed="false">只看达标日</button>
    </div></header>
    <div class="toolbar device-legend"><b>上传时长（小时）</b>
      <small><i class="hit"></i>≥ 8 h</small><small><i class="near"></i>6 至不足 8 h</small><small><i></i>不足 6 h</small><small>— 缺报或未同步</small>
    </div>
    <small>点数字看该设备的人员明细，点日期看当天全部所选设备。悬停可查看精确时长、有效时长和待筛条数。</small>
    <div class="device-sheet" data-days></div>
  </section>`
  const pick = el.querySelector('[data-machine]'),
    month = el.querySelector('[data-month]'),
    hits = el.querySelector('[data-hits]'),
    target = el.querySelector('[data-days]')
  const dates = []
  for (let t = Date.parse(r.start); t <= Date.parse(r.end); t += 86400000)
    dates.push(new Date(t).toISOString().slice(0, 10))
  const stops = new Set(r.stops),
    synched = new Set(r.days)
  const cells = new Map(r.entries.map((d) => [d.day + '|' + d.device, d]))
  const valid = (d) => d && !d.missing && d.uploadedMs != null
  const reached = (d) => valid(d) && !stops.has(d.day) && d.uploadedMs >= 28800000
  const months = [...new Set(dates.map((d) => d.slice(0, 7)))]
  const last = r.entries.find((d) => valid(d) && !stops.has(d.day))?.day || r.days[0] || r.end
  month.innerHTML = options(
    Object.fromEntries(
      months.map((m) => [
        m,
        m +
          ' · 全部设备 ' +
          r.entries.filter((d) => d.day.startsWith(m) && reached(d)).length +
          ' 次达标',
      ]),
    ),
    last.slice(0, 7),
  )
  const columns = () => (pick.value ? [pick.value] : ids)
  const values = (v) =>
    `<span>上传 <b>${hours(v.uploadedMs)}</b></span><span>有效 <b>${hours(v.strictMs)}</b></span><span>待筛 <b>${v.pending} 条</b>${v.missing ? ' · 缺时长' : ''}</span>`
  function showDay(date, device) {
    const rows = (device ? [device] : columns()).map((id) => cells.get(date + '|' + id)).filter(Boolean)
    const panel = modal(
      date + ' · ' + (device ? r.devices[device] : '设备明细'),
      `<div class="stack">
    <small>这里列出该设备实际上传人员的全天排班，班次时间不代表设备使用起止时间。</small>
    ${rows
      .map(
        (
          d,
        ) => `<div class="wb-day"><div class="wb-device-total"><b>${esc(r.devices[d.device])}</b>${values(d)}</div>
    ${d.people.map((p) => `<div class="wb-worker"><div>${p.account ? `<a href="#users?account=${encodeURIComponent(p.account)}&start=${r.start}&end=${r.end}&day=${d.day}">${esc(p.name)} →</a>` : esc(p.name)}<br><small>${esc(shiftText(p.slots))}</small></div>${values(p)}</div>`).join('') || '<small>查看个人明细需要人员和云端报表权限。</small>'}</div>`,
      )
      .join('')}
    </div>`,
    )
    panel.closest('dialog').classList.add('machine-details')
  }
  function cell(d) {
    if (!d) return '<td class="blank">—</td>'
    const color = !valid(d)
      ? 'blank'
      : d.uploadedMs >= 28800000
        ? 'hit'
        : d.uploadedMs >= 21600000
          ? 'near'
          : ''
    const label =
      d.day +
      ' ' +
      r.devices[d.device] +
      ' · 上传 ' +
      (valid(d) ? d.uploadedMs / 3600000 + ' 小时' : '时长缺失') +
      ' · 有效 ' +
      hours(d.strictMs) +
      ' · 待筛 ' +
      d.pending +
      ' 条'
    const hoursRaw = d.uploadedMs / 3600000
    const rounded = hoursRaw.toFixed(3)
    const below = (rounded === '8.000' || rounded === '6.000') && hoursRaw < Number(rounded)
    const display = valid(d) ? (below ? '&lt;' : '') + rounded : '待核'
    return `<td class="device-value ${color}"><button data-cell="${esc(d.device)}" aria-label="${esc(label)}" title="${esc(label)}">${display}</button></td>`
  }
  function render() {
    const filter = hits.getAttribute('aria-pressed') === 'true',
      cols = columns()
    hits.classList.toggle('primary', filter)
    for (const b of el.querySelectorAll('[data-device]'))
      b.setAttribute('aria-pressed', String(b.dataset.device === pick.value))
    const body = dates
      .filter((day) => day.startsWith(month.value))
      .map((day) => {
        const row = cols.map((id) => cells.get(day + '|' + id)),
          n = row.filter(reached).length,
          known = row.filter(valid).length
        if (filter && !n) return ''
        const label =
          day.slice(5).replace('-', '/') + ' 周' + '日一二三四五六'[new Date(day).getUTCDay()]
        const status = stops.has(day)
          ? '停产'
          : !synched.has(day)
            ? '未同步'
            : known
              ? n + ' / ' + known
              : row.some(Boolean)
                ? '待核'
                : '未上报'
        return `<tr data-date="${day}"><th scope="row">${row.some(Boolean) ? `<button data-open-day>${label}</button>` : label}</th>${row.map(cell).join('')}<td>${status}</td></tr>`
      })
      .join('')
    target.innerHTML = body
      ? `<table class="device-matrix" aria-label="设备逐日上传时长"><thead><tr><th scope="col">日期</th>${cols.map((id) => `<th scope="col">${esc(r.devices[id])}</th>`).join('')}<th scope="col">达标 / 已报</th></tr></thead><tbody>${body}</tbody></table>`
      : '<div class="empty">所选条件下没有达标日</div>'
    target.scrollTop = target.scrollLeft = 0
  }
  target.onclick = (e) => {
    const b = e.target.closest('button')
    if (b) showDay(b.closest('tr').dataset.date, b.dataset.cell)
  }
  hits.onclick = () => {
    hits.setAttribute('aria-pressed', String(hits.getAttribute('aria-pressed') !== 'true'))
    render()
  }
  pick.onchange = month.onchange = render
  for (const b of el.querySelectorAll('[data-device]'))
    b.onclick = () => {
      pick.value = pick.value === b.dataset.device ? '' : b.dataset.device
      render()
    }
  el.querySelector('form').onsubmit = (e) => {
    e.preventDefault()
    return devices(el, '?' + new URLSearchParams(new FormData(e.target)))
  }
  el.querySelector('[data-latest]').onclick = () => devices(el)
  render()
}

export function dailyShare(r) {
  const valid = r.daily.filter((d) => d.strictMs != null && !d.missing)
  const total = valid.reduce((s, d) => s + d.strictMs, 0)
  const max = Math.max(1, ...valid.map((d) => d.uploadedMs || 0))
  return `<section class="panel stack wb"><header><h2>每日产出占比</h2><small>蓝色为上传，绿色为严格有效。占比按当前筛选范围内的严格有效总时长计算。</small></header>
  <div class="wb-shares">${r.daily.map((d) => (d.strictMs == null || d.missing ? `<div>${d.day}　${d.missing ? '时长缺失' : '未同步'}</div>` : `<div class="wb-share"><span>${d.day}</span><div class="bar"><i style="width:${(100 * d.uploadedMs) / max}%"></i><i style="width:${(100 * d.strictMs) / max}%"></i></div><small>有效 ${hours(d.strictMs)} / 上传 ${hours(d.uploadedMs)} · 有效率 ${pct(d.rate)}</small><b>${total ? pct(d.strictMs / total) : '—'}</b></div>`)).join('')}</div></section>`
}
