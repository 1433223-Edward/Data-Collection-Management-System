import { api, esc, modal, toast, can, user } from './ui.js'
import { showNewcomers } from './newcomers.js'
import { roles } from './accounts.js'
import { slotCard } from './timetable.js'

const groups = {
  active: '在岗采集员',
  left: '已退出',
  management: '管理人员',
  other: '其他身份',
  all: '全部成员',
}
const hours = (v) => (v == null ? '—' : v.toFixed(2) + ' h')
const percent = (v) => (v == null ? '—' : (v * 100).toFixed(1) + '%')
const width = (v) => Math.min(100, Math.max(0, v * 100)) + '%'
const count = (v) => (v == null ? '—' : v.toLocaleString('zh-CN'))
const short = (day) => day?.slice(5) || '—'
const stat = (label, value) => `<div><small>${label}</small><strong>${value}</strong></div>`
const normalize = (s) => s.normalize('NFKC').toLowerCase().replace(/\s/g, '')

function distribution(title, rows) {
  const max = Math.max(...rows.map((r) => r.strict || 0), 0.001)
  const bars = rows.map(
    (r) => `<div class="roster-rank">
  <div><span>${esc(r.name)}${r.id !== r.name ? ` <small>· ${esc(r.id)}</small>` : ''}</span><b>${hours(r.strict)}</b></div>
  <div class="bar"><i style="width:${width(r.strict / max)}"></i></div>
  <small>上传 ${hours(r.uploaded)} · 严格有效率 ${percent(r.rate)}</small></div>`,
  )
  return `<div class="panel stack"><h3>${title} · ${rows.length}</h3>
  ${bars.slice(0, 4).join('') || '<small>这段时间没有采集记录</small>'}
  ${rows.length > 4 ? `<details><summary>其余 ${rows.length - 4} 项</summary>${bars.slice(4).join('')}</details>` : ''}</div>`
}

function review(p) {
  if (!p.uploadedCount) return '<small>所选日期暂无上传记录</small>'
  const parts = [
    ['严格通过', p.passed, 'var(--accent)'],
    ['已筛未严格通过', p.screened - p.passed, 'var(--blue)'],
    ['待筛选', p.pending, 'var(--gold)'],
  ]
  return `<div class="roster-review">${parts.map(([, v, color]) => `<i style="width:${width(v / p.uploadedCount)};background:${color}"></i>`).join('')}</div>
  <div class="toolbar">${parts.map(([k, v, color]) => `<span><i class="roster-dot" style="background:${color}"></i>${k} <b>${count(v)}</b></span>`).join('')}</div>`
}

function duration(minutes) {
  if (minutes == null) return '—'
  const n = Math.round(minutes)
  if (minutes > 0 && !n) return '不足1分'
  return n < 60 ? n + '分' : Math.floor(n / 60) + '小时' + (n % 60 ? (n % 60) + '分' : '')
}
const recorded = (h) => duration(h == null ? null : h * 60)

