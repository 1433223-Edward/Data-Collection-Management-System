import { api, esc, modal, options, toast, today, user, can } from './ui.js'

const clock = (m) => String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0')
const time = (s) => clock(s.start) + '-' + clock(s.end)
const boost = (d, n) => new Date(Date.parse(d) + n * 86400000).toISOString().slice(0, 10)
const hour = (n) => (n == null ? '—' : (+n).toFixed(2) + ' h')
const cash = (n) => (n == null ? '—' : '¥' + Number(n).toFixed(2))
const ratio = (a, b) => (b ? ((a * 100) / b).toFixed(1) + '%' : '—')
const sum = (arr, f) => arr.reduce((n, x) => n + (Number(f(x)) || 0), 0)
const opt = (values, v) => options(Object.fromEntries(values.map((k) => [k, k])), v)
const standard = { 早班: '08:30-12:30', 中班: '12:30-17:30', 晚班: '17:30-22:30' }
const names = { active: '在岗采集员', management: '管理人员', left: '已退出' }
const stat = (label, value, sub = '') =>
  `<div><small>${label}</small><strong>${value}</strong><small>${sub}</small></div>`
const slotText = (s) =>
  [
    s.shift,
    s.action,
    s.planned && '计划 ' + s.planned,
    s.period ? '到场 ' + s.period : s.minutes ? '到场 ' + s.minutes + ' 分钟' : '',
  ]
    .filter(Boolean)
    .map(esc)
    .join(' · ')
const planText = (slots) => slots.map(slotText).join('<br>') || '<small>未排班</small>'
export const personalShifts = (
  items,
) => `<div class="field-shifts"><header><h2>现场安排</h2><span class="badge">本人可见 · 只读</span></header>
  ${items.map((i) => `<div class="rowitem"><b>${i.day}</b>　${planText(i.slots)}</div>`).join('') || '<p>本周暂未安排现场班次</p>'}
  <small>下方可提交每周意愿。现场安排由领班调整，意愿不会直接计薪。</small></div>`

export function accountBox(person, data, reload) {
  const existing = person.link
  const choices = data.accounts.filter((a) => a.name === person.name)
  const box = modal(
    person.name + ' · 采集员登录',
    `<form class="stack field-edit">
    <p>绑定后，该账号可提交选班意愿，查看本人的安排和工资条。请先核对本人身份。</p>
    ${
      existing
        ? `<strong>已绑定 ${esc(existing.username)}</strong><small>解除后该账号停止访问现场工资及安排，历史记录保留。</small>`
        : `<label>登录账号<select name="uid">${choices.map((a) => `<option value="${a.id}">${esc(a.username)} · ${esc(a.name)}</option>`).join('')}<option value="">新建本地账号 · ${esc(person.account)}</option></select></label>
    <label data-password>设置独立的本机初始密码<input name="password" type="password" minlength="8" maxlength="128" autocomplete="new-password" placeholder="至少 8 位，请勿使用云端密码"></label>
    <label><input type="checkbox" required>已核对本人身份和线下验收资格</label>`
    }
    <button class="primary">${existing ? '解除绑定' : '确认开通'}</button></form>`,
  )
  const form = box.querySelector('form')
  if (!existing) {
    const toggle = () => {
      form.querySelector('[data-password]').hidden = !!form.elements.uid.value
      form.elements.password.disabled = !!form.elements.uid.value
      form.elements.password.required = !form.elements.uid.value
    }
    form.elements.uid.onchange = toggle
    toggle()
  }
  form.onsubmit = async (e) => {
    e.preventDefault()
    const vals = Object.fromEntries(new FormData(form))
    const link = existing
      ? { uid: existing.id, unlink: true }
      : vals.uid
        ? { uid: +vals.uid }
        : { password: vals.password }
    e.submitter.disabled = true
    try {
      await api('/field/binding', { account: person.account, ...link })
      box.close()
      await reload()
      toast(existing ? '已解除绑定' : '已开通个人选班和工资条')
    } finally {
      e.submitter.disabled = false
    }
  }
}

