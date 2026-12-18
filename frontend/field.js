import { classroom } from './classroom.js'
import { standard, rangeTitle, slotCard, symbol } from './timetable.js'
import { weekGrid, selectedDay, timeline, pickRange, inspectCell } from './coverage.js'
import { api, esc, modal, options, toast, today, user, can } from './ui.js'

const clock = (m) => String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0')
const time = (s) => clock(s.start) + '-' + clock(s.end)
const boost = (d, n) => new Date(Date.parse(d) + n * 86400000).toISOString().slice(0, 10)
const hour = (n) => (n == null ? '—' : (+n).toFixed(2) + ' h')
const cash = (n) => (n == null ? '—' : '¥' + Number(n).toFixed(2))
const ratio = (a, b) => (b ? ((a * 100) / b).toFixed(1) + '%' : '—')
const sum = (arr, f) => arr.reduce((n, x) => n + (Number(f(x)) || 0), 0)
const opt = (values, v) => options(Object.fromEntries(values.map((k) => [k, k])), v)
const names = { active: '在岗采集员', management: '管理人员', left: '已退出' }
const stat = (label, value, sub = '') =>
  `<div><small>${label}</small><strong>${value}</strong><small>${sub}</small></div>`
const slotText = (s) =>
  [
    s.mode === '培训' ? '培训' : '',
    s.shift,
    s.action,
    s.device_name || (s.mode === '培训' ? '设备号待补' : ''),
    s.task_name,
    s.task_title,
    s.planned && '计划 ' + s.planned,
    s.period ? '到场 ' + s.period : s.minutes ? '到场 ' + s.minutes + ' 分钟' : '',
  ]
    .filter(Boolean)
    .map(esc)
    .join(' · ')
const planText = (slots) => slots.map(slotText).join('<br>') || '<small>未排班</small>'
export const personalShifts = (items) => `<section class="field-shifts tt-personal">
<header><h2>现场安排</h2><span class="badge">本人可见 · 只读</span></header>
${items.map((i) => `<div class="tt-entry"><time datetime="${esc(i.day)}"><b>${i.day.slice(5).replace('-', '/')}</b><small>${weekLabel(i.day)}</small></time><div>${i.slots.map(slotCard).join('')}</div></div>`).join('') || '<p>未来七天暂未安排现场班次</p>'}
<small>现场安排由领班调整，排班申请不会直接计薪。</small></section>`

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

