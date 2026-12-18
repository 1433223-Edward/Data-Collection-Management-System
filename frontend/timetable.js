import { esc, today } from './ui.js'

const paths = {
  早班: 'M2 18h20M5 21h14M6 18a6 6 0 1 1 12 0M12 3v4M4 8l2 2M20 8l-2 2M2 13l2 1M22 13l-2 1',
  中班: 'M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5 19 19M19 5l-1.5 1.5M6.5 17.5 5 19',
  晚班: 'M10 3a9 9 0 1 0 11 11A8 8 0 0 1 10 3ZM17 3v5M14.5 5.5h5',
  其他: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2',
  prev: 'M15 6l-6 6 6 6',
  next: 'M9 6l6 6-6 6',
  date: 'M5 5h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2M3 10h18M8 3v4M16 3v4M8 14h1M12 14h1M8 17h1',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6',
  refresh: 'M20 10a8 8 0 1 0-2 8M20 4v6h-6',
  plus: 'M12 5v14M5 12h14',
}
export const symbol = (key) =>
  `<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[key]}"/></svg>`
export const standard = { 早班: '08:30-12:30', 中班: '12:30-17:30', 晚班: '17:30-22:30' }
const bands = [...Object.keys(standard), '其他']
const pad = (n) => String(n).padStart(2, '0')
const clock = (n) => pad(Math.floor(n / 60)) + ':' + pad(n % 60)
const span = (i) => clock(i.start) + '-' + clock(i.end)
const label = (day) => '周' + '日一二三四五六'[new Date(day).getUTCDay()]
const md = (d) => +d.slice(5, 7) + '月' + +d.slice(8) + '日'
const tone = (kind) => 'tt-band-' + bands.indexOf(kind)
const title = (kind) => standard[kind] || '非标准时段'
export const shiftBand = (slot) => {
  if (standard[slot.shift]) return slot.shift
  if (slot.shift === '原班') return '其他'
  const range = slot.planned || slot.period || (slot.start != null && span(slot))
  if (!range) return '其他'
  const [start, end] = range.split('-')
  return (
    Object.keys(standard).find((k) => start >= standard[k].slice(0, 5) && end <= standard[k].slice(6)) ||
    '其他'
  )
}
export function rangeTitle(week) {
  const a = week[0].day,
    b = week[6].day
  return (
    a.slice(0, 4) +
    '年' +
    md(a) +
    ' – ' +
    (a.slice(0, 4) !== b.slice(0, 4) ? b.slice(0, 4) + '年' : '') +
    (a.slice(0, 7) === b.slice(0, 7) ? +b.slice(8) + '日' : md(b))
  )
}
function axis(kind) {
  return `<div class="tt-axis ${tone(kind)}"><div>${symbol(kind)}<b>${kind}</b></div><small>${title(kind).replace('-', '–')}</small></div>`
}
export const slotMode = (slot) => (slot.mode === '培训' ? '同机培训' : '正常采集')
export const slotResources = (slot) =>
  [slot.device_name || '设备号待补', slot.task_name, slot.task_title].filter(Boolean).join(' · ')
export function slotCard(s) {
  const hours = (s.planned || s.period || '')
    .normalize('NFKC')
    .replace(/\s/g, '')
    .replace(/[–—]/g, '-')
    .replace(/^8:/, '08:')
  const legacy = s.shift === '原班'
  const kind = legacy ? { '08:30-15:30': '早班', '15:30-22:30': '晚班' }[hours] || '其他' : shiftBand(s)
  const tag =
    legacy && hours ? (kind === '其他' ? '自定义时段' : kind) : s.shift || (kind === '其他' ? '' : kind)
  const task = s.action === '排除' ? '' : slotResources(s)
  const plan = s.planned || (s.action === '整班' && standard[s.shift]) || ''
  const presence = s.period || (s.minutes && s.minutes + ' 分钟')
  return `<div class="tt-slot ${tone(s.action === '临时班' ? '其他' : kind)} ${s.action === '排除' ? 'excluded' : ''}"><b>${esc([tag, s.action !== '整班' || !tag ? s.action : '', plan].filter(Boolean).join(' · '))}</b>${task ? `<span><strong class="tt-purpose ${s.mode === '培训' ? 'training' : ''}">${slotMode(s)}</strong> ${esc(task)}</span>` : ''}${presence ? `<small>到场 ${esc(presence)}</small>` : ''}</div>`
}

// The worker's seven-day window contains only their own applications and shifts.
export function requestGrid(result, selected, chosen, minute) {
  const days = result.week.map((d, i) => ({
    ...d,
    slots:
      result.fieldShifts.find((p) => p.day === d.day)?.slots.filter((s) => s.action !== '排除') || [],
    requests: result.slots.filter((s) => s.day === d.day),
    active: i === selected ? 'tt-current' : '',
  }))
  const head = days
    .map(
      ({ day, active }, i) =>
        `<button type="button" class="tt-date ${active} ${i === 0 ? 'tt-now' : ''}" data-apply-day="${i}" aria-pressed="${i === selected}" aria-label="${md(day)} ${label(day)}"><span>${i === 0 ? '今天' : label(day)}</span><b>${+day.slice(8)}</b></button>`,
    )
    .join('')
  const kinds = bands.filter(
    (kind) =>
      kind !== '其他' ||
      days.some((d) => [...d.slots, ...d.requests].some((s) => shiftBand(s) === kind)) ||
      chosen.some((s) => shiftBand(s) === kind),
  )
  return (
    `<div class="tt-line tt-head"><span class="tt-corner">班次</span>${head}</div>` +
    kinds
      .map(
        (kind) =>
          `<div class="tt-line ${tone(kind)}">${axis(kind)}${days
            .map((d, i) => {
              const match = (s) => shiftBand(s) === kind
              const shifts = d.slots.filter(match)
              const s = shifts[0]
              const training = shifts.some((slot) => slot.mode === '培训')
              const mixed = training && shifts.some((slot) => slot.mode !== '培训')
              const template = d.templates.findIndex((t) => t.kind === kind)
              const selectable =
                template >= 0 && !d.closed && (d.day !== today() || d.templates[template].start > minute)
              const saved = d.requests.some(match)
              const picked = i === selected ? chosen.some(match) : saved
              const current = d.templates[template]
              const canToggle =
                selectable &&
                (!picked ||
                  (i === selected &&
                    chosen.some((t) => t.start === current.start && t.end === current.end)))
              const text = training
                ? mixed
                  ? '训采'
                  : '培训'
                : s
                  ? s.action === '整班'
                    ? '已排'
                    : s.action === '临时班'
                      ? '临时'
                      : '待核'
                  : d.closed
                    ? '–'
                    : picked
                      ? saved
                        ? '申请'
                        : '已选'
                      : selectable
                        ? '＋'
                        : '–'
              const detail = shifts
                .map((slot) =>
                  [slotMode(slot), slot.planned || slot.period, slotResources(slot)]
                    .filter(Boolean)
                    .join(' · '),
                )
                .join('，')
              return `<div class="tt-box ${d.active}"><button type="button" data-request-day="${i}" data-add-slot="${canToggle ? template : -1}" class="tt-cell ${training ? 'booked training' : s ? 'booked' : picked && !d.closed ? (saved ? 'requested' : 'draft') : selectable ? 'free' : ''}" title="${esc(detail)}" aria-label="${md(d.day)} ${kind} ${esc(detail || (text === '＋' ? '选择' : text))}">${text}</button></div>`
            })
            .join('')}</div>`,
      )
      .join('')
  )
}