function editBox(person, data, reload) {
  const old = data.day < '2026-12-09'
  const box = modal(
    person.name + ' · ' + data.day,
    `<form class="stack field-edit">
    <div class="toolbar"><span class="badge">现场可修改</span><small>保存后本人可见，工资试算同步更新。原表不变。</small></div>
    ${person.intents.length ? `<div class="toolbar"><small>采用意愿</small>${person.intents.map((s, i) => `<button type="button" data-use="${i}">${time(s)}</button>`).join('')}</div>` : ''}
    <div class="stack" data-slots></div>
    <div class="toolbar"><button type="button" data-add>＋ 添加时段</button><div class="grow"></div><label>计薪日<select name="rate">${options({ '': '按星期判断', 工作日: '工作日', 周末及节假日: '周末及节假日' }, person.slots.find((s) => s.rate)?.rate)}</select></label></div>
    <small>计划时间用于通知。多段请逐段填写到场起止时间，含整班时按各段合计分钟算津贴，录制奖励和绩效按全天算一次。</small>
    <div class="toolbar"><button class="primary">保存现场安排</button>${person.manual ? '<button type="button" data-reset>恢复同步</button>' : ''}</div>
    </form>`,
  )
  box.closest('dialog').classList.add('field-dialog')
  const form = box.querySelector('form'),
    list = form.querySelector('[data-slots]')
  function add(s = {}) {
    const block = document.createElement('div')
    block.className = 'field-part'
    block.innerHTML = `<div class="toolbar"><label>班次<select name="shift">${options(old ? { 原班: '原班' } : { '': '未指定', ...Object.fromEntries(Object.entries(standard).map(([k, v]) => [k, k + ' ' + v])) }, s.shift)}</select></label>
    <label>手选班型<select name="action">${opt(['待核', '整班', '临时班', '排除'], s.action)}</select></label><div class="grow"></div><button type="button" data-remove>移除</button></div>
    <div class="grid"><label>计划时间段<input name="planned" placeholder="08:30-12:30" value="${esc(s.planned)}"></label>
    <label>到场时间段<input name="period" placeholder="例 09:10-12:00" value="${esc(s.period)}"></label>
    <label>或仅填到场分钟<input name="minutes" type="number" min="1" max="1440" value="${esc(s.minutes)}"></label></div>`
    const planned = block.querySelector('[name=planned]')
    block.querySelector('[name=shift]').onchange = (e) => {
      if (!planned.value || Object.values(standard).includes(planned.value))
        planned.value = standard[e.target.value] || ''
    }
    block.querySelector('[data-remove]').onclick = () => block.remove()
    list.append(block)
  }
  if (person.slots.length) person.slots.forEach(add)
  else add()
  box.querySelectorAll('[data-use]').forEach(
    (b) =>
      (b.onclick = () => {
        const intent = person.intents[b.dataset.use],
          planned = time(intent)
        if (
          list.children.length === 1 &&
          !person.slots.length &&
          ![...list.querySelectorAll('input')].some((n) => n.value) &&
          list.querySelector('[name=action]').value === '待核'
        )
          list.replaceChildren()
        const shift = Object.keys(standard).find((k) => standard[k] === planned)
        add({ shift: shift || '', planned, action: shift ? '整班' : '临时班' })
      }),
  )
  form.querySelector('[data-add]').onclick = () => add()
  const save = async (restore = false) => {
    const slots = [...list.children].map((row) =>
      Object.fromEntries([...row.querySelectorAll('[name]')].map((i) => [i.name, i.value])),
    )
    if (restore && !confirm('恢复排班表或设备排班中的班次？现场修改历史将保留。')) return
    if (!restore && !slots.length && !confirm('清空此人当天安排？对应工资将转为待核。')) return
    form.inert = true
    try {
      await api('/field/day', {
        day: data.day,
        account: person.account,
        rev: person.rev,
        restore,
        slots: slots.map((s) => ({ ...s, rate: form.elements.rate.value })),
      })
      box.close()
      await reload()
      toast('已更新，人员档案和工资试算同步生效')
    } finally {
      form.inert = false
    }
  }
  form.onsubmit = (e) => {
    e.preventDefault()
    return save()
  }
  const reset = form.querySelector('[data-reset]')
  if (reset) reset.onclick = () => save(true)
}

