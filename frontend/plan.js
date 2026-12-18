import { api, user, esc, table, modal, toast, today, refresh, form, options } from './ui.js'

const hm = (m) => String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0')
const range = (r) => hm(r.start) + '–' + hm(r.end)
const times = (r) => ({ ...r, start: hm(r.start), end: hm(r.end) })
const min = (s) => +s.slice(0, 2) * 60 + +s.slice(3, 5)
const period = (r) => ({ ...r, start: min(r.start), end: min(r.end) })
const offset = (day, n) => new Date(Date.parse(day) + n * 86400000).toISOString().slice(0, 10)
const weekday = (i) => '周' + '一二三四五六日'[i]
const labels = (list) => Object.fromEntries(list.map((r) => [r.id, r.name]))
const actions = (...names) =>
  names
    .filter(Boolean)
    .map((k) => `<button data-act="${k}">${k}</button>`)
    .join('')
const active = (s) => !['缺席', '请假'].includes(s.status)
const dayKey = (p) => 'plan-day-' + p + '-' + user.id
const dayOf = (p) => sessionStorage[dayKey(p)] || (p === 'schedules' ? offset(today(), 1) : today())
function go(p, day) {
  if (day) {
    sessionStorage[dayKey(p)] = day
    refresh()
  }
}
const get = (el, q) => el.querySelector(q)
function bind(el, name, fn) {
  get(el, '[data-plan="' + name + '"]').onclick = async (e) => {
    const btn = e.currentTarget
    btn.disabled = true
    try {
      await fn()
    } finally {
      btn.disabled = false
    }
  }
}

