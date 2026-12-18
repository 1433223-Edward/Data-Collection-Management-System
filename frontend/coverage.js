import { esc, modal, today, toast } from './ui.js'
import { symbol, slotCard } from './timetable.js'

const clock = (m) => [Math.floor(m / 60), m % 60].map((v) => String(v).padStart(2, '0')).join(':')
const range = (s) => clock(s.start) + '–' + clock(s.end)
const overlaps = (a, b) => a.start < b.end && a.end > b.start
const weekLabel = (d) => '周' + '日一二三四五六'[new Date(d).getUTCDay()]
export const selectedDay = (data) => data.week.find((d) => d.day === data.day)
const dayTitle = (d) => +d.slice(5, 7) + '月' + +d.slice(8) + '日 ' + weekLabel(d)
const rangeAttr = (s) => `data-start="${s.start}" data-end="${s.end}"`
const precise = (n) => Number(n.toFixed(4)) + '%'
const countRange = (values) =>
  Math.min(...values) === Math.max(...values)
    ? Math.min(...values)
    : Math.min(...values) + '–' + Math.max(...values)
const used = (s) => s.used ?? s.count
const units = (spans, compact = false) => {
  const occupied = countRange(spans.map(used)),
    capacity = countRange(spans.map((s) => s.capacity))
  if (compact) return occupied + '/' + capacity
  return spans.some((s) => s.trainees)
    ? '占 ' + occupied + ' / ' + capacity + ' 台'
    : occupied + '人 / ' + capacity + '台'
}
function status(s) {
  if (s.conflict || used(s) > s.capacity) return 'over'
  if (!s.capacity) return 'off'
  return used(s) === s.capacity ? 'full' : used(s) ? 'gap' : 'open'
}
function message(s) {
  if (s.conflict) return '设备冲突'
  const free = s.capacity - used(s)
  if (free < 0) return '超 ' + -free + (s.trainees ? ' 台' : ' 人')
  if (!s.capacity) return '无可用设备'
  if (!free) return s.trainees ? '设备已满' : '满员'
  return s.trainees ? '余 ' + free + ' 台' : '缺 ' + free + ' 人'
}
const more = (s) =>
  [
    range(s) + '　' + units([s]),
    message(s),
    s.trainees && `在场 ${s.count} 人，培训 ${s.trainees} 人占 ${s.trainingStations} 台`,
    s.pendingTraining && `${s.pendingTraining} 台设备号待补`,
  ]
    .filter(Boolean)
    .join(' · ')
const head = (d, selected) =>
  `<button class="tt-date ${d.day === today() ? 'tt-now' : ''}" data-select-day="${d.day}" aria-label="${dayTitle(d.day)}" aria-pressed="${selected}"><span>${d.day === today() ? '今天' : weekLabel(d.day)}</span><b>${+d.day.slice(8)}</b></button>`