async function editBox(person, data, reload, preferredTask = '', preset = null) {
  const old = data.day < '2026-12-09'
  const templates = old ? { 早班: '08:30-15:30', 晚班: '15:30-22:30' } : standard
  const { devices, tasks, updated, unavailable } = await api('/field/resources?day=' + data.day)
  const parseSpan = (text) => {
    const vals = String(text || '')
      .replaceAll('：', ':')
      .split(/[-–]/)
      .map((t) => t.trim().split(':'))
    if (vals.length !== 2 || vals.some((pair) => pair.length !== 2)) return null
    const [a, b] = vals.map(([h, m]) => +h * 60 + +m)
    return a < b ? [a, b] : null
  }
  const occupied = new Map()
  for (const other of data.people) {
    if (other.account === person.account) continue
    for (const s of other.slots) {
      if (!s.device_id || s.action === '排除') continue
      const id = devices[s.device_id]?.station || devices[s.device_id]?.name || s.device_id
      const times = occupied.get(id) || []
      occupied.set(id, [
        ...times,
        ...[s.planned, s.period]
          .map(parseSpan)
          .filter(Boolean)
          .map((time) => ({ time, training: s.mode === '培训' })),
      ])
    }
  }
  const pending = data.day >= today()
  const deviceChoices = Object.values(devices).sort((a, b) =>
    a.name.localeCompare(b.name, 'zh', { numeric: true }),
  )
  const taskChoices = Object.values(tasks).sort((a, b) =>
    a.name.localeCompare(b.name, 'zh', { numeric: true }),
  )
  const taskLabel = (t) =>
    [
      t.name,
      t.title,
      t.scenario,
      t.capped ? '已达上限' : t.missing ? '待核对' : '余 ' + hour(t.remainingMs / 3600000),
    ]
      .filter(Boolean)
      .join(' · ')
  const box = modal(
    person.name + ' · ' + data.day,
    `<form class="stack field-edit">
    <div class="toolbar"><span class="badge">任务进度截至 ${esc(updated)}</span><small>有效时长满 10 小时或时长缺失时不可新增分配。</small></div>
    ${person.intents.length ? `<div class="toolbar"><small>采用申请</small>${person.intents.map((s, i) => `<button type="button" data-use="${i}">${time(s)}</button>`).join('')}</div>` : ''}
    <div class="stack" data-slots></div>
    <div class="toolbar"><button type="button" data-add>＋ 添加时段</button><div class="grow"></div><label>计薪日<select name="rate">${options({ '': '按星期判断', 工作日: '工作日', 周末及节假日: '周末及节假日' }, person.slots.find((s) => s.rate)?.rate)}</select></label></div>
    <small>保存后会通知本人并更新工资试算。计划时间用于检查设备冲突，到场时间请按实际登记。历史排班原来没有设备或任务时，可保留空白。</small>
    <div class="toolbar"><button class="primary">保存现场安排</button>${person.manual ? '<button type="button" data-reset>恢复同步</button>' : ''}</div>
    </form>`,
  )
  box.closest('dialog').classList.add('field-dialog')
  const form = box.querySelector('form'),
    list = form.querySelector('[data-slots]')
  function add(s = {}) {
    const block = document.createElement('div')
    block.className = 'field-part'
    block.innerHTML = `<div class="toolbar"><label>班次<select name="shift">${options({ '': '自定义时段', ...Object.fromEntries(Object.entries(templates).map(([k, v]) => [k, k + ' ' + v])), ...(s.shift === '原班' ? { 原班: '原班 · 保留原时段' } : {}) }, s.shift)}</select></label>
    <label>设备用途<select name="mode">${options({ 采集: '正常采集 · 单人', 培训: '培训 · 多人共用' }, s.mode)}</select></label>
    <label>手选班型<select name="action">${opt(['待核', '整班', '临时班', '排除'], s.action)}</select></label><div class="grow"></div><button type="button" data-remove>移除</button></div>
    ${taskChoices.length > 10 ? '<input type="search" data-task-query aria-label="筛选可选任务" placeholder="搜索任务编号、名称或场景">' : ''}
    <div class="field-resources">
    <label>设备号<select name="device_id"><option value="">请选择设备</option></select></label>
    <label><span data-task-label>任务种类</span><select name="task_id"><option value="">请选择任务</option></select></label>
    </div>
    <small data-resource-note></small>
    <div class="grid"><label>计划时间段<input name="planned" placeholder="08:30-12:30" value="${esc(s.planned)}"></label>
    <label>到场时间段<input name="period" placeholder="例 09:10-12:00" value="${esc(s.period)}"></label>
    <label>或仅填到场分钟<input name="minutes" type="number" min="1" max="1440" value="${esc(s.minutes)}"></label></div>`
    const planned = block.querySelector('[name=planned]')
    const device = block.querySelector('[name=device_id]'),
      task = block.querySelector('[name=task_id]'),
      mode = block.querySelector('[name=mode]'),
      action = block.querySelector('[name=action]')
    function option(select, value, text, disabled = false) {
      const opt = new Option(text, value)
      opt.disabled = disabled
      select.add(opt)
    }
    deviceChoices.forEach((d) =>
      option(device, d.id, d.name + (d.fault ? ' · 故障' : ''), d.fault && s.device_id !== d.id),
    )
    taskChoices.forEach((t) =>
      option(task, t.id, taskLabel(t), (t.capped || t.missing) && s.task_id !== t.id),
    )
    if (s.device_id && !devices[s.device_id]) option(device, s.device_id, s.device_name + ' · 原设备')
    if (s.task_id && !tasks[s.task_id]) option(task, s.task_id, s.task_name + ' · 原任务')
    device.value = s.device_id || ''
    const preferred = tasks[preferredTask]
    task.value =
      s.task_id ||
      (mode.value !== '培训' && pending && preferred && !preferred.capped && !preferred.missing
        ? preferredTask
        : '')
    const choicesChanged = () => {
      const t = tasks[task.value],
        excluded = action.value === '排除'
      const training = mode.value === '培训'
      const pendingGroup = training && !!s.training_group
      device.disabled = excluded || pendingGroup
      const require =
        !excluded &&
        !pendingGroup &&
        (pending || training || !!s.device_id || !!task.value || !!device.value)
      device.required = planned.required = require
      task.required = require && !training
      task.disabled = excluded || pendingGroup
      block.querySelector('[data-task-label]').textContent = training ? '培训任务（选填）' : '任务种类'
      block.querySelector('[data-resource-note]').textContent = excluded
        ? '排除后释放该段设备和任务'
        : pendingGroup
          ? '设备号待补，请在当天时间轴点「补设备号」统一补录。'
          : training
            ? '同一设备同时段可安排多名学员，不能与正常采集混用。'
            : t
              ? taskLabel(t)
              : '同时选择设备号和任务种类。'
    }
    device.onchange = task.onchange = action.onchange = choicesChanged
    mode.onchange = () => {
      if (mode.value === '培训') {
        if (action.value === '待核') action.value = '临时班'
        if (!s.task_id) task.value = ''
        if (!planned.value && s.period && !s.training_group) planned.value = s.period
      }
      updateDevices()
      choicesChanged()
    }
    const query = block.querySelector('[data-task-query]')
    if (query)
      query.oninput = () => {
        const text = query.value.trim().toLowerCase()
        const results = taskChoices.filter((t) =>
          [t.name, t.title, t.scenario].join(' ').toLowerCase().includes(text),
        )
        const selected = task.value
        task.replaceChildren(
          new Option(results.length ? '请选择任务 · ' + results.length + ' 项' : '没有匹配任务', ''),
        )
        results.forEach((t) =>
          option(task, t.id, taskLabel(t), (t.capped || t.missing) && s.task_id !== t.id),
        )
        if (results.some((t) => t.id === selected)) task.value = selected
        choicesChanged()
      }
    function updateDevices() {
      const span = parseSpan(planned.value)
      const overlaps = ([a, b]) => (span ? a < span[1] && b > span[0] : a === 0 && b === 1440)
      for (const opt of device.options) {
        const d = devices[opt.value]
        if (!d) continue
        const retired =
          (d.activeUntil && d.activeUntil < data.day) || (d.activeFrom && d.activeFrom > data.day)
        const name = d.station || d.name
        const booking = (occupied.get(name) || []).filter((i) => overlaps(i.time))
        const share = mode.value === '培训' && booking.length && booking.every((i) => i.training)
        const state = retired
          ? '不在用'
          : d.fault
            ? '故障'
            : d.status === '备用'
              ? '备用'
              : unavailable[d.id]?.some(overlaps)
                ? '停机 / 维护'
                : booking.length && !share
                  ? '已占用'
                  : ''
        const unchanged =
          s.device_id === d.id &&
          planned.value === (s.planned || '') &&
          (s.mode || '采集') === mode.value
        opt.disabled = !!state && !unchanged
        opt.textContent = d.name + (state ? ' · ' + state : share ? ' · 可加入培训' : '')
        if (opt.selected && opt.disabled) device.value = ''
      }
    }
    choicesChanged()
    planned.oninput = updateDevices
    updateDevices()
    block.querySelector('[name=shift]').onchange = (e) => {
      const value = e.target.value
      if (templates[value]) {
        planned.value = templates[value]
        if (action.value !== '排除') action.value = '整班'
      } else if (!value) {
        if (Object.values(templates).includes(planned.value)) planned.value = ''
        if (action.value !== '排除') action.value = '临时班'
        planned.focus()
      }
      choicesChanged()
      updateDevices()
    }
    block.querySelector('[data-remove]').onclick = () => block.remove()
    list.append(block)
  }
  person.slots.forEach(add)
  if (preset) add(preset)
  else if (!person.slots.length) add()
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
        if ([...list.querySelectorAll('[name=planned]')].some((n) => n.value === planned)) {
          toast('已选择该时段')
          return
        }
        const shift = Object.keys(templates).find((k) => templates[k] === planned)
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
        slots: slots.map((s) => ({
          ...s,
          shift: old && s.shift ? '原班' : s.shift,
          rate: form.elements.rate.value,
        })),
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
  <div class="toolbar"><a href="#schedules?day=${esc(day)}">查看当天人员</a><a class="btn" href="#schedules?history">排班表查询与同步</a></div></header>
  <div class="toolbar"><b>${esc(day)} ${weekLabel(day)}</b>${history.stops.includes(day) ? '<span class="badge">停产日</span>' : ''}
  <span class="badge">已排 ${scheduledCount(rows)} 人</span>${counts}
  <div class="grow"></div><select aria-label="切换历史排班日期" data-pick-day>${options({ '': '选择有记录的日期', ...Object.fromEntries(days.map((g) => [g[0].day, g[0].day + ' · 已排 ' + scheduledCount(g) + ' 人'])) }, day)}</select></div>
  <small>已分配设备和任务的班次按原计划展示。手动表内缺失的设备和任务不做推断。</small>
  ${
    rows.length
      ? `<div class="field-cards">${rows.map((r) => `<button data-change="${esc(r.account)}" ${can('plan') ? 'title="核对 / 修改"' : 'disabled'}><b>${esc(r.name)}</b><small>${planText(r.slots)}</small></button>`).join('')}</div>`
      : `<div class="field-note">当天没有人员排班记录。${days.length ? `<button data-latest>查看最近记录 · ${days[0][0].day}</button>` : ''}</div>`
  }`
  el.querySelector('[data-pick-day]').onchange = (e) => goDay(e.target.value)
  el.onclick = (e) => {
    const btn = e.target.closest('[data-change]')
    if (btn) return changeRecord(day, btn.dataset.change, reload)
    if (e.target.closest('[data-latest]')) goDay(days[0][0].day)
  }
}

async function historyPage(el, reloadBoard) {
  let result
  el.innerHTML = `<section class="panel stack field">
  <div data-calendar class="field-calendar" aria-label="各日排班概况"></div>
  <div class="toolbar"><input type="search" placeholder="姓名或账号" aria-label="历史人员"><select aria-label="历史日期" data-dates></select>
  <select aria-label="班型" data-type>${options({ '': '全部班型', 整班: '整班', 临时班: '临时班', 待核: '待核', 排除: '排除', manual: '现场修改' })}</select><div class="grow"></div>
  ${can('manage') ? '<button data-sync>同步新版排班表</button>' : ''}</div>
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
    return changeRecord(btn.closest('details').dataset.date, btn.dataset.change, async () => {
      await load()
      await reloadBoard()
    })
  }
  const sync = el.querySelector('[data-sync]')
  if (sync) {
    const importRoster = async (file) => {
      if (
        !confirm(
          file
            ? `上传「${file.name}」到本站并更新名单和历史班次？请使用完整排班表。现场修改和已登记的停产日会保留，服务器只保存名单和排班数据。`
            : '从已关联的手动排班表重新导入名单和历史班次？已有现场修改会保留，未覆盖日期跟随新版源表。',
        )
      )
        return
      sync.disabled = true
      try {
        const body = file ? new FormData() : {}
        if (file) body.append('file', file)
        const s = await api('/field/sync', body)
        await load()
        await reloadBoard()
        toast(`已同步 ${s.personDays} 人日、${s.segments} 段班次`)
      } finally {
        sync.disabled = false
      }
    }
    sync.onclick = () => {
      if (!result) return
      if (!result.uploadRequired) return importRoster()
      const input = document.createElement('input')
      input.type = 'file'
      input.accept = '.xlsx'
      input.onchange = () => {
        if (input.files.length) return importRoster(input.files[0])
      }
      input.click()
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
  const params = new URLSearchParams(location.hash.split('?')[1])
  const preferredTask = params.get('task') || ''
  let day = params.get('day') || today(),
    filter = params.get('name') || '',
    group = filter ? 'all' : 'active'
  el.innerHTML = `<section class="panel field tt-board">
    <div class="tt-tools">
      <div class="tt-range">
        <button data-step="-7" aria-label="上一周" title="上一周">${symbol('prev')}</button>
        <label class="tt-period"><b data-title>本周排班</b>${symbol('date')}<input type="date" aria-label="排班日期" value="${esc(day)}"></label>
        <button data-step="7" aria-label="下一周" title="下一周">${symbol('next')}</button>
        <button data-step="0">今天</button>
      </div>
      <div class="tt-scope">
        <label class="tt-filter">${symbol('search')}<input type="search" aria-label="搜索排班人员" value="${esc(filter)}" placeholder="姓名或账号"></label>
        <select aria-label="名单范围">${options({ ...names, all: '全部成员', intent: '有申请', assigned: '有班次' }, group)}</select>
        <button data-reload aria-label="刷新申请" title="刷新申请">${symbol('refresh')}</button>
      </div>
    </div>
    <div data-preferred hidden class="field-note"></div>
    <div data-grid aria-label="一周班次与设备占用"></div>
    <div class="cap-key"><span class="cap-full">满员</span><span class="cap-gap">有空缺</span><span class="cap-open">空班</span><span class="cap-over">超员或冲突</span><small>按全场可用设备统计 · 同机培训占 1 台</small><div class="grow"></div><a href="#devices?downtime">设备停机</a><a href="#tasks">任务进度</a></div>
    <details class="cv-archive"><summary>排班表查询与同步</summary><div data-archive></div></details>
  </section>
  <section class="panel field tt-roster">
    <header class="tt-day-head">
      <div><h2 data-day-label></h2><small data-count></small></div>
      <div class="tt-range"><button data-step="-1" aria-label="前一天">${symbol('prev')}</button><button data-step="1" aria-label="后一天">${symbol('next')}</button>${can('plan') ? `<button data-class>同机培训</button><button class="primary" data-pick-day>${symbol('plus')}安排班次</button>` : ''}</div>
    </header>
    <div data-timeline></div>
    <header class="cap-roster-label"><h3>排班与申请</h3><small>筛选只影响名单和高亮，工位始终按全场计算</small></header>
    <div data-board></div>
    <div class="tt-bottom"><small data-reference>每 15 秒更新</small>${can('pay') ? '<a href="#payroll">工资试算 →</a>' : ''}</div>
  </section>`
  const date = el.querySelector('[type=date]'),
    grid = el.querySelector('[data-grid]'),
    chart = el.querySelector('[data-timeline]'),
    target = el.querySelector('[data-board]')
  const reference = new Map()
  const summary = (p) => {
    const m = reference.get(p.account)
    if (!m) return ''
    return `<a class="tt-profile" href="#users?account=${encodeURIComponent(p.account)}&start=${m.start}&end=${m.end}">到场 ${m.attendanceDays} 天 · 效率 ${m.efficiency == null ? '—' : (m.efficiency * 100).toFixed(1) + '%'}</a>`
  }
  let data,
    people = [],
    seq = 0
  const matches = (p) =>
    (group === 'all' ||
      group === p.group ||
      (group === 'intent' && p.intents.length) ||
      (group === 'assigned' && p.slots.some((s) => s.action !== '排除'))) &&
    (p.name + p.account).toLowerCase().includes(filter.trim().toLowerCase())
  const priority = (p) =>
    p.intents.length && !scheduled(p) ? 0 : scheduled(p) ? 1 : p.slots.length ? 2 : 3
  const edit = (p, preset) => editBox(p, data, load, preferredTask, preset)
  function zoomLabel() {
    const zoom = chart.querySelector('[data-zoom]')
    if (!zoom) return
    const large = chart.classList.contains('cv-zoom')
    zoom.textContent = large ? '显示全天' : '放大时间轴'
    zoom.setAttribute('aria-pressed', String(large))
  }
  function render() {
    if (!data || !target.isConnected) return
    people = data.people
      .filter(matches)
      .sort((a, b) => priority(a) - priority(b) || a.name.localeCompare(b.name, 'zh'))
    const pending = people.filter((p) => p.intents.length && !scheduled(p)).length
    el.querySelector('[data-title]').textContent = rangeTitle(data.week)
    el.querySelector('[data-day-label]').textContent =
      `${+data.day.slice(5, 7)}月${+data.day.slice(8)}日  ${weekLabel(data.day)} · ${data.stopped ? '停产日' : '当日安排'}`
    const current = selectedDay(data)
    const cv = current.coverage
    const filtering = !!filter.trim() || !['all', 'active'].includes(group)
    grid.innerHTML = weekGrid(data, matches, filtering)
    const left = chart.querySelector('.cv-scroll')?.scrollLeft || 0
    chart.innerHTML = timeline(data, matches, filtering)
    zoomLabel()
    if (left && chart.querySelector('.cv-scroll')) chart.querySelector('.cv-scroll').scrollLeft = left
    const addDay = el.querySelector('[data-pick-day]')
    if (addDay)
      addDay.disabled = el.querySelector('[data-class]').disabled =
        !data.canEdit || data.stopped || cv.trial
    el.querySelector('[data-count]').textContent = cv.trial
      ? '试运行'
      : data.stopped
        ? '停产日'
        : `${cv.bands.length === 2 ? '两班制' : '三班制'}　已排 ${new Set(cv.bars.map((b) => b.account)).size} 人　待排 ${pending} 人`
    target.hidden = el.querySelector('.cap-roster-label').hidden = cv.trial
    if (cv.trial) {
      target.innerHTML = ''
      return
    }
    target.innerHTML = `<div class="tt-person tt-labels"><span>人员与效率</span><span>排班申请</span><span>班次 · 设备 · 任务</span><span>操作</span></div>
    ${
      people
        .map(
          (p, i) => `<div class="tt-person">
      <div><b>${esc(p.name)}</b>${summary(p)}${data.canBind && p.group === 'active' ? `<button class="field-link" data-bind="${i}">${p.linked ? '已绑定 · 管理' : '开通选班'}</button>` : ''}</div>
      <div class="tt-intent">${p.intents.map((s) => `<span>${time(s)}${s.temporary ? ' · 临时' : ''}${s.preferred ? ' · 优先' : ''}${s.double_ok ? ' · 可双班' : ''}</span>`).join('') || `<small>${p.linked ? '未提交申请' : '未绑定选班'}</small>`}</div>
      <div class="tt-assignments">${p.slots.map(slotCard).join('') || '<small>未安排</small>'}${p.manual ? `<small>现场修改 · ${esc(p.stamp?.slice(5, 16).replace('T', ' '))}</small>` : p.slots.length ? `<small>${p.slots[0].origin === '设备排班' ? '设备排班同步' : '排班表同步'}</small>` : ''}</div>
      <div>${p.editable ? `<button data-adjust="${i}">${p.slots.length ? '调整班次' : '安排班次'}</button>` : '<small>只读</small>'}</div></div>`,
        )
        .join('') || '<div class="empty">没有符合当前筛选的人员</div>'
    }`
  }
  target.onclick = (e) => {
    const btn = e.target.closest('button')
    if (!btn) return
    if (btn.dataset.bind != null) accountBox(people[btn.dataset.bind], data, load)
    if (btn.dataset.adjust != null) edit(people[btn.dataset.adjust])
  }
  const fetchDay = (d) =>
    api('/field/day?day=' + encodeURIComponent(d) + '&include_week=true&include_capacity=true')
  async function load(next = day) {
    const ticket = ++seq
    grid.inert = chart.inert = target.inert = true
    try {
      const result = await fetchDay(next)
      if (ticket !== seq || !target.isConnected) return false
      if (!result.week?.[0]?.coverage) throw Error('请重启本机服务后加载周课表')
      data = result
      date.value = day = data.day
      render()
      return true
    } finally {
      if (ticket === seq) {
        grid.inert = chart.inert = target.inert = false
        date.value = day
      }
    }
  }
  const train = (spec = {}) => {
    if (data?.canEdit && !target.inert) return classroom(data, load, spec)
  }
  const classButton = el.querySelector('[data-class]')
  if (classButton) classButton.onclick = () => train()
  const open = (window) => {
    if (data && !target.inert) inspectCell(data, window, people, summary, edit, train)
  }
  const rangeOf = (b) => ({ start: +b.dataset.start, end: +b.dataset.end })
  grid.onclick = async (e) => {
    const btn = e.target.closest('[data-cell],[data-select-day]')
    if (!btn) return
    const next = btn.dataset.cell || btn.dataset.selectDay
    if (next !== day && !(await load(next))) return
    if (btn.dataset.kind) open(rangeOf(btn))
    else if (matchMedia('(max-width:760px)').matches)
      el.querySelector('.tt-roster').scrollIntoView({ block: 'start' })
  }
  chart.onclick = (e) => {
    const btn = e.target.closest('button')
    if (!btn) return
    if (btn.hasAttribute('data-zoom')) {
      chart.classList.toggle('cv-zoom')
      return zoomLabel()
    }
    if (btn.dataset.bindTraining) return train({ group: btn.dataset.bindTraining })
    if (btn.dataset.joinTraining) return train({ ...rangeOf(btn), device: btn.dataset.joinTraining })
    if (btn.hasAttribute('data-window')) return open(rangeOf(btn))
    const p = data.people.find((p) => p.account === btn.dataset.bar)
    if (!p) return
    const box = modal(
      p.name + ' · ' + day,
      `<div class="stack">${summary(p)}${p.slots.map(slotCard).join('')}${p.editable ? '<button class="primary" data-modify>调整班次与到场</button>' : ''}</div>`,
    )
    if (p.editable)
      box.querySelector('[data-modify]').onclick = () => {
        box.close()
        edit(p)
      }
  }
  const addDay = el.querySelector('[data-pick-day]')
  if (addDay)
    addDay.onclick = () => {
      if (data && !target.inert) pickRange(data, open)
    }
  const archive = el.querySelector('.cv-archive')
  archive.ontoggle = async () => {
    if (!archive.open) return
    const content = archive.querySelector('[data-archive]')
    await historyPage(content, load)
    if (params.has('history') && archive.open) archive.scrollIntoView({ block: 'start' })
  }
  if (params.has('history')) archive.open = true
  date.onchange = () => (date.value ? load(date.value) : (date.value = day))
  for (const b of el.querySelectorAll('[data-step]'))
    b.onclick = () => load(+b.dataset.step ? boost(day, +b.dataset.step) : today())
  el.querySelector('[data-reload]').onclick = () => load()
  el.querySelector('select').onchange = (e) => {
    group = e.target.value
    render()
  }
  el.querySelector('[type=search]').oninput = (e) => {
    filter = e.target.value
    render()
  }
  await load()
  const note = el.querySelector('[data-reference]')
  if (can('roster') && can('xdata')) {
    api('/roster')
      .then((r) => {
        if (!target.isConnected) return
        for (const m of r.members) reference.set(m.account, { ...m, start: r.start, end: r.end })
        note.textContent = `录制效率参考 ${r.start} 至 ${r.end} · 每 15 秒更新申请`
        render()
      })
      .catch(() => {
        note.textContent = '暂未获取效率统计。'
      })
  }
  if (preferredTask) {
    const pref = el.querySelector('[data-preferred]')
    const t = (await api('/field/resources')).tasks[preferredTask]
    pref.textContent = !t
      ? '所选任务不存在，请重新选择。'
      : t.capped || t.missing
        ? '该任务已满或数据缺失，请重新选择。'
        : `待分配任务 · ${t.name} ${t.title} · 剩余 ${hour(t.remainingMs / 3600000)}`
    pref.hidden = false
  }
  const timer = setInterval(async () => {
    if (!target.isConnected) {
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
      const fresh = await fetchDay(day)
      if (
        target.isConnected &&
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
  ${r.pending ? '<div class="review-note">有效数据尚未审核完，待筛记录通过后，试算薪资可能上浮。最终金额以核对结果为准。</div>' : ''}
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
    <div class="toolbar">${r.canEdit ? '<a href="#schedules?history">查询排班表 →</a><a href="#schedules">调整班次 →</a>' : ''}${finance ? '<a href="#ledger">本地工资台账 →</a>' : ''}</div></header>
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
    ${personal && pending.length ? `<div class="review-note">${pending.length} 个计薪日仍有有效数据待审核。当前为试算薪资，审核通过后金额可能上浮。</div>` : ''}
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