function admin(el, day, b, personnel) {
  const dev = labels(b.devices),
    shifts = b.shifts.filter(active),
    gaps = b.gaps.filter((r) => r.reason !== '等待确认')
  const names = labels(b.people),
    tasks = labels(b.tasks)
  const timeOpts = { start: ['开始', 'time'], end: ['结束', 'time'] }
  const manual = (r) =>
    form(
      '安排班次 · ' + day,
      {
        device_id: ['主机', dev],
        user_id: [
          '采集员',
          Object.fromEntries(
            b.people
              .filter((p) => p.slots.length)
              .map((p) => [p.id, p.name + ' · ' + p.slots.map(range).join(' / ')]),
          ),
        ],
        task_id: ['任务', tasks],
        ...timeOpts,
        double_ok: ['同意早晚双班（仍需学生同意）', 'checkbox'],
      },
      (data) => api('/schedules/manual', { day, id: r?.id, ...period(data) }),
      times(r || b.config.templates[0]),
    )
  const minutes = shifts.reduce((a, s) => a + s.end - s.start, 0)
  const missing = gaps.reduce((a, s) => a + s.end - s.start, 0)
  const pool = b.people.filter((i) => !i.submitted).length
  const conflicts = shifts.filter((r) => r.conflict).length
  el.innerHTML =
    css +
    `<div class="toolbar">${button('前一天')}<input type="date" value="${day}" aria-label="排班日期">${button('后一天')}${button('今天')}
    <div class="grow"></div>${button('班次设置')}${button('手动安排')}${button('自动排班', true)}</div>
    ${personnel ? '<section class="panel stack field" data-personnel></section>' : ''}
    ${user.cloudScene ? `<div class="toolbar"><a href="#localTasks">本地任务配置 →</a>${user.permissions.includes('assets') ? '<a href="#localDevices">本地主机配置 →</a>' : ''}</div>` : ''}
    <section class="panel stack"><header><h2>设备时间轴</h2><div class="toolbar">${button('复制群通知')}${button('发布排班', true)}</div></header>
    ${
      b.devices.length || shifts.length
        ? `<div class="toolbar"><span class="badge">设备已排 ${(minutes / 60).toFixed(1)} h</span><b>${missing} 分钟空缺</b>
      <span class="muted">${shifts.filter((s) => s.status === '已确认').length} 已确认　${shifts.filter((s) => s.status === '已发布').length} 待确认　${shifts.filter((s) => s.status === '草稿').length} 草稿</span>
      ${conflicts ? `<b style="color:var(--gold)">${conflicts} 条冲突待处理</b>` : ''}</div>`
        : ''
    }
    <div data-tracks class="scroll"></div>${b.devices.length ? '<small>点击空缺推荐人选，拖动未锁定草稿至其他主机调整。整班外的短时段按临时班处理。</small>' : ''}
    </section>
    <section class="panel stack"><div data-tabs class="toolbar">${['排班明细', '缺口与补位', '申请处理', '方案对比', '候选人员'].map((k) => button(k)).join('')}</div><div data-list></div></section>
    <section class="panel stack"><header><h2>本周人员供给</h2><small>合格 ${b.qualified} 人 · 接受临时班 ${b.temporary} 人 · 未提交 ${pool} 人</small></header>
      <div class="plan-days">${b.calendar.map((t, i) => `<button class="${t.day === day ? 'on' : ''}" data-day="${t.day}">${weekday(i)}<small>${t.day.slice(5)}</small>${t.supply.map((s) => `<span title="${s.kind} ${range(s)} 供给比 ${s.ratio ?? '—'} 缺 ${s.short} 人" style="background:${!s.count ? 'var(--bg)' : s.short ? '#d79a352f' : 'var(--light)'}"><i style="font-style:normal">${s.kind} </i>${s.supply}/${s.count}</span>`).join('')}</button>`).join('')}</div>
    <small>可完整覆盖人数 / 需求人数，黄色表示紧缺。点击日期切换排班。供给按培训资格和可用时段统计，具体安排仍需检查任务与设备。</small></section>`
  const goDay = (d) => go('schedules', d)
  if (personnel) personnel(get(el, '[data-personnel]'), goDay)
  get(el, 'input[type=date]').onchange = (e) => goDay(e.target.value)
  el.querySelectorAll('[data-day]').forEach((n) => (n.onclick = () => goDay(n.dataset.day)))
  bind(el, '前一天', () => goDay(offset(day, -1)))
  bind(el, '后一天', () => goDay(offset(day, 1)))
  bind(el, '今天', () => goDay(today()))
  bind(el, '班次设置', () => setup(day, b.config))
  bind(el, '手动安排', () => manual())
  bind(el, '自动排班', () =>
    form(
      '重排未锁定草稿 · ' + day,
      {
        device_id: ['重排范围', { 0: '全部主机', ...dev }],
        mode: ['优化策略', { 平衡: '平衡', 产量优先: '产量优先', 成本优先: '成本优先' }],
        floor: ['成本优先时最低严格有效产量（小时）', 'number'],
        double_ok: ['允许有明确意愿的学生早晚双班', 'checkbox'],
      },
      async (d) => {
        toast('正在计算，请稍候')
        const s = await api('/schedules/generate', { day, ...d })
        toast(`已排 ${s.minutes} 分钟，预计严格 ${s.strict} 小时`)
      },
      { floor: 0 },
    ),
  )
  bind(el, '发布排班', async () => {
    const drafts = shifts.filter((s) => s.status === '草稿')
    if (!drafts.length) return toast('没有待发布草稿')
    if (!confirm(`发布 ${drafts.length} 个班次并发送站内通知？`)) return
    let r = await api('/schedules/publish', { day })
    toast('已发布 ' + r.count + ' 个班次')
    refresh()
  })
  bind(el, '复制群通知', async () => {
    const list = shifts.filter((s) => s.status !== '草稿')
    if (!list.length) return toast('请先发布排班')
    const text = [
      day + ' 采集排班',
      ...list.map((s) => range(s) + '　' + s.device + '　' + s.name),
      '请在系统内确认自己的班次，临时变更请及时联系领班。',
    ].join('\n')
    try {
      await navigator.clipboard.writeText(text)
      toast('已复制群通知')
    } catch {
      get(
        modal(
          '请手动复制',
          `<textarea style="width:100%;height:260px" readonly>${esc(text)}</textarea>`,
        ),
        'textarea',
      ).select()
    }
  })
  async function recommend(g) {
    if (g.reason !== '缺少人员') return toast(g.reason + '，请先检查场地、设备、任务及物料')
    const results = await api(
      '/schedules/recommend?' +
        new URLSearchParams({ day, device_id: g.device_id, start: g.start, end: g.end }),
    )
    const m = modal(
      '补位人选 · ' + dev[g.device_id] + ' · ' + range(g),
      `<div data-offers></div>${day >= today() ? button('向闲置人员发布招募') : ''}`,
    )
    table(
      get(m, '[data-offers]'),
      results.map(timed),
      { name: '姓名', time: '可排时段', task: '建议任务' },
      () => actions('排入草稿'),
      async (k, s) => {
        await api('/schedules/manual', { day, ...s })
        m.close()
        refresh()
      },
    )
    if (day >= today())
      bind(m, '向闲置人员发布招募', async () => {
        if (!confirm('向当日无班次的合格人员发送站内招募通知？')) return
        let r = await api('/schedules/recruit', { day, start: g.start, end: g.end })
        m.close()
        toast('已通知 ' + r.count + ' 人')
      })
  }
  const timed = (s) => ({ ...s, time: range(s) })
  const tracks = get(el, '[data-tracks]')
  const periods = [b.config, ...b.config.templates, ...shifts]
  const low = Math.min(...periods.map((i) => i.start)),
    high = Math.max(...periods.map((i) => i.end))
  const pos = (n) => ((n - low) / (high - low)) * 100 + '%'
  const block = (r) => {
    const color =
      r.conflict || r.reason ? 'var(--gold)' : r.status === '已确认' ? 'var(--accent)' : 'var(--blue)'
    const drag = r.status === '草稿' && !r.locked
    const label = r.name || r.reason
    return `<button draggable="${drag}" data-shift="${r.id || 0}" data-gap="${gaps.indexOf(r)}" title="${esc(label + ' ' + range(r) + ' ' + (r.task || '') + ' ' + (r.conflict || r.status || ''))}" style="--left:${pos(r.start)};--width:${pos(low + r.end - r.start)};background:color-mix(in srgb, ${color} 13%, var(--surface));border-left:3px ${r.reason ? 'dashed' : 'solid'} ${color}">
      <b>${r.locked ? '▣ ' : ''}${esc(label)} ${r.conflict ? '⚠' : ''}</b><small>${range(r)}　${esc(r.status)}</small></button>`
  }
  tracks.innerHTML = `<div class="plan-tracks"><small>主机 / 时间</small><div style="position:relative;height:24px">${[...new Set([low, ...b.config.templates.map((t) => t.start), high])].map((n) => `<span style="left:${pos(n)};transform:translateX(${n === high ? '-100%' : '0'})">${hm(n)}</span>`).join('')}</div>
    ${b.devices
      .map(
        (d) =>
          `<b>${esc(d.name)}</b><div class="track" data-dev="${d.id}">${[...shifts, ...gaps]
            .filter((r) => r.device_id === d.id)
            .map(block)
            .join('')}</div>`,
      )
      .join('')}</div>`
  if (!b.devices.length) tracks.textContent = '暂无可排班的设备。'
  tracks.querySelectorAll('button').forEach((btn) => {
    let s = shifts.find((r) => r.id == btn.dataset.shift)
    btn.ondragstart = (e) => e.dataTransfer.setData('text/plain', String(s.id))
    btn.onclick = () =>
      !s
        ? recommend(gaps[btn.dataset.gap])
        : s.status === '草稿' && !s.locked
          ? manual(s)
          : modal(
              s.name + ' · ' + range(s),
              `<p>${esc(s.device)}　${esc(s.task)}　${esc(s.status)}</p><p>${esc(s.conflict || '')}</p>`,
            )
  })
  tracks.querySelectorAll('[data-dev]').forEach((n) => {
    n.ondragover = (e) => e.preventDefault()
    n.ondrop = (e) => {
      e.preventDefault()
      const s = shifts.find((r) => r.id == e.dataTransfer.getData('text/plain'))
      if (s?.status === '草稿' && !s.locked) manual({ ...s, device_id: +n.dataset.dev })
    }
  })
  const content = get(el, '[data-list]')
  const act = async (action, list) => {
    if (['删除', '缺席'].includes(action) && !confirm(`确认${action} ${list.length} 个班次？`)) return
    await api('/schedules/action', { ids: list.map((s) => s.id), action })
    refresh()
  }
  function show(tab) {
    el.querySelectorAll('[data-tabs] button').forEach((n) => {
      n.classList.toggle('primary', tab === n.textContent)
      n.onclick = () => show(n.textContent)
    })
    sessionStorage.planTab = tab
    if (tab === '缺口与补位') {
      table(
        content,
        b.gaps.map((r) => ({ ...timed(r), device: dev[r.device_id], mins: r.end - r.start })),
        { device: '主机', time: '时段', mins: '分钟', reason: '缺口类型' },
        (r) => (r.reason === '缺少人员' ? actions('推荐补位') : ''),
        (_, r) => recommend(r),
      )
    } else if (tab === '申请处理') {
      table(
        content,
        b.requests.map((r) => (r.start != null ? timed(r) : r)),
        {
          day: '日期',
          name: '采集员',
          kind: '申请',
          shift_id: '班次编号',
          time: '补位时间',
          reason: '说明',
          status: '状态',
          response: '处理意见',
        },
        (q) => (q.status === '待处理' ? actions('办理') : ''),
        (_, q) =>
          form(
            q.kind + ' · ' + q.name,
            {
              decision: [
                '处理结果',
                { no: '拒绝', yes: q.shift_id ? '同意并释放原班位' : '登记补位意愿，需另行安排' },
              ],
              response: '处理意见',
            },
            (d) =>
              api('/schedules/decide/' + q.id, { accept: d.decision === 'yes', response: d.response }),
          ),
      )
    } else if (tab === '方案对比') {
      table(
        content,
        b.runs.map((r) => ({ ...r, price: r.strict ? (r.cost / r.strict).toFixed(2) : null })),
        {
          id: '方案',
          mode: '策略',
          minutes: '覆盖分钟',
          whole: '整班',
          strict: '预计严格 h',
          cost: '预计工资 ¥',
          price: '预计 ¥/h',
          proof: '求解结果',
        },
        () => actions('查看'),
        async (_, r) => {
          const snap = await api('/schedules/runs/' + r.id)
          const m = modal(
            '方案 ' + r.id,
            `<p>${esc(r.proof)}</p><small>按人次估算，跨段合并、补偿及奖励以正式工资为准。可行表示限时内未证明最优。</small><div data-snapshot></div>`,
          )
          table(get(m, '[data-snapshot]'), snap.map(timed), {
            name: '人员',
            device: '设备',
            task: '任务',
            time: '时段',
            kind: '班型',
          })
        },
      )
    } else if (tab === '候选人员') {
      table(
        content,
        b.people.map((p) => ({
          ...p,
          available: p.slots.map(range).join('、'),
          submitted: p.submitted ? '已提交' : '未提交',
        })),
        {
          name: '姓名',
          major: '专业',
          grade: '年级',
          skills: '资格',
          submitted: '本周意愿',
          available: '当日可用时间',
        },
      )
    } else {
      table(
        content,
        b.shifts.map((s) => ({
          ...timed(s),
          lock: s.locked ? '锁定' : '',
          actual: s.arrived != null ? hm(s.arrived) + '–' + hm(s.departed) : '',
          tight: s.scarce ? '紧缺' : '',
        })),
        {
          id: '编号',
          day: '日期',
          device: '主机',
          time: '时段',
          name: '采集员',
          task: '任务',
          kind: '班型',
          status: '状态',
          tight: '供给',
          actual: '到场',
          lock: '锁定',
          conflict: '冲突',
        },
        (s) =>
          active(s)
            ? actions(
                s.locked ? '解锁' : '锁定',
                !s.locked && s.status === '草稿' && '编辑',
                !s.locked && s.status === '草稿' && '删除',
                day <= today() && s.status !== '草稿' && s.arrived == null && '登记到场',
                !s.locked && s.status !== '草稿' && s.arrived == null && '缺席',
              )
            : '',
        (k, s) =>
          k === '编辑'
            ? manual(s)
            : k === '登记到场'
              ? form(
                  '领班确认到场 · ' + s.name,
                  timeOpts,
                  (d) => api('/attendance', { id: s.id, ...period(d) }),
                  times(s),
                )
              : act(k, [s]),
        { 批量锁定: (list) => act('锁定', list), 删除草稿: (list) => act('删除', list) },
      )
    }
  }
  show(sessionStorage.planTab || '排班明细')
}