function cell(d, band, matching) {
  const { bars, spans } = d.coverage
  const parts = spans.filter((s) => overlaps(s, band))
  const hits = bars.filter((s) => overlaps(s, band))
  const names = new Set(hits.map((b) => b.account))
  const trainees = new Set(hits.filter((b) => b.training).map((b) => b.account)).size
  const highlight = matching.some((p) => names.has(p.account))
  const waiting = d.entries.filter(
    (p) =>
      !p.slots.some((s) => ['整班', '临时班'].includes(s.action)) &&
      p.intents.some((i) => overlaps(i, band)),
  ).length
  const states = new Set(parts.map(status))
  const state = states.has('over')
    ? 'over'
    : states.size === 1
      ? status(parts[0])
      : states.has('gap') || states.has('open')
        ? 'gap'
        : 'off'
  const info = parts.map(more).join('\n')
  const desc =
    dayTitle(d.day) + ' ' + band.name + ' ' + info + (waiting ? ' · ' + waiting + ' 人待排' : '')
  const total = units(parts)
  const compact = units(parts, true)
  const short =
    compact.length <= 3
      ? compact
      : { over: '冲突', gap: '缺人', open: '空班', off: '停机', full: '满员' }[state]
  return `<button class="cap-cell cap-${state} ${names.size ? 'filled' : ''} ${highlight ? 'matched' : ''}" data-cell="${d.day}" data-kind="${band.name}" ${rangeAttr(band)} aria-label="${desc}" title="${desc}" style="flex-grow:${band.end - band.start}">
    <span class="cap-meta"><b>${band.name}</b>${trainees ? `<span class="cap-training">培训${trainees}<span>人</span></span>` : ''}${waiting ? `<em>${waiting} 待排</em>` : ''}</span>
    <strong>${total}${trainees ? '' : '<span class="cap-device-word">设备</span>'}</strong><span class="cap-short">${short}</span>
    <span class="cap-meter">${parts.map((s) => `<i class="cap-${status(s)}" style="flex:${s.end - s.start}"></i>`).join('')}</span>
  </button>`
}
export function weekGrid(data, accept, filtering) {
  const members = new Map(data.people.map((p) => [p.account, p]))
  const days = data.week
    .map((d) => {
      const selected = d.day === data.day
      const matching = filtering
        ? d.entries.filter((e) => accept({ ...members.get(e.account), ...e }))
        : []
      const label = d.coverage.trial ? '试运行' : d.stopped ? '停产' : ''
      return `<div class="cap-day ${selected ? 'chosen' : ''}">${head(d, selected)}
     <div class="cap-bands">${label ? `<button class="cap-closed" data-select-day="${d.day}">${label}</button>` : d.coverage.bands.map((b) => cell(d, b, matching)).join('')}</div>
     ${d.coverage.unknown.length ? `<button class="cap-unknown" data-select-day="${d.day}">${d.coverage.unknown.length} 待核</button>` : ''}</div>`
    })
    .join('')
  return `<div class="cap-week">${days}</div>`
}

function stripe(label, html, cls = '') {
  return `<div class="cv-row ${cls}"><div class="cv-label">${label}</div><div class="cv-track">${html}</div></div>`
}

function trainingSummary(bars, byId, editable) {
  const groups = new Map()
  for (const bar of bars) {
    if (!bar.training) continue
    const person = byId.get(bar.account)
    const slot = person.slots[bar.index]
    const identity = slot.device_id
      ? ['device', slot.device_id]
      : slot.training_group
        ? ['pending', slot.training_group]
        : ['single', bar.account, bar.index]
    const key = JSON.stringify([...identity, bar.start, bar.end])
    if (!groups.has(key)) groups.set(key, { bar, slot, members: new Map() })
    groups.get(key).members.set(person.account, person.name)
  }
  return Array.from(groups.values())
    .sort((a, b) => a.bar.start - b.bar.start || a.bar.end - b.bar.end)
    .map(({ bar, slot, members }) => {
      const { device_id, device_name, training_group } = slot
      const device = device_id ? device_name || device_id : '设备号待补'
      const people = [...members.values()].join('、')
      const usage = members.size > 1 ? `${members.size} 人共用 1 台` : '占用 1 台'
      let action = ''
      if (editable) {
        if (device_id)
          action = `<button data-join-training="${esc(device_id)}" ${rangeAttr(bar)}>添加学员</button>`
        else if (training_group)
          action = `<button data-bind-training="${esc(training_group)}">补设备号</button>`
        else action = `<button data-bar="${esc(bar.account)}">调整培训</button>`
      }
      return `<div class="cv-training-group">
        <div class="cv-training-time"><strong>同机培训</strong><b>${range(bar)}</b></div>
        <div class="cv-training-members"><b>${esc(people)}</b><span>${usage} · ${esc(device)}${bar.conflict ? ' · 设备冲突' : ''}</span></div>
        ${action}
      </div>`
    })
    .join('')
}