const scheduled = (r) => r.slots.some((s) => s.action === '整班' || s.action === '临时班')
const scheduledCount = (rows) => rows.filter(scheduled).length
const weekLabel = (day) => '周' + '日一二三四五六'[new Date(day).getUTCDay()]

async function changeRecord(day, account, reload) {
  const data = await api('/field/day?day=' + day)
  const p = data.people.find((a) => a.account === account)
  if (!p?.editable) return toast('已退出、无权限或工资已锁定，仅可查看')
  editBox(p, data, reload)
}

export function personnelPanel(el, history, day, goDay, reload) {
  const rows = history.items.filter((r) => r.day === day)
  const slots = rows.flatMap((r) => r.slots)
  const days = groupBy(history.items, 'day')
  const counts = ['整班', '临时班', '待核', '排除']
    .map((action) => {
      const n = slots.filter((s) => s.action === action).length
      return n ? `<span>${action} ${n} 段</span>` : ''
    })
    .join('')
  el.innerHTML = `<header><h2>${esc(user.fieldSite)} · 人员排班</h2>
  <div class="toolbar"><a href="#schedules?day=${esc(day)}">调整当天人员</a><a class="btn" href="#schedules?history">查看全部历史排班</a></div></header>
  <div class="toolbar"><b>${esc(day)} ${weekLabel(day)}</b>${history.stops.includes(day) ? '<span class="badge">停产日</span>' : ''}
  <span class="badge">已排 ${scheduledCount(rows)} 人</span>${counts}
  <div class="grow"></div><select aria-label="切换历史排班日期" data-pick-day>${options({ '': '选择有记录的日期', ...Object.fromEntries(days.map((g) => [g[0].day, g[0].day + ' · 已排 ' + scheduledCount(g) + ' 人'])) }, day)}</select></div>
  <small>手动排班表按人记录，未指定设备和任务。下方设备时间轴只统计已分配设备的班次。</small>
  ${
    rows.length
      ? `<div class="field-cards">${rows.map((r) => `<button data-change="${esc(r.account)}" title="核对 / 修改"><b>${esc(r.name)}</b><small>${planText(r.slots)}</small></button>`).join('')}</div>`
      : `<div class="field-note">当天没有人员排班记录。${days.length ? `<button data-latest>查看最近记录 · ${days[0][0].day}</button>` : ''}</div>`
  }`
  el.querySelector('[data-pick-day]').onchange = (e) => goDay(e.target.value)
  el.onclick = (e) => {
    const btn = e.target.closest('[data-change]')
    if (btn) return changeRecord(day, btn.dataset.change, reload)
    if (e.target.closest('[data-latest]')) goDay(days[0][0].day)
  }
}