const button = (label, primary = false) =>
  `<button data-plan="${label}" class="${primary ? 'primary' : ''}">${label}</button>`
const css = `<style>
.plan-days{display:grid;grid-template-columns:repeat(7,1fr);gap:8px}
.plan-days button{display:grid;padding:10px;gap:5px;border-color:transparent;white-space:normal}
.plan-days button.on{background:var(--light);border-color:var(--accent)}
.plan-days span{padding:4px;border-radius:5px;font-size:12px}
.plan-tracks{display:grid;grid-template-columns:100px 1fr;align-items:center;min-width:700px;row-gap:5px}
.plan-tracks .track{position:relative;height:52px;border-radius:6px;background:var(--bg)}
.plan-tracks button{position:absolute;inset-block:0;width:var(--width);left:var(--left);overflow:hidden;display:grid;justify-content:left;font-size:13px;line-height:1.2;gap:1px;border:2px solid var(--surface);padding:5px 12px;text-align:left}
.plan-tracks button:hover{border-color:var(--accent)}
.plan-tracks button[draggable=true]{cursor:grab}
.plan-tracks span{position:absolute;font-size:12px;color:var(--muted)}
.plan-slots{display:flex;align-items:stretch;gap:6px;flex-wrap:wrap;margin:9px 0 0}
.plan-slots button{flex:auto;display:grid;gap:0;padding:7px 4px}
.plan-slots button span{font-size:11px}
.plan-slots button.selected{background:var(--light);color:var(--accent);border-color:var(--accent)}
@media(max-width:760px){.plan-days{gap:2px}.plan-days button{padding:5px 1px;font-size:12px}.plan-days span{font-size:11px;padding:2px 0}.plan-days i{display:none}}
</style>`
export async function render(page, el) {
  if (page === 'schedules' && user.fieldSite) {
    const { board, personnelPanel } = await import('./field.js')
    if (location.hash !== '#schedules?devices') return board(el)
    const history = await api('/field/history')
    const current = today()
    const day =
      sessionStorage[dayKey(page)] || history.items.find((r) => r.day <= current)?.day || current
    el.innerHTML = '<section class="panel stack field" data-personnel></section>'
    return personnelPanel(el.firstChild, history, day, (d) => go('schedules', d), refresh)
  }
  const day = dayOf(page)
  const data = await api('/' + page + '?day=' + day)
  if (page === 'availability' && user.fieldSite) return fieldApplication(el, data)
  if (page === 'availability') return student(el, day, data)
  admin(el, day, data)
}