export function timeline(data, accept, filtering) {
  const d = selectedDay(data)
  const { bars, spans, unknown, bands, trial } = d.coverage
  if (trial) return '<p class="cv-empty">试运行日，保留原始记录，不统计排班与空缺。</p>'
  if (d.stopped && !bars.length) return '<p class="cv-empty">当天停产，不安排采集。</p>'
  const start = spans[0].start,
    end = spans.at(-1).end
  const x = (t) => precise((100 * (t - start)) / (end - start))
  const pos = (s) => `left:${x(s.start)};width:${x(s.end - s.start + start)}`
  const byId = new Map(data.people.map((p) => [p.account, p]))
  const groups = trainingSummary(bars, byId, data.canEdit && !d.stopped)
  const slices = new Map()
  for (const bar of bars.slice().sort((a, b) => a.start - b.start || a.end - b.end)) {
    if (!slices.has(bar.account)) slices.set(bar.account, [])
    slices.get(bar.account).push(bar)
  }
  const majors = bands.slice(1).map((b) => b.start)
  const ticks = [start]
  for (let t = 510; t < end; t += 60) if (t - start >= 45 && end - t >= 45) ticks.push(t)
  ticks.push(end)
  const markers = ticks
    .map((t) => `<i style="left:${x(t)}" class="${majors.includes(t) ? 'cv-break' : ''}"></i>`)
    .join('')
  const labels = ticks
    .map(
      (t, i) =>
        `<span style="left:${x(t)}" class="${i === 0 ? 'first' : i === ticks.length - 1 ? 'last' : majors.includes(t) ? 'major' : ''}">${clock(t)}</span>`,
    )
    .join('')
  const windows = bands
    .map(
      (b) =>
        `<button data-window ${rangeAttr(b)} style="${pos(b)}" class="cv-band cv-${b.name}">${symbol(b.name)} ${b.name} <span>${range(b)}</span></button>`,
    )
    .join('')
  const gaps = spans
    .map(
      (s) =>
        `<button data-window ${rangeAttr(s)} title="${more(s)}" aria-label="${more(s)}" style="${pos(s)}" class="cv-cap cap-${status(s)}"><span>${s.end - s.start >= 135 ? units([s]) : s.end - s.start >= 60 ? units([s], true) : ''}</span><b>${units([s], true)}</b></button>`,
    )
    .join('')
  const order = Array.from(slices)
  if (filtering) order.sort(([a], [b]) => Number(accept(byId.get(b))) - Number(accept(byId.get(a))))
  const lines = order
    .map(([account, slots]) => {
      const p = byId.get(account)
      const name = `<button data-bar="${esc(account)}" title="${esc(p.name)}">${esc(p.name)}</button>`
      const items = slots
        .map((bar) => {
          const s = p.slots[bar.index]
          const band = bands.find((b) => b.start === bar.start && b.end === bar.end)
          const color = bar.training ? '培训' : band && s.action !== '临时班' ? band.name : '灵活'
          const info = [
            p.name,
            range(bar),
            bar.training && '同机培训',
            s.action,
            s.device_name || s.device_id || (bar.training && '设备号待补'),
            s.task_name,
            s.task_title,
            bar.conflict && '设备冲突',
          ]
            .filter(Boolean)
            .join(' · ')
          return `<button data-bar="${esc(account)}" class="cv-bar cv-${color} ${bar.conflict ? 'cv-alert' : ''}" style="${pos(bar)}" title="${esc(info)}" aria-label="${esc(info)}"><span>${bar.end - bar.start >= 100 ? range(bar) : ''}</span></button>`
        })
        .join('')
      return stripe(name, markers + items, filtering && !accept(p) ? 'cv-faded' : '')
    })
    .join('')
  const missing = unknown.length
    ? `<div class="cv-note">缺少具体时段，未计入人数，空缺需核对　${[...new Set(unknown.map((u) => u.account))].map((k) => `<button class="field-link" data-bar="${esc(k)}">${esc(byId.get(k).name)}</button>`).join(' ')}</div>`
    : ''
  const strips = spans
    .map(
      (s) =>
        `<button data-window ${rangeAttr(s)} class="cv-pill cap-${status(s)}"><b>${range(s)}</b> ${message(s)}</button>`,
    )
    .join('')
  const legend = [...bands.map((b) => b.name), '灵活']
  if (groups) legend.push('培训')
  return `<div class="cv-legend">${legend.map((name) => `<span class="cv-${name}">${name === '灵活' ? '非标准 / 临时' : name}</span>`).join('')}<small>按计划时间统计，缺计划时参考到场时段</small><button type="button" data-zoom aria-pressed="false">放大时间轴</button></div>
    ${groups}
    <div class="cv-scroll" tabindex="0" aria-label="当日排班时间轴"><div class="cv-chart">
    ${stripe('班次', windows, 'cv-band-line')}
    ${stripe('时间', labels, 'cv-ticks')}
    ${stripe(groups ? '占用 / 可用' : '人 / 台', gaps, 'cv-overview')}
    ${lines}</div></div>
    ${!lines ? '<small class="cv-caption">当前没有可定位的班次。</small>' : ''}
    ${missing}
    <div class="cv-actions">${strips}</div>`
}

