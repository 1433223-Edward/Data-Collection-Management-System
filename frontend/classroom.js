import { api, esc, modal, today, toast } from './ui.js'
import { standard } from './timetable.js'

const normal = (v) =>
  String(v || '')
    .normalize('NFKC')
    .toLowerCase()
    .replace(/\s/g, '')
const clock = (n) => String(Math.floor(n / 60)).padStart(2, '0') + ':' + String(n % 60).padStart(2, '0')
function minutes(text) {
  const [h, m] = text.split(':')
  return Number(h) * 60 + Number(m)
}
function interval(text) {
  const [a, b] = normal(text).split(/[-–]/).map(minutes)
  return a < b ? [a, b] : null
}
function windows(slot) {
  if (slot.action === '排除') return []
  const spans = [slot.planned, slot.period].map(interval).filter(Boolean)
  if (!spans.length && slot.action === '整班' && standard[slot.shift])
    return [interval(standard[slot.shift])]
  return spans
}

function participant(person, a, b, group) {
  if (!person.editable) return { blocked: '只读 · 请核对在岗或工资锁定状态' }
  if (!(a < b)) return { blocked: '请先选择有效时间' }
  const existing = person.slots.find((s) => {
    const span = interval(s.planned || s.period)
    return (
      !s.device_id &&
      !s.task_id &&
      ['整班', '临时班'].includes(s.action) &&
      (s.training_group || '') === group &&
      (group || s.mode !== '培训') &&
      span?.[0] === a &&
      span[1] === b
    )
  })
  if (group && !existing) return { blocked: '原培训记录有变动，请刷新' }
  for (const s of person.slots) {
    if (s === existing) continue
    const overlap = windows(s).find(([x, y]) => x < b && y > a)
    if (overlap)
      return { blocked: `已有${s.mode === '培训' ? '培训' : '排班'} ${overlap.map(clock).join('–')}` }
  }
  if (!existing && person.slots.length >= 8) return { blocked: '当日已满 8 段' }
  if (!existing && person.slots.some((s) => s.minutes)) return { blocked: '请先补全到场时段' }
  return { existing }
}

function deviceChoices(data, devices, unavailable, a, b) {
  const station = (id) => normal(devices[id]?.station || devices[id]?.name || id)
  const occupied = new Map()
  const overlaps = ([x, y]) => x < b && y > a
  for (const p of data.people) {
    for (const s of p.slots) {
      if (!s.device_id || !windows(s).some(overlaps)) continue
      const key = station(s.device_id)
      if (!occupied.has(key) || s.mode !== '培训') occupied.set(key, s.mode === '培训' ? '培训' : '采集')
    }
  }
  return Object.values(devices)
    .sort((x, y) => x.name.localeCompare(y.name, 'zh', { numeric: true }))
    .map((d) => {
      const status = occupied.get(station(d.id))
      const blocked =
        d.activeUntil < data.day || d.activeFrom > data.day
          ? '不在用'
          : d.fault || d.status === '故障'
            ? '故障'
            : d.status === '备用'
              ? '备用'
              : unavailable[d.id]?.some(overlaps)
                ? '停机 / 维护'
                : status === '采集'
                  ? '采集占用'
                  : ''
      const state = blocked || (status === '培训' ? '培训中，可加入' : '可用')
      const option = new Option(d.name + ' · ' + state, d.id)
      option.disabled = !!blocked
      return option
    })
}