async function historyPage(el) {
  let result
  el.innerHTML = `<section class="panel stack field">
  <header><h2>${esc(user.fieldSite)} · 历史排班</h2><div class="toolbar"><a href="#schedules">当日排班 →</a><a href="#schedules?devices">设备与自动排班 →</a>${can('pay') ? '<a href="#payroll">薪资管理 →</a>' : ''}</div></header>
  <div data-calendar class="field-calendar" aria-label="各日排班概况"></div>
  <div class="toolbar"><input type="search" placeholder="姓名或账号" aria-label="历史人员"><select aria-label="历史日期" data-dates></select>
  <select aria-label="班型" data-type>${options({ '': '全部班型', 整班: '整班', 临时班: '临时班', 待核: '待核', 排除: '排除', manual: '现场修改' })}</select><div class="grow"></div>
  ${user.role === 'admin' ? '<button data-sync>同步新版排班表</button>' : ''}</div>
  <div class="field-note" data-note></div><div data-history></div></section>`
  const target = el.querySelector('[data-history]'),
    calendar = el.querySelector('[data-calendar]'),
    dates = el.querySelector('[data-dates]'),
    filter = el.querySelector('[data-type]'),
    search = el.querySelector('input')
  function show() {
    for (const btn of calendar.querySelectorAll('button'))
      btn.setAttribute('aria-pressed', String(btn.dataset.pick === dates.value))
    const keyword = search.value.trim().toLowerCase()
    const list = result.items.filter(
      (r) =>
        (!dates.value || r.day === dates.value) &&
        (r.name + r.account).toLowerCase().includes(keyword) &&
        (!filter.value ||
          (filter.value === 'manual'
            ? r.origin === '现场修改'
            : r.slots.some((s) => s.action === filter.value))),
    )
    const opened = new Set([...target.querySelectorAll('details[open]')].map((d) => d.dataset.date))
    el.querySelector('[data-note]').textContent =
      `${result.version ? '本地版本 ' + result.version + ' · ' + result.synced.slice(0, 16).replace('T', ' ') + ' 同步' : '已关联排班表'}　名单 ${result.people} 人　当前 ${list.length} 人日 / ${sum(list, (r) => r.slots.length)} 段。现场修改优先，恢复同步可撤回手动覆盖。`
    const groups = groupBy(list, 'day')
    const keepOpen = groups.some((g) => opened.has(g[0].day))
    target.innerHTML =
      groups
        .map(
          (
            g,
            i,
          ) => `<details class="field-group" data-date="${g[0].day}" ${opened.has(g[0].day) || (!keepOpen && !i) || keyword ? 'open' : ''}><summary>
      <b>${g[0].day}</b><small>${g.length} 人有记录 · 已排 ${scheduledCount(g)} 人 · ${sum(g, (r) => r.slots.length)} 段</small><small>现场修改 ${g.filter((r) => r.origin === '现场修改').length} 人</small><strong>班次明细</strong></summary>
      ${g
        .map(
          (
            r,
          ) => `<div class="dispatch"><b>${esc(r.name)}</b><small>${esc(r.origin)}${r.stamp ? '<br>' + esc(r.stamp.slice(0, 16).replace('T', ' ')) : ''}</small><div>${planText(r.slots)}${r.minutes ? `<br><small>合计 ${r.minutes} 分钟</small>` : ''}</div>
      ${can('plan') ? `<button data-change="${esc(r.account)}">核对 / 修改</button>` : '<small>只读</small>'}</div>`,
        )
        .join('')}</details>`,
        )
        .join('') ||
      (result.stops.includes(dates.value)
        ? '<p class="empty">当天停产，没有符合条件的排班。</p>'
        : '<p class="empty">没有符合条件的排班</p>')
  }
  async function load() {
    result = await api('/field/history')
    const selected = dates.value
    const byDate = new Map(groupBy(result.items, 'day').map((g) => [g[0].day, g]))
    const allDays = [...new Set([...byDate.keys(), ...result.stops])].sort().reverse()
    dates.innerHTML = options(
      { '': '全部日期', ...Object.fromEntries(allDays.map((day) => [day, day])) },
      selected,
    )
    calendar.innerHTML =
      `<button data-pick=""><b>全部日期</b><small>${byDate.size} 天有记录</small></button>` +
      allDays
        .map((day) => {
          const rows = byDate.get(day) || []
          const stopped = result.stops.includes(day)
          return `<button data-pick="${day}" title="${day} · ${rows.length} 人有记录"><b>${day.slice(5)} ${weekLabel(day)}</b><small>${stopped ? '停产' : ''}${rows.length ? ' 已排 ' + scheduledCount(rows) + ' 人' : ''}</small></button>`
        })
        .join('')
    show()
  }
  calendar.onclick = (e) => {
    const btn = e.target.closest('[data-pick]')
    if (!btn) return
    dates.value = btn.dataset.pick
    show()
  }
  target.onclick = (e) => {
    const btn = e.target.closest('[data-change]')
    if (!btn) return
    return changeRecord(btn.closest('details').dataset.date, btn.dataset.change, load)
  }
  const sync = el.querySelector('[data-sync]')
  if (sync)
    sync.onclick = async () => {
      if (
        !confirm(
          '从已关联的手动排班表重新导入名单和历史班次？已有现场修改会保留，未覆盖日期跟随新版源表。',
        )
      )
        return
      sync.disabled = true
      try {
        const s = await api('/field/sync', {})
        await load()
        toast(`已同步 ${s.personDays} 人日、${s.segments} 段班次`)
      } finally {
        sync.disabled = false
      }
    }
  search.oninput =
    dates.onchange =
    filter.onchange =
      () => {
        if (result) show()
      }
  await load()
}