// Use the same time interval for the availability prompt, the proposed shift and the save.
export function inspectCell(data, window, people, summary, edit, train) {
  const { coverage: cv } = selectedDay(data)
  const hits = cv.bars.filter((b) => overlaps(b, window))
  const standard = cv.bands.find((b) => b.start === window.start && b.end === window.end)
  const pieces = cv.spans
    .filter((s) => overlaps(s, window))
    .map((s) => ({ ...s, start: Math.max(s.start, window.start), end: Math.min(s.end, window.end) }))
  const assigned = data.people.filter((p) => hits.some((b) => b.account === p.account))
  const other = people.filter((p) => !assigned.includes(p))
  const pending = other.filter((p) => p.intents.some((i) => overlaps(i, window)))
  const candidates = other.filter((p) => p.editable && !pending.includes(p))
  const canAdd = data.canEdit && !data.stopped && !cv.trial
  const hasRoom = pieces.every((s) => used(s) < s.capacity)
  const training = hits.filter((b) => b.training)
  const traineeCount = new Set(training.map((b) => b.account)).size
  const canTrain = canAdd && train && (hasRoom || traineeCount)
  const all = [...assigned, ...pending, ...candidates]
  const label = standard?.name || '自定义时段'
  const box = modal(
    `${dayTitle(data.day)} · ${label}`,
    `<div class="stack tt-inspect">
  <header class="tt-focus tt-band-3"><b>${symbol(standard?.name || '其他')} ${range(window)}</b><strong>${units(pieces)}</strong></header>
  <div class="cv-actions">${pieces.map((s, i) => `<button class="cv-pill cap-${status(s)}" data-section-time="${i}" ${pieces.length === 1 ? 'disabled' : ''}>${range(s)} · ${message(s)}</button>`).join('')}</div>
  ${cv.unknown.length ? '<small>有班次缺少起止时间，安排前请核对。</small>' : ''}
  ${canAdd && !hasRoom ? '<small>所选时间有设备已满或不可用的区间。可点上方空缺时段补班。</small>' : ''}
  ${
    canTrain || traineeCount
      ? `<div class="cv-training-tools">
    <span>${traineeCount ? `本时段有 ${traineeCount} 名学员，同机培训共用工位。` : '多人同机培训可共用一个工位。'}</span>
    ${canTrain ? `<button data-train>${traineeCount ? '加入同机培训' : '安排培训'}</button>` : ''}
  </div>`
      : ''
  }
  <div data-existing></div>
  ${canAdd && hasRoom ? '<input type="search" aria-label="搜索可排班的姓名或账号" placeholder="搜索可排班的姓名或账号"><div data-candidates></div>' : ''}
  </div>`,
  )
  const row = (p, existing) => {
    const actual = hits.filter((b) => b.account === p.account)
    const details = actual
      .map(
        (b) =>
          slotCard(p.slots[b.index]) +
          (b.conflict ? '<small class="cv-danger">设备停机或占用冲突，请调整。</small>' : ''),
      )
      .join('')
    const request = p.intents.some((i) => overlaps(i, window))
    const digest = p.intents.length ? '申请 ' + p.intents.map(range).join('、') : '未申请'
    return `<div class="tt-choice"><div><strong>${esc(p.name)}</strong> ${summary(p)}
    ${existing ? details : `<small>${digest}${p.slots.length ? ' · 当天另有记录' : ''}</small>`}</div>
    ${p.editable && (existing || (canAdd && hasRoom)) ? `<button data-pick="${all.indexOf(p)}" class="${existing ? '' : 'primary'}">${existing ? '调整' : request ? '采纳申请' : '排班'}</button>` : ''}</div>`
  }
  const group = (name, items, existing = false) =>
    items.length ? `<h3>${name}</h3>${items.map((p) => row(p, existing)).join('')}` : ''
  box.querySelector('[data-existing]').innerHTML =
    group('当前班次', assigned, true) + group('申请此时段', pending) ||
    '<p class="tt-empty">这段时间还没有安排。</p>'
  if (canAdd && hasRoom) {
    const search = box.querySelector('input')
    const show = () => {
      const rows = candidates.filter((p) =>
        (p.name + p.account).toLowerCase().includes(search.value.trim().toLowerCase()),
      )
      box.querySelector('[data-candidates]').innerHTML =
        group('其他人员', rows) || '<small>当前名单范围内没有其他可排人员。</small>'
    }
    search.oninput = show
    show()
  }
  box.onclick = (e) => {
    const btn = e.target.closest('button')
    if (!btn) return
    if (btn.dataset.sectionTime != null) {
      box.close()
      return inspectCell(data, pieces[btn.dataset.sectionTime], people, summary, edit, train)
    }
    if (btn.hasAttribute('data-train') && canTrain) {
      box.close()
      return train({ start: window.start, end: window.end })
    }
    if (btn.dataset.pick == null) return
    const p = all[btn.dataset.pick]
    const request = p.intents.find((i) => overlaps(i, window))
    const start = request ? Math.max(window.start, request.start) : window.start
    const end = request ? Math.min(window.end, request.end) : window.end
    const full = cv.bands.find((b) => b.start === start && b.end === end)
    const preset = assigned.includes(p)
      ? null
      : {
          shift: full?.name || '',
          action: full ? '整班' : '临时班',
          planned: clock(start) + '-' + clock(end),
        }
    box.close()
    edit(p, preset)
  }
}