const money = (value) => (value == null ? '—' : '¥' + Number(value).toFixed(2))
function efficiencyStats(p) {
  const ratios = [
    ['录制效率', p.efficiency, '录制 ÷ 到场'],
    ['严格有效率', p.rate, '严格通过时长 ÷ 录制'],
    ['综合效率', p.strictEfficiency, '严格通过时长 ÷ 到场'],
    ['已筛通过率', p.passRate, '通过条数 ÷ 已筛条数'],
  ]
  return `<section class="panel stack"><header><h3>采集效率</h3><small>已配对 ${p.pairedDays} 天 · 已同步 ${p.daily.filter((d) => d.uploadedCount != null).length} / ${p.daily.length} 天</small></header>
  <div class="dossier-ratios">${ratios.map(([label, value, formula]) => `<div><header>${label}<b>${percent(value)}</b></header><div class="bar"><i style="width:${width(value || 0)}"></i></div><small>${formula}</small></div>`).join('')}</div>
  <small>录制按上传时长计算。录制效率和综合效率只用到场时长完整、云端已同步且没有排除时段的日期。${p.missing ? '部分时长缺失，相关比率暂不计算。' : ''}${p.efficiency > 1 ? '录制超过登记时长，请核对到场记录。' : ''}</small></section>`
}
function salaryStats(s) {
  if (!s)
    return `<div class="field-note" data-salary-access><b>薪资情况</b>　当前身份为${esc(roles[user.role])}，没有工资查看权限，已隐藏时薪和总薪资。</div>`
  return `<section class="dossier-pay" data-salary>
    <div><small>总薪资 · 试算</small><strong>${money(s.total)}</strong></div>
    <div><small>平均时薪</small><strong>${money(s.hourly)}</strong></div>
    <div><b>计薪 ${s.paidDays} 天 · 其中待审 ${s.pendingDays} 天</b><small>${s.unpaidDays ? '另有 ' + s.unpaidDays + ' 天待核，未计入。' : ''}${s.timedDays ? '时薪按 ' + s.timedDays + ' 个已登记时长的计薪日计算，共 ' + duration(s.timedMinutes) + '。' : '缺少可计算时薪的到场记录。'}待审金额可能变化。</small></div>
  </section>`
}
function noteEditor(box, p) {
  const section = box.querySelector('[data-profile-note]')
  if (!section) return
  const edit = section.querySelector('textarea'),
    save = section.querySelector('button'),
    status = section.querySelector('small')
  function display() {
    edit.value = p.note.body
    status.textContent = p.note.stamp
      ? '上次保存 ' + p.note.stamp.slice(0, 16).replace('T', ' ')
      : '仅人员管理端可见'
    save.disabled = true
  }
  display()
  if (!can('manage')) {
    edit.readOnly = true
    save.remove()
    return
  }
  edit.oninput = () => {
    save.disabled = edit.value === p.note.body
    status.textContent = save.disabled
      ? '仅人员管理端可见'
      : '尚未保存 · ' + edit.value.length + ' / 1000'
  }
  save.onclick = async () => {
    edit.readOnly = true
    save.disabled = true
    try {
      p.note = await api('/field/note', {
        account: p.account,
        name: p.name,
        body: edit.value,
        revision: p.note.revision,
      })
      display()
      toast('特殊备注已保存')
    } catch (err) {
      status.textContent = err.message
      save.disabled = false
    } finally {
      edit.readOnly = false
    }
  }
}
export function dossier(p, r, legacy, selectedDay) {
  const max = Math.max(
    1,
    ...p.daily.map((d) => Math.max(d.attendanceMinutes || 0, (d.uploaded || 0) * 60)),
  )
  const bars = (d) =>
    [
      d.attendanceMinutes,
      d.uploaded == null ? null : d.uploaded * 60,
      d.strict == null ? null : d.strict * 60,
    ]
      .map((n) => `<i style="height:${width(n / max)}"></i>`)
      .join('')
  const box = modal(
    p.name + ' · 个人档案',
    `<div class="stack">
    <div class="toolbar"><span class="badge">${esc(r.fieldSite)}</span>${esc(p.role)} · ${esc(p.status)} <small>${esc(p.account)}</small><div class="grow"></div><small>${r.start} 至 ${r.end}</small></div>
    <div class="roster-stats">${stat('登记到场', p.attendanceDays + ' 次')}${stat('累计到场', duration(p.attendanceMinutes))}${stat('录制时长', recorded(p.uploaded))}${stat('严格通过', recorded(p.strict))}</div>
    <div class="toolbar"><b>到勤情况</b><span>排班 ${p.scheduledDays} 天</span><span>有录制 ${p.activeDays ?? '—'} 天</span><span>到场登记率 ${percent(p.scheduledDays ? p.attendanceDays / p.scheduledDays : null)}</span><small>同一天只计 1 次。${p.scheduledDays > p.attendanceDays ? '有 ' + (p.scheduledDays - p.attendanceDays) + ' 天缺到场时长或待核。' : ''}</small></div>
    ${salaryStats(p.salary)}
    ${p.note ? `<section data-profile-note class="dossier-note"><header><h3>特殊备注</h3><small aria-live="polite"></small><button disabled>保存备注</button></header><textarea rows="2" aria-label="特殊备注" maxlength="1000" placeholder="记录排班偏好、需要跟进的事项等，仅人员管理端可见"></textarea></section>` : ''}
    ${efficiencyStats(p)}
    <div class="panel stack"><div class="toolbar"><h3>每日到场与录制</h3><div class="grow"></div><small><i class="roster-dot" style="background:var(--gold)"></i>到场　<i class="roster-dot" style="background:var(--blue)"></i>录制　<i class="roster-dot" style="background:var(--accent)"></i>严格通过</small></div>
    <div class="roster-chart">${p.daily
      .map(
        (
          d,
          i,
        ) => `<button type="button" data-day="${i}" aria-label="${d.day} 到场 ${d.attendanceNote || duration(d.attendanceMinutes)} ${d.uploaded == null ? '未同步' : '录制 ' + recorded(d.uploaded)}"><span class="roster-track">${bars(d)}</span>
      <small>${short(d.day)}</small></button>`,
      )
      .join('')}</div>
    <div class="cloud-note" aria-live="polite" data-readout></div>
    <small>点日期查看当天明细。无到场登记不能判定缺勤，未同步的日期不计为零。</small></div>
    <div class="panel stack"><div class="toolbar"><h3>审核进度</h3><small>共上传 ${count(p.uploadedCount)} 条</small></div>${review(p)}</div>
    <div class="grid">${distribution('任务严格通过时长', p.tasks)}${distribution('设备严格通过时长', p.devices)}</div>
  ${legacy ? '<button data-legacy>查看账号历史、培训和审核记录</button>' : ''}
  </div>`,
  )
  if (legacy)
    box.querySelector('[data-legacy]').onclick = () => {
      box.close()
      legacy()
    }
  noteEditor(box, p)
  box.closest('dialog').classList.add('dossier')
  const buttons = [...box.querySelectorAll('[data-day]')]
  const select = (i) => {
    const d = p.daily[i]
    buttons.forEach((b, j) => b.setAttribute('aria-pressed', i === j))
    const schedule = (p.plan[d.day] || []).map(slotCard).join('')
    box.querySelector('[data-readout]').innerHTML =
      `<div class="toolbar"><b>${d.day}</b>${schedule}${d.attendanceNote ? `<span>${esc(d.attendanceNote)}</span>` : ''}</div>
    <div class="roster-stats">${stat('到场时长', duration(d.attendanceMinutes))}${stat('录制时长', recorded(d.uploaded))}${stat('严格通过', recorded(d.strict))}${stat('录制效率', percent(d.efficiency))}</div>
    ${d.salary ? `<div class="toolbar" data-day-pay><b>当日试算 ${money(d.salary.total)}</b><span>时薪 ${money(d.salary.hourly)}</span><span>${esc(d.salary.status)}</span></div>` : ''}
    <small>${d.uploaded == null ? '该日尚未同步' : `综合效率 ${percent(d.strictEfficiency)}　严格有效率 ${percent(d.rate)}　已筛通过率 ${percent(d.passRate)}　待筛选 ${count(d.pending)} 条${d.missing ? ' · 部分时长缺失' : ''}${d.efficiency > 1 ? ' · 录制超过登记时长，请核对班次' : ''}`}</small>`
  }
  buttons.forEach((b, i) => (b.onclick = () => select(i)))
  const paired = p.daily.findLastIndex((d) => d.efficiency != null)
  const i =
    paired >= 0
      ? paired
      : Math.max(
          0,
          p.daily.findLastIndex((d) => d.uploadedCount || p.plan[d.day]),
        )
  const target = p.daily.findIndex((d) => d.day === selectedDay)
  select(target < 0 ? i : target)
  const chart = box.querySelector('.roster-chart')
  chart.scrollLeft = buttons[target < 0 ? i : target].offsetLeft - chart.clientWidth / 2
}