export async function board(el) {
  if (location.hash === '#schedules?history') return historyPage(el)
  const params = new URLSearchParams(location.hash.split('?')[1])
  let day = params.get('day') || today(),
    filter = params.get('name') || '',
    group = filter ? 'all' : 'active'
  el.innerHTML = `<section class="panel stack field">
    <header><h2>${esc(user.fieldSite)} · 当日排班</h2><div class="toolbar"><a class="btn" href="#schedules?history">历史排班</a><a href="#schedules?devices">设备排班与自动排班 →</a></div></header>
    <div class="toolbar"><button data-step="-1">前一天</button><input type="date" aria-label="排班日期" value="${esc(day)}"><button data-step="1">后一天</button><button data-step="0">今天</button><button data-reload>刷新意愿</button><div class="grow"></div>${can('pay') ? '<a href="#payroll">工资试算 →</a>' : ''}</div>
    <div class="toolbar"><select aria-label="名单范围">${options({ ...names, all: '全部成员', intent: '已提交意愿', assigned: '当天有班' }, group)}</select><input type="search" value="${esc(filter)}" placeholder="姓名或账号"><small>名单与意愿只读 · 班型与到场可调整 · 每 15 秒更新</small></div>
    <div data-board class="stack"></div></section>`
  const date = el.querySelector('[type=date]'),
    target = el.querySelector('[data-board]')
  let data,
    seq = 0
  function render() {
    const people = data.people.filter(
      (p) =>
        (group === 'all' ||
          group === p.group ||
          (group === 'intent' && p.intents.length) ||
          (group === 'assigned' && p.slots.some((s) => s.action !== '排除'))) &&
        (p.name + p.account).toLowerCase().includes(filter.trim().toLowerCase()),
    )
    people.sort(
      (a, b) =>
        Number(!!b.intents.length) - Number(!!a.intents.length) || a.name.localeCompare(b.name, 'zh'),
    )
    target.innerHTML = `<div class="field-note">当前 ${people.length} 人　已提交意愿 ${people.filter((p) => p.intents.length).length} 人　已安排 ${people.filter((p) => p.slots.some((s) => ['整班', '临时班'].includes(s.action))).length} 人</div>
    <div><div class="dispatch muted"><span>人员 / 登录</span><span>选班意愿 · 只读</span><span>当日班次 / 到场</span><span>操作</span></div>
    ${
      people
        .map(
          (
            p,
            i,
          ) => `<div class="dispatch"><div><b>${esc(p.name)}</b><br>${data.canBind && p.group === 'active' ? `<button class="field-link" data-bind="${i}">${p.linked ? '已绑定 · 管理' : '开通选班'}</button>` : `<small>${names[p.group] || '其他'}</small>`}</div>
    <div>${p.intents.map((s) => `<span class="badge">${time(s)} ${s.temporary ? '可临时' : ''}${s.preferred ? ' 优先' : ''}${s.double_ok ? ' 可双班' : ''}</span>`).join(' ') || `<small>${p.linked ? '未提交' : '未绑定选班'}</small>`}</div>
    <div>${planText(p.slots)}<br><small>${p.manual ? '现场修改 · ' + esc(p.stamp?.slice(5, 16).replace('T', ' ')) : p.slots.length ? (p.slots[0].origin === '设备排班' ? '设备排班同步' : '排班表同步') : ''}</small></div>
    <div>${p.editable ? `<button data-adjust="${i}">${p.slots.length ? '调整班型' : '安排班次'}</button>` : '<small>只读</small>'}</div></div>`,
        )
        .join('') || '<div class="empty">没有符合条件的人员</div>'
    }</div>`
    target.onclick = (e) => {
      const b = e.target.closest('button')
      if (!b) return
      if (b.dataset.bind != null) accountBox(people[b.dataset.bind], data, load)
      if (b.dataset.adjust != null) editBox(people[b.dataset.adjust], data, load)
    }
  }
  async function load() {
    const ticket = ++seq
    target.inert = true
    try {
      const result = await api('/field/day?day=' + encodeURIComponent(day))
      if (seq !== ticket) return
      data = result
      render()
    } finally {
      if (ticket === seq) {
        target.inert = false
        if (data) date.value = day = data.day
      }
    }
  }
  date.onchange = () => {
    if (date.value) {
      day = date.value
      load()
    }
  }
  el.querySelectorAll('[data-step]').forEach(
    (b) =>
      (b.onclick = () => {
        date.value = +b.dataset.step ? boost(day, +b.dataset.step) : today()
        date.onchange()
      }),
  )
  el.querySelector('[data-reload]').onclick = load
  el.querySelector('select').onchange = (e) => {
    group = e.target.value
    if (data) render()
  }
  el.querySelector('[type=search]').oninput = (e) => {
    filter = e.target.value
    if (data) render()
  }
  await load()
  const timer = setInterval(async () => {
    if (!el.isConnected) {
      clearInterval(timer)
      return
    }
    if (
      document.hidden ||
      document.querySelector('dialog[open]') ||
      target.inert ||
      target.contains(document.activeElement)
    )
      return
    const ticket = seq
    try {
      const fresh = await api('/field/day?day=' + encodeURIComponent(day))
      if (
        el.isConnected &&
        ticket === seq &&
        !document.querySelector('dialog[open]') &&
        JSON.stringify(fresh) !== JSON.stringify(data)
      ) {
        data = fresh
        render()
      }
    } catch (e) {
      clearInterval(timer)
      toast('自动更新暂停，请刷新页面。' + e.message)
    }
  }, 15000)
}
function groupBy(rows, field) {
  const groups = new Map()
  for (const r of rows) {
    if (!groups.has(r[field])) groups.set(r[field], [])
    groups.get(r[field]).push(r)
  }
  return [...groups.values()]
}
function total(rows, part = 'total') {
  const valid = rows.filter((x) => x.pay)
  return valid.length ? sum(valid, (r) => Math.round(Number(r.pay[part]) * 100)) / 100 : null
}
function personalSummary(rows) {
  const paid = rows.filter((r) => r.pay)
  if (!paid.length) return ''
  const timed = paid.filter((r) => r.minutes),
    minutes = sum(timed, (r) => r.minutes)
  const recorded = sum(paid, (r) => r.pay.uploaded)
  const effective = sum(paid, (r) => (r.pay.basis === 'B' ? r.pay.effective : r.pay.strict))
  return `<div class="field-note"><strong>${esc(paid[0].name)} · 计薪工作量</strong><p>录制 ${hour(recorded)}　有效 ${hour(effective)}　有效率 ${ratio(effective, recorded)}</p>
  <p>到场 ${minutes ? hour(minutes / 60) : '—'}　平均时薪 ${minutes ? cash((total(timed) * 60) / minutes) : '—'}</p><small>只累计已计薪日期，时薪只使用登记到场时长的日期。待审金额可能变化。</small></div>`
}
function slip(r, canEdit) {
  const pay = r.pay
  return `<details class="field-slip"><summary><b>${r.day.slice(5)}　${esc(r.name)}</b><span>${esc(r.slots.map((s) => s.action).join(' + ') || '未排班')}</span><small class="${r.status === '已审试算' ? '' : 'attention'}">${esc(r.status)}</small><strong>${cash(pay?.total)}</strong></summary>
  <div class="stack"><small>${esc(r.version)} · ${r.holiday ? '周末及节假日' : '工作日'} · ${r.batch ? '云端批次 #' + r.batch : '无对应采集记录'} · 人员对照 ${esc(r.scope)}</small>
  <div>${planText(r.slots)}</div>
  <div class="toolbar"><span>到场 ${r.minutes == null ? '—' : r.minutes + ' 分'}</span><span>录制 ${hour(r.uploaded)}</span><span>严格通过 ${hour(r.strict)}</span><span>待筛 ${r.pending ?? '—'} 条</span></div>
  ${
    pay
      ? `<div class="field-kpi">${stat('整班津贴', cash(pay.base))}${stat('上传奖励', cash(pay.bonus))}${stat('绩效', cash(pay.performance))}${stat('方案 ' + pay.basis + ' 合计', cash(pay.total))}</div>
  <small>方案 A　${cash(pay.plan_a)}　·　方案 B　${cash(pay.plan_b)}　·　补偿后有效 ${hour(pay.effective)}　·　按人日总额四舍五入</small>`
      : `<small>${esc(r.status)}，未计入合计。</small>`
  }
  ${canEdit && r.scope === '计入' ? `<a href="#schedules?day=${r.day}&name=${encodeURIComponent(r.account)}">核对当天排班 →</a>` : ''}</div></details>`
}