async function fieldApplication(el, result) {
  const { personalShifts } = await import('./field.js')
  const { requestGrid } = await import('./timetable.js')
  const minute = () => {
    const clock = new Date(Date.now() + 8 * 3600000)
    return clock.getUTCHours() * 60 + clock.getUTCMinutes()
  }
  let selected = 0,
    chosen = [],
    dirty = false
  const applied = (day) => result.slots.filter((s) => s.day === day)
  function load(i) {
    selected = i
    dirty = false
    chosen = applied(result.week[i].day)
    draw()
  }
  function draw() {
    const item = result.week[selected],
      day = item.day
    el.innerHTML =
      css +
      `<section class="panel stack field-apply">
      <header><h2>我的班表</h2><small>今天起 7 天 · 按天提交</small></header>
      <div class="tt-grid tt-mine" data-my-week>${requestGrid(result, selected, chosen, minute())}</div>
      <div class="tt-hint"><span>＋ 选择时段</span><span>申请 · 等待确认</span><span>已排 · 领班确认</span></div>
      <header><b>${day}</b><small>${item.closed ? '当天已关闭申请' : dirty ? '更改待提交' : applied(day).length ? '已提交 ' + applied(day).length + ' 段' : '未提交申请'}</small></header>
      ${
        item.closed
          ? `<div class="field-note">${esc(item.reason)}</div>`
          : `
      <div class="plan-slots">${item.templates
        .map((t, i) => {
          const on = chosen.some((s) => s.start === t.start && s.end === t.end)
          const disabled = !on && day === today() && t.start <= minute()
          return `<button data-k="${i}" aria-pressed="${on}" class="${on ? 'selected' : ''}" ${disabled ? 'disabled' : ''}>${esc(t.kind)}<span>${range(t)}</span></button>`
        })
        .join('')}</div>
      <div class="toolbar"><button data-add-time>添加零散时段</button><small>可多选，再点取消</small></div>
      ${chosen.length ? `<div class="toolbar">${chosen.map((s, i) => `<button data-delete-time="${i}">${range(s)}${s.temporary ? ' 临时' : ''} ×</button>`).join('')}</div>` : ''}
      <button class="primary" data-submit-day ${!dirty ? 'disabled' : ''}>${!chosen.length && applied(day).length ? '撤回当天申请' : '提交当天申请'}</button>
      <small>只有领班排定后才会显示设备与任务。已排班的日期请联系领班调整。</small>`
      }
    </section>${personalShifts(result.fieldShifts)}`
    el.querySelector('[data-my-week]').onclick = (e) => {
      const btn = e.target.closest('[data-apply-day],[data-request-day]')
      if (!btn) return
      const i = Number(btn.dataset.applyDay ?? btn.dataset.requestDay)
      if (i !== selected) {
        if (dirty && !confirm('放弃这一天未提交的修改？')) return
        load(i)
      }
      if (Number(btn.dataset.addSlot) >= 0)
        el.querySelector('[data-k="' + btn.dataset.addSlot + '"]')?.click()
    }
    if (item.closed) return
    function change() {
      chosen.sort((a, b) => a.start - b.start)
      const saved = applied(day)
      dirty =
        chosen.length !== saved.length ||
        chosen.some(
          (s, i) =>
            s.start !== saved[i].start ||
            s.end !== saved[i].end ||
            !!s.temporary !== !!saved[i].temporary,
        )
      draw()
    }
    el.querySelectorAll('[data-delete-time]').forEach(
      (b) =>
        (b.onclick = () => {
          chosen.splice(+b.dataset.deleteTime, 1)
          change()
        }),
    )
    el.querySelectorAll('[data-k]').forEach(
      (b) =>
        (b.onclick = () => {
          const { start, end } = item.templates[b.dataset.k]
          const index = chosen.findIndex((s) => s.start === start && s.end === end)
          if (index >= 0) chosen.splice(index, 1)
          else {
            if (chosen.some((s) => s.start < end && s.end > start)) return toast('该时段与当前申请重叠')
            chosen.push({ day, start, end, preferred: true })
          }
          change()
        }),
    )
    el.querySelector('[data-add-time]').onclick = () => {
      const box = modal(
        day + ' · 临时班申请',
        `<form class="stack">
      <label>开始时间<input type="time" name="start" required min="08:30" max="22:29"></label>
      <label>结束时间<input type="time" name="end" required min="08:31" max="22:30"></label>
      <small>请选择 08:30 至 22:30 之间的时间段，不能和其他申请重叠。</small>
      <button class="primary">添加时段</button></form>`,
      )
      box.firstChild.onsubmit = (e) => {
        e.preventDefault()
        const { start, end } = period(Object.fromEntries(new FormData(e.target)))
        if (start >= end || (day === today() && start <= minute()))
          return toast('请检查起止时间，选择尚未开始的时段')
        if (chosen.some((s) => s.start < end && s.end > start)) return toast('该时段与当前申请重叠')
        chosen.push({ day, start, end, temporary: true })
        box.close()
        change()
      }
    }
    el.querySelector('[data-submit-day]').onclick = async () => {
      if (!chosen.length && !confirm('撤回 ' + day + ' 的申请？')) return
      const panel = el.querySelector('.field-apply')
      panel.inert = true
      try {
        result = await api('/availability', { day, slots: chosen, rev: item.rev })
        toast(chosen.length ? '申请已提交，等待领班排班' : '已撤回当天申请')
        load(selected)
      } finally {
        panel.inert = false
      }
    }
  }
  load(result.week[0].closed || minute() >= 1350 ? 1 : 0)
}