export function pickRange(data, open) {
  const cv = selectedDay(data).coverage
  const vacancy = cv.spans.find((s) => s.capacity > used(s))
  const hint = vacancy || cv.bands[0]
  const box = modal(
    dayTitle(data.day) + ' · 添加班次',
    `<div class="stack">
    <h3>标准班次</h3><div class="tt-choose">${cv.bands.map((b, i) => `<button data-standard="${i}">${symbol(b.name)} <b>${b.name}</b>${range(b)}</button>`).join('')}</div>
    <form class="stack"><h3>自定义时段</h3>
      <div class="cv-time"><label>开始时间<input type="time" required name="start" min="08:30" max="22:29" value="${clock(hint.start)}"></label>
      <label>结束时间<input type="time" required name="end" min="08:31" max="22:30" value="${clock(hint.end)}"></label></div>
      <small>可以跨越标准班次，按实际起止时间检查设备和空缺。</small>
      <button class="primary">选择人员与设备</button>
    </form></div>`,
  )
  box.querySelectorAll('[data-standard]').forEach(
    (b) =>
      (b.onclick = () => {
        box.close()
        open(cv.bands[b.dataset.standard])
      }),
  )
  box.querySelector('form').onsubmit = (e) => {
    e.preventDefault()
    const parse = (t) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5))
    const start = parse(e.target.elements.start.value),
      end = parse(e.target.elements.end.value)
    if (end <= start) return toast('结束时间须晚于开始时间')
    box.close()
    open({ start, end })
  }
}