export async function classroom(data, reload, spec = {}) {
  const { day, people } = data
  if (!data.canEdit || data.stopped || day === '2026-12-04') return toast('当天不可安排培训')
  const group = spec.group || ''
  const past = day < today()
  const members = people.filter((p) =>
    group ? p.slots.some((s) => s.training_group === group) : p.group === 'active',
  )
  let from = spec.start ?? 1050,
    to = spec.end ?? Math.min(from + 90, 1439)
  if (group) {
    const times = members.map((p) => {
      const s = p.slots.find((s) => s.training_group === group)
      return interval(s.planned || s.period)
    })
    if (!times.length || !times.every((t) => t && t[0] === times[0][0] && t[1] === times[0][1]))
      return toast('培训组已变化，请刷新后核对')
    ;[from, to] = times[0]
  }
  const { devices, unavailable = {} } = await api('/field/resources?day=' + day)
  const locked = group ? 'disabled' : ''
  const title = group ? '补录培训设备号' : spec.device ? '添加同机学员' : '安排同机培训'
  const box = modal(
    title,
    `
    <form class="classroom">
      <div class="classroom-intro"><b>${esc(day)}</b><span>共用 1 台设备</span></div>
      <div class="classroom-when">
        <label>开始时间<input name="start" type="time" value="${clock(from)}" required ${locked}></label>
        <label>结束时间<input name="end" type="time" value="${clock(to)}" required ${locked}></label>
        <label>培训设备<select required name="device_id"></select></label>
      </div>
      <small data-training-note></small>
      <div class="classroom-heading"><b>${group ? '本组学员' : '选择在岗学员'}</b><strong data-training-count aria-live="polite"></strong></div>
      ${group ? '' : '<input type="search" data-trainee-search aria-label="搜索学员" placeholder="搜索姓名或账号" autocomplete="off">'}
      <div class="classroom-list">
        ${members
          .map(
            (p) => `<label class="classroom-person">
          <input type="checkbox" name="participants" value="${esc(p.account)}" ${group ? 'checked disabled' : ''}>
          <span><b>${esc(p.name)}</b><small>${esc(p.account)}</small></span>
          <em></em>
        </label>`,
          )
          .join('')}
        <small data-no-results hidden>没有匹配的在岗学员</small>
      </div>
      <div class="classroom-footer">
        <div role="alert" hidden></div>
        <div class="classroom-buttons">
          <button type="button" data-classroom-cancel>取消</button>
          <button class="primary" data-save-training disabled>${group ? '整组补录设备号' : spec.device ? '添加学员' : '确认培训安排'}</button>
        </div>
      </div>
    </form>`,
  )
  box.closest('dialog').classList.add('classroom-dialog')
  const form = box.querySelector('form')
  const { start, end, device_id: device } = form.elements
  const save = form.querySelector('[data-save-training]')
  const search = form.querySelector('[data-trainee-search]')
  const note = form.querySelector('[data-training-note]')
  const error = form.querySelector('[role=alert]')
  const rows = Array.from(form.querySelectorAll('.classroom-person'), (el, i) => ({
    el,
    person: members[i],
    check: el.querySelector('input'),
    status: el.querySelector('em'),
    text: normal(members[i].name + ' ' + members[i].account),
  }))
  let saving = false
  const selected = () => rows.filter((row) => row.check.checked)
  function filter() {
    const q = normal(search?.value)
    for (const row of rows) row.el.hidden = !row.text.includes(q)
    form.querySelector('[data-no-results]').hidden = rows.some((row) => !row.el.hidden)
    form.querySelector('.classroom-list').scrollTop = 0
  }
  function update() {
    error.hidden = true
    const chosen = selected()
    const changes = chosen.filter((r) => r.existing).length
    const pending = device.querySelector('[value="pending"]')
    if (pending) {
      pending.disabled = !changes || chosen.length !== changes
      if (pending.disabled && pending.selected) device.value = ''
    }
    form.querySelector('[data-training-count]').textContent = `已选 ${chosen.length} 人`
    const valid = minutes(start.value) < minutes(end.value)
    note.textContent = !valid
      ? '结束时间须晚于开始时间。'
      : group
        ? '仅补录设备号，整组人员、时间及原班型保持不变。'
        : changes
          ? `${changes} 人将原班改为培训，保留班型和到场记录。` +
            (changes < chosen.length ? '其余学员新增临时班。' : past ? '可选择设备号待补。' : '')
          : '新增临时班，无采集任务。' +
            (past ? '勾选同一时段的无设备记录可改为培训，设备号可待补。' : '设备仅限培训学员共用。')
    save.disabled = saving || !valid || !device.value || !chosen.length || chosen.some((r) => r.blocked)
  }
  function refresh(preselect = device.value) {
    const a = minutes(start.value),
      b = minutes(end.value)
    const opts = deviceChoices(data, devices, unavailable, a, b)
    device.replaceChildren(new Option('请选择设备号', ''), ...opts)
    if (past && !group) device.add(new Option('设备号待补 · 仅限已有同段记录', 'pending'))
    device.value = [...device.options].some((o) => o.value === preselect && !o.disabled) ? preselect : ''
    let removed = 0
    for (const r of rows) {
      const { blocked, existing } = participant(r.person, a, b, group)
      r.blocked = blocked
      r.existing = existing
      r.check.disabled = !!group || !!blocked
      if (blocked && !group && r.check.checked) {
        r.check.checked = false
        removed++
      }
      r.el.classList.toggle('is-blocked', !!blocked)
      r.status.textContent =
        blocked || (group ? '设备号待补' : existing ? existing.action + ' · 改为培训' : '可安排')
    }
    update()
    if (removed) {
      error.textContent = `时间已变更，已移除 ${removed} 位时段冲突的学员。`
      error.hidden = false
    }
  }
  form.querySelector('[data-classroom-cancel]').onclick = () => box.close()
  if (search) search.oninput = filter
  start.oninput = end.oninput = () => refresh()
  device.onchange = update
  for (const row of rows) row.check.onchange = update
  filter()
  refresh(spec.device || '')
  form.onsubmit = async (e) => {
    e.preventDefault()
    if (saving || save.disabled) return
    saving = true
    form.inert = save.disabled = true
    error.hidden = true
    const participants = selected().map(({ person: { account, rev } }) => ({ account, rev }))
    try {
      await api('/field/training', {
        day,
        planned: start.value + '-' + end.value,
        device_id: device.value === 'pending' ? '' : device.value,
        group,
        participants,
      })
    } catch (err) {
      saving = form.inert = save.disabled = false
      error.textContent = err.message
      error.hidden = false
      return
    }
    box.close()
    await reload()
    toast(group ? '已补录整组培训设备号' : `已保存 ${participants.length} 人的培训安排`)
  }
}