async function student(el, day, { week, slots, shifts, requests, fieldShifts = [] }) {
  const draftKey = 'av-draft-' + user.id + '-' + week[0].day
  const open = (d) => week.some((t) => t.day === d && !t.closed)
  const saved = localStorage[draftKey]
  if (saved)
    slots = [...slots.filter((s) => !open(s.day)), ...JSON.parse(saved).filter((s) => open(s.day))]
  const first = week.find((t) => !t.closed)
  el.innerHTML =
    css +
    `<header>${button('上周')}<b>${week[0].day.slice(5)} — ${week[6].day.slice(5)}</b>${button('下周')}</header>
  <div class="panel"><header><h2>${user.fieldSite ? '设备任务班次' : '我的班次'}</h2>${button('申请补位')}</header>
  ${
    shifts
      .map(
        (
          s,
        ) => `<div class="rowitem"><header><b>${s.day.slice(5)}　${range(s)}</b><span class="badge">${esc(s.status)}</span></header>
    <p>${esc(s.device)}　${esc(s.task)}　${esc(s.kind)}</p>
    ${s.arrived != null ? `<small>现场确认　${hm(s.arrived)}–${hm(s.departed)}</small>` : active(s) ? `<div class="toolbar" data-sid="${s.id}">${actions(s.status === '已发布' && '确认班次', '请假', '调班')}</div>` : ''}</div>`,
      )
      .join('') || '<p class="muted">本周暂无已发布的设备任务班次</p>'
  }
  ${requests.map((r) => `<div class="rowitem">${r.day.slice(5)}　${esc(r.kind)} · ${esc(r.status)} <small>${esc(r.response || r.reason)}</small></div>`).join('')}</div>
  <div class="panel"><header><h2>每周意愿</h2>${first ? button('沿用上周') : ''}</header><p class="muted">点选可用时段，再设置偏好或添加零散时间。意愿不代表已排班。</p>
  <div data-week></div>
  ${first ? `<div class="stack"><small data-saved>${saved ? '已恢复本机草稿' : '可在截止前修改'}</small>${button('确认提交本周意愿', true)}</div>` : ''}</div>`
  if (user.fieldSite && user.role === 'student') {
    const { personalShifts } = await import('./field.js')
    el.querySelector('.panel').insertAdjacentHTML('afterbegin', personalShifts(fieldShifts))
  }
  const request = (kind, s) =>
    form(
      kind + '申请',
      {
        ...(!s ? { day: ['补位日期', 'date'], start: ['开始', 'time'], end: ['结束', 'time'] } : {}),
        reason: [s ? '原因及可调换时段' : '补位说明（同意在此期间安排临时班）', 'textarea'],
      },
      (d) =>
        api('/schedules/request', {
          kind,
          day: s?.day || d.day,
          shift_id: s?.id,
          reason: d.reason,
          offer: s ? undefined : period(d),
        }),
      { day: first?.day || today() },
    )
  bind(el, '上周', () => go('availability', offset(day, -7)))
  bind(el, '下周', () => go('availability', offset(day, 7)))
  bind(el, '申请补位', () => request('补位'))
  el.querySelectorAll('[data-sid] button').forEach(
    (btn) =>
      (btn.onclick = async () => {
        const s = shifts.find((r) => r.id == btn.parentNode.dataset.sid)
        if (btn.dataset.act !== '确认班次') return request(btn.dataset.act, s)
        btn.disabled = true
        try {
          await api('/schedules/confirm/' + s.id, {})
          toast('班次已确认')
          refresh()
        } finally {
          btn.disabled = false
        }
      }),
  )
  const body = get(el, '[data-week]')
  function draw(change = false) {
    if (change) {
      localStorage[draftKey] = JSON.stringify(slots)
      get(el, '[data-saved]').textContent = '已保存本机草稿，请提交后生效'
    }
    body.innerHTML = week
      .map((t, i) => {
        const list = slots.filter((s) => s.day === t.day)
        return `<div class="rowitem"><header><b>${weekday(i)} · ${t.day.slice(5)}</b><small>${t.closed ? '已截止' : t.deadline.slice(5, 16).replace('T', ' ') + ' 截止'}</small></header>
        <div class="plan-slots">${t.templates
          .filter((k) => k.count)
          .map((k, j) => {
            const on = list.some((a) => a.start === k.start && a.end === k.end)
            return `<button aria-pressed="${on}" class="${on ? 'selected' : ''}" data-d="${i}" data-k="${j}" ${t.closed ? 'disabled' : ''}>${k.kind}<span>${range(k)}</span></button>`
          })
          .join('')}</div>
        <div class="toolbar" style="margin-top:6px">${list.map((s) => `<button data-edit="${slots.indexOf(s)}" ${t.closed ? 'disabled' : ''} style="font-size:12px">${range(s)} ${s.preferred ? '★' : ''}${s.temporary ? ' 可临时' : ''}${s.double_ok ? ' 可双班' : ''}${t.closed ? '' : ' · 编辑'}</button>`).join('')}
        ${t.closed ? '' : `<button data-add="${i}" style="font-size:12px">＋ 零散时段</button>`}</div></div>`
      })
      .join('')
  }
  draw()
  body.onclick = (e) => {
    let b = e.target.closest('button')
    if (!b) return
    if (b.dataset.d !== undefined) {
      let t = week[b.dataset.d],
        k = t.templates.filter((k) => k.count)[b.dataset.k]
      let s = slots.find((a) => a.day === t.day && a.start === k.start && a.end === k.end)
      if (s) slots.splice(slots.indexOf(s), 1)
      else
        slots.push({
          day: t.day,
          start: k.start,
          end: k.end,
          preferred: true,
          temporary: k.kind === '临时班',
        })
      draw(true)
      return
    }
    let old = slots[b.dataset.edit],
      s = old || { day: week[b.dataset.add].day, start: 780, end: 900, temporary: true }
    let m = modal(
      s.day + ' · 可用时段',
      `<form class="stack">
      <label>开始<input type="time" name="start" required value="${hm(s.start)}"></label>
      <label>结束<input type="time" name="end" required value="${hm(s.end)}"></label>
      ${[
        ['preferred', '优先安排该时段整班'],
        ['temporary', '接受临时班或部分时段'],
        ['double_ok', '同意早晚双班（需管理员同意）'],
      ]
        .map(
          ([key, l]) =>
            `<label><input type="checkbox" name="${key}" ${s[key] ? 'checked' : ''}>${l}</label>`,
        )
        .join('')}
      <button class="primary">保留到草稿</button>${old ? '<button type="button">删除时段</button>' : ''}</form>`,
    )
    if (old)
      get(m, 'button[type=button]').onclick = () => {
        slots.splice(slots.indexOf(old), 1)
        m.close()
        draw(true)
      }
    get(m, 'form').onsubmit = (e) => {
      e.preventDefault()
      let f = e.target.elements,
        r = {
          day: s.day,
          start: min(f.start.value),
          end: min(f.end.value),
          preferred: f.preferred.checked,
          temporary: f.temporary.checked,
          double_ok: f.double_ok.checked,
        }
      if (r.end <= r.start) return toast('结束时间必须晚于开始时间')
      if (old) slots[slots.indexOf(old)] = r
      else slots.push(r)
      m.close()
      draw(true)
    }
  }
  if (first) {
    bind(el, '沿用上周', async () => {
      let p = await api('/availability?day=' + offset(day, -7))
      if (!p.slots.length) return toast('上周没有意愿记录')
      if (!confirm('用上周意愿覆盖本周未截止日期的草稿？')) return
      slots = [
        ...slots.filter((a) => !open(a.day)),
        ...p.slots.map((a) => ({ ...a, day: offset(a.day, 7) })).filter((a) => open(a.day)),
      ]
      draw(true)
    })
    bind(el, '确认提交本周意愿', async () => {
      let list = slots.filter((a) => open(a.day))
      if (!list.length && !confirm('本周所有未截止的意愿都将清空，确认提交？')) return
      await api('/availability', { day, slots: list })
      delete localStorage[draftKey]
      toast('意愿已提交')
      refresh()
    })
  }
}