export async function roster(el, query = '', group = 'active', search = '', account, day) {
  const r = await api('/roster' + query)
  if (!r.fieldSite) {
    el.innerHTML =
      '<div class="panel">当前工作库尚未关联现场排班表。<a href="#accounts">本地账号管理 →</a></div>'
    return
  }
  const members = r.members
  const inGroup = (p, k) => k === 'all' || p.group === k
  el.innerHTML = `<section class="panel roster stack">
    <div class="toolbar"><h2>${esc(r.fieldSite)} · 人员名单</h2><span class="badge">正式名单 ${members.length} 人</span><div class="grow"></div>
    <form class="toolbar"><input type="date" required name="start" aria-label="起始日期" value="${r.start}">至<input type="date" required name="end" aria-label="结束日期" value="${r.end}"><button>查询</button><button type="button" data-recent>默认日期</button></form></div>
    <div class="toolbar">${Object.entries(groups)
      .map(([k, v]) => {
        const n = members.filter((p) => inGroup(p, k)).length
        return !n && k === 'other' ? '' : `<button data-group="${k}">${v} · ${n}</button>`
      })
      .join('')}<div class="grow"></div>
    <input type="search" aria-label="搜索人员" placeholder="姓名、拼音或云端账号" value="${esc(search)}">
    </div>
    <div data-newcomers class="stack" hidden></div>
    <div class="toolbar"><small data-info aria-live="polite"></small><span class="badge">正式名单 · 只读</span><div class="grow"></div>${can('plan') ? '<a href="#schedules">排班与班型调整 →</a>' : ''}</div>
    <div class="roster-list"></div>
  </section>`
  const input = el.querySelector('input[type=search]'),
    list = el.querySelector('.roster-list')
  function render() {
    const keyword = normalize(input.value)
    if (r.newcomers) {
      const panel = el.querySelector('[data-newcomers]')
      panel.hidden = false
      showNewcomers(panel, r.newcomers.filter((p) =>
        [p.name, p.account].some((v) => normalize(v).includes(keyword)),
      ), !!keyword)
    }
    const people = members.filter(
      (p) =>
        inGroup(p, group) && [p.name, p.pinyin, p.account].some((v) => normalize(v).includes(keyword)),
    )
    people.sort((a, b) => a.name.localeCompare(b.name, 'zh'))
    el.querySelectorAll('[data-group]').forEach((b) => {
      b.classList.toggle('primary', b.dataset.group === group)
      b.setAttribute('aria-pressed', b.dataset.group === group)
    })
    el.querySelector('[data-info]').textContent =
      `共 ${people.length} 人 · 按姓名排序 · 点姓名查看到勤、效率${can('people') ? '和特殊备注' : ''}${can('pay') ? '及薪资试算' : ''}`
    list.innerHTML = people.length
      ? people
          .map(
            (p, i) =>
              `<button class="roster-row" data-member="${i}"><b>${esc(p.name)}</b>${group === 'all' ? `<small>${esc(groups[p.group])}</small>` : ''}<span aria-hidden="true">›</span></button>`,
          )
          .join('')
      : '<div class="empty">没有符合条件的成员</div>'
    list.onclick = (e) => {
      const row = e.target.closest('[data-member]')
      if (row) dossier(people[row.dataset.member], r)
    }
  }
  input.oninput = render
  el.querySelectorAll('[data-group]').forEach(
    (b) =>
      (b.onclick = () => {
        group = b.dataset.group
        render()
      }),
  )
  const form = el.querySelector('form')
  async function load(query) {
    const panel = el.querySelector('.roster')
    panel.inert = true
    try {
      await roster(el, query, group, input.value)
    } catch (e) {
      toast(e.message)
    } finally {
      panel.inert = false
    }
  }
  form.onsubmit = (e) => {
    e.preventDefault()
    load('?' + new URLSearchParams(new FormData(form)))
  }
  form.querySelector('[data-recent]').onclick = () => load('')
  render()
  if (account && el.isConnected) {
    const p = members.find((m) => m.account === account)
    if (p) dossier(p, r, null, day)
    else toast('人员名单已更新，未找到此账号')
  }
}