export async function wages(el, range = '', view = '', search = '', status = '') {
  const token = Symbol()
  el.queryToken = token
  const params = new URLSearchParams(range)
  if (can('pay') && user.role !== 'student') params.set('reports', 'true')
  const r = await api('/field/wages?' + params)
  if (token !== el.queryToken || !el.isConnected) return
  const finance = r.mode === 'finance',
    personal = r.mode === 'personal',
    analysis = r.mode === 'analysis'
  if (r.mode === 'unbound') {
    el.innerHTML =
      '<div class="panel stack"><h2>我的工资条</h2><p>尚未关联在岗名单。请联系管理员在排班中心核对并绑定本人账号。</p><a href="#availability">填写选班意愿 →</a></div>'
    return
  }
  if (analysis) {
    location.hash = 'analytics'
    return
  }
  const tabs = analysis
    ? {}
    : finance
      ? {
          '': '工资汇总',
          daily: '人日明细',
          issues: '待核对',
          weekly: '薪资周报',
          costs: '成本分析',
        }
      : { '': '我的工资条' }
  el.innerHTML = `<div class="stack field ${personal ? 'personal' : ''}">
   <div class="field-top"><small>${esc(r.site)}　/　${personal ? '仅本人可见' : finance ? '财务可见 · 金额只读' : '运营可见 · 无金额'}</small>
    <header><h2>${personal ? '我的工资条' : finance ? '薪资试算' : '数据分析'}</h2>
    <div class="toolbar">${r.canEdit ? '<a href="#schedules?history">历史排班 →</a><a href="#schedules">调整班次 →</a>' : ''}${finance ? '<a href="#ledger">本地工资台账 →</a>' : ''}</div></header>
    <form class="toolbar"><input type="date" name="start" aria-label="开始日期" value="${r.start}" required>至<input type="date" name="end" aria-label="结束日期" value="${r.end}" required><button>查询</button>
    <button type="button" data-week>本周</button><button type="button" data-prev>上周</button><button type="button" data-latest>最近同步</button></form>
    <small>云端已覆盖 ${r.covered} 天${r.coverage.last ? `，最新采集日 ${r.coverage.last}` : ''} · ${analysis ? '数据按采集日统计' : '当前为试算，未结算或发放。待筛成绩更新后金额可能变化。'}</small></div>
    <div class="toolbar">${Object.entries(tabs)
      .map(([k, v]) => `<button data-view="${k}">${v}</button>`)
      .join('')}<div class="grow"></div>
      ${personal ? '' : `<input type="search" placeholder="姓名或账号" value="${esc(search)}">`}
      ${analysis ? '' : `<select aria-label="核算状态">${options({ '': '全部状态', ...Object.fromEntries(r.entries.map((e) => [e.status, e.status])) }, status)}</select>`}</div>
    <div class="stack" data-wages></div>
    ${analysis ? '' : `<details class="panel"><summary>计算方式与数据来源</summary><p>按采集日汇总云端时长，每人每天只计算一次。A 使用严格通过时长，B 在 A 上增加忽略触觉与严格通过差额的 80%（默认制度）。2026 年 12 月 9 日起采用三班制。纯临时班只计有效时长绩效。单整班按标准班长算津贴。多段中有整班时，所有登记时段均计津贴，上传奖励和绩效按全天累计计算。最终采用的制度和方案可展开每天的明细核对。</p><p>班次优先使用现场保存的版本，未修改的日期跟随手动排班表。意愿不直接计薪，缺依据的金额显示为 —。</p><a href="#simulator">打开薪资模拟器 →</a></details>`}
  </div>`
  const target = el.querySelector('[data-wages]'),
    form = el.querySelector('form')
  const render = () => {
    el.querySelectorAll('[data-view]').forEach((b) =>
      b.classList.toggle('primary', b.dataset.view === view),
    )
    const scoped = finance && (view === 'weekly' || view === 'costs')
    if (input) input.hidden = scoped
    if (select) select.hidden = scoped
    if (scoped) {
      target.innerHTML = '<div class="field-report"></div>'
      const host = target.firstChild
      const module = view === 'weekly' ? import('./field-weekly.js') : import('./field-efficiency.js')
      module.then((m) => {
        if (host.isConnected) m.mount(host.attachShadow({ mode: 'open' }), r.reports)
      })
      return
    }
    const rows = r.entries.filter(
      (e) =>
        (!status || e.status === status) &&
        (e.name + e.account).toLowerCase().includes(search.toLowerCase().trim()),
    )
    if (!rows.length) {
      target.innerHTML = '<div class="panel empty">当前范围没有匹配记录。</div>'
      return
    }

    const reviewed = rows.filter((i) => i.status === '已审试算'),
      pending = rows.filter((i) => i.status === '暂算待审')
    const issues = rows.filter((i) => !i.pay && !['名单不计薪', '班次排除'].includes(i.status))
    target.innerHTML = `<div class="field-kpi">${stat('试算合计', cash(total(rows)), reviewed.length + pending.length + ' 个计薪人日')}${stat('已审部分', cash(total(reviewed)), reviewed.length + ' 人日')}${stat('暂算待审', cash(total(pending)), pending.length + ' 人日')}${stat('待核对', issues.length + ' 人日', '未计入合计')}</div>
    ${personal ? '' : `<div class="field-note">方案 A　${cash(total(rows, 'plan_a'))}　　方案 B　${cash(total(rows, 'plan_b'))}　　按天展开可核对班型和计算明细。</div>`}
    ${personal ? personalSummary(rows) : ''}
    <div class="panel"><header><h2>${view === 'issues' ? '待核对' : personal ? '每日明细' : view === 'daily' ? '人日明细' : '人员汇总'}</h2><small>点击展开</small></header>
    ${
      view === 'issues'
        ? issues.map((i) => slip(i, r.canEdit)).join('') || '<p class="empty">没有缺少计薪依据的记录</p>'
        : personal || view === 'daily'
          ? rows.map((i) => slip(i, r.canEdit)).join('')
          : groupBy(rows, 'account')
              .sort((a, b) => a[0].name.localeCompare(b[0].name, 'zh'))
              .map(
                (g) =>
                  `<details class="field-group"><summary><b>${esc(g[0].name)}</b><small>${g[0].scope === '计入' ? g.filter((i) => i.pay).length + ' 个计薪人日' : esc(g[0].scope)}</small><small>${g.filter((i) => i.status === '暂算待审').length} 天待审</small><strong>${cash(total(g))}</strong></summary>${g.map((i) => slip(i, r.canEdit)).join('')}</details>`,
              )
              .join('')
    }</div>`
  }
  el.querySelectorAll('[data-view]').forEach(
    (b) =>
      (b.onclick = () => {
        view = b.dataset.view
        render()
      }),
  )
  const input = el.querySelector('[type=search]'),
    select = el.querySelector('select')
  if (input)
    input.oninput = () => {
      search = input.value
      render()
    }
  if (select)
    select.onchange = () => {
      status = select.value
      render()
    }
  const load = (q) => wages(el, q, view, search, '')
  form.onsubmit = (e) => {
    e.preventDefault()
    load('?' + new URLSearchParams(new FormData(form)))
  }
  const week = (offset) => {
    const monday = boost(today(), offset - ((new Date(today()).getUTCDay() + 6) % 7))
    load('?start=' + monday + '&end=' + boost(monday, 6))
  }
  form.querySelector('[data-week]').onclick = () => week(0)
  form.querySelector('[data-prev]').onclick = () => week(-7)
  form.querySelector('[data-latest]').onclick = () => load('')
  render()
}