function setup(day, cfg) {
  const m = modal(
    '开放时间与班次',
    `<form class="stack"><div class="grid">
    <label>开门<input type="time" name="start" required value="${hm(cfg.start)}"></label>
    <label>关门<input type="time" name="end" required value="${hm(cfg.end)}"></label>
    </div><label>意愿提前几小时截止<input type="number" min="0" max="744" required name="deadline" value="${cfg.deadline}"></label>
    <p>班型 · 起止时间 · 需求工位数</p><div data-items class="stack"></div>
    <button type="button" data-add>＋ 增加临时班</button>
    <label><input type="checkbox" name="all">设为场地默认（已单独配置的日期不变）</label>
    <button class="primary">保存排班配置</button></form>`,
  )
  const add = (t) => {
    let n = document.createElement('div')
    n.className = 'toolbar'
    n.innerHTML = `<select aria-label="班型">${options({ 早班: '早班', 中班: '中班', 晚班: '晚班', 临时班: '临时班' }, t.kind)}</select>
      <input type="time" aria-label="开始" required value="${hm(t.start)}"><input type="time" aria-label="结束" required value="${hm(t.end)}">
      <input type="number" aria-label="工位" required value="${t.count}" min="0" max="100" style="width:74px"><button type="button">移除</button>`
    get(n, 'button').onclick = () => n.remove()
    get(m, '[data-items]').append(n)
  }
  cfg.templates.forEach(add)
  get(m, '[data-add]').onclick = () => add({ kind: '临时班', start: 480, end: 510, count: 1 })
  get(m, 'form').onsubmit = async (e) => {
    e.preventDefault()
    const f = e.target.elements,
      templates = [...m.querySelectorAll('.toolbar')].map((n) => {
        let [k, a, b, c] = n.children
        return { kind: k.value, start: min(a.value), end: min(b.value), count: +c.value }
      })
    e.submitter.disabled = true
    try {
      await api('/schedules/config', {
        day,
        templates,
        start: min(f.start.value),
        end: min(f.end.value),
        deadline: +f.deadline.value,
        default: f.all.checked,
      })
      m.close()
      refresh()
    } finally {
      e.submitter.disabled = false
    }
  }
}
