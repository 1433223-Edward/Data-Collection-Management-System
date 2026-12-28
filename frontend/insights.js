import { dailyShare } from './workbench.js'
import {
  api,
  can,
  user,
  esc,
  refresh,
  today,
  modal,
  form,
  options,
  table,
  toast,
  download,
} from './ui.js'
import { asset, upload } from './training.js'
import { icon } from './app.js'
import { filters as mountFilters } from './analytics-filters.js'
const num = (n, d = 2) =>
  n == null ? '—' : (+n).toLocaleString('zh-CN', { minimumFractionDigits: d, maximumFractionDigits: d })
const pct = (n) => (n == null ? '—' : num(n * 100, 1) + '%')
const colors = ['var(--accent)', 'var(--blue)', 'var(--gold)', '#9967c4']
function trend(title, data, keys) {
  let max = Math.max(1, ...data.flatMap((x) => Object.keys(keys).map((k) => x[k] || 0))),
    w = 680,
    h = 220
  max = Math.ceil(max / 5) * 5
  let x = (i) => 48 + (w - 68) * (data.length <= 1 ? 0.5 : i / (data.length - 1)),
    y = (v) => 15 + (h - 35) * (1 - v / max)
  return `<div class="panel stack"><header><h2>${title}</h2><div class="toolbar">${Object.values(keys)
    .map((l, i) => `<small><span style="color:${colors[i]}">●</span> ${l}</small>`)
    .join('')}</div></header><svg class="chart" viewBox="0 0 700 240" font-size="12" fill="var(--muted)">
 ${Array.from({ length: 6 }, (_, i) => `<text x="38" text-anchor="end" y="${y((i * max) / 5) + 4}">${(i * max) / 5}</text><path d="M48 ${y((i * max) / 5)}H674" stroke="var(--line)" stroke-dasharray="4 4"/>`).join('')}
 ${data.map((x0, i) => (i % Math.ceil(data.length / 8) ? '' : `<text text-anchor="middle" x="${x(i)}" y="226">${esc(x0.day.slice(5))}</text>`)).join('')}
 ${Object.keys(keys)
   .map(
     (k, j) =>
       `<path stroke="${colors[j]}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" fill="none" d="${data.map((t, i) => (t[k] == null ? '' : (i && data[i - 1][k] != null ? 'L' : 'M') + x(i) + ' ' + y(t[k]))).join(' ')}"/>${data.map((t, i) => (t[k] == null ? '' : `<circle cx="${x(i)}" cy="${y(t[k])}" r="${data.length > 35 ? 2 : 4}" fill="${colors[j]}" stroke="var(--surface)" stroke-width="1.5"><title>${t.day} · ${keys[k]} ${num(t[k])}</title></circle>`)).join('')}`,
   )
   .join('')}</svg></div>`
}
function bars(title, map, unit = '', cap = 0) {
  let max = cap || Math.max(0.01, ...Object.values(map).map((x) => x || 0))
  return `<div class="panel stack"><h2>${title}</h2>${
    Object.entries(map)
      .map(
        ([name, v], i) =>
          `<div><header><span>${esc(name)}</span><strong>${num(v, Number.isInteger(v) ? 0 : 2)} ${unit}</strong></header><div class="bar"><i style="background:${colors[i % 3]};width:${Math.max(0, Math.min(100, (100 * v) / max))}%"></i></div></div>`,
      )
      .join('') || '<span class="muted">暂无数据</span>'
  }</div>`
}
const by = (a, k, scale = 1) =>
  Object.fromEntries(a.map((x) => [x.name, x[k] == null ? null : x[k] * scale]))
function scatter(persons) {
  return `<section class="panel stack"><h2>上传占比 × 严格有效率</h2><svg viewBox="0 0 320 220" class="chart"><path d="M30 10V190H310" stroke="var(--line)" fill="none"/><g fill="var(--muted)" font-size="10"><text x="0" y="16">100%</text><text x="15" y="204">0</text><text x="282" y="204">100%</text></g>${persons
    .filter((x) => x.uploadRate != null && x.rate != null)
    .map(
      (x) =>
        `<circle fill="var(--accent)" opacity=".68" cx="${30 + 270 * x.uploadRate}" cy="${190 - 177 * x.rate}" r="5"><title>${esc(x.name)} · ${pct(x.uploadRate)} / ${pct(x.rate)}</title></circle>`,
    )
    .join('')}</svg></section>`
}
let carryFilter
export async function operating(page, el, f = {}, previousTab) {
  if (carryFilter && page === 'analytics' && carryFilter.uid === user.id && !Object.keys(f).length)
    f = carryFilter.query
  carryFilter = undefined
  const requestId = Symbol()
  el.activeQuery = requestId
  const detail = page === 'analytics' || page === 'quality'
  const quick = page === 'production'
  if (quick && !f.start && !f.latest) f = { start: today(), end: today() }
  const r = f.start ? await api('/analytics/filter', f) : await api('/analytics')
  if (el.activeQuery !== requestId || !el.isConnected) return
  const t = r.totals
  const stamp = (v) =>
    v ? new Date(v).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false }) : '—'
  const n = (v) => num(v, 0)
  const ratio = (v) => (v == null ? '—' : num(v * 100) + '%')
  const card = (k, v, label, ico) =>
    `<div class="panel metric"><header><span class="muted">${k}</span>${icon(ico)}</header><strong>${v}</strong><small>${label}</small></div>`
  const available = r.daysCovered > 0
  const fmt = (v) => (v == null ? '—' : num(v) + ' h')
  const fields = {
    uploadedCount: '上传条数',
    uploaded: ['上传 h', (x) => num(x.uploaded)],
    strict: ['严格 h', (x) => num(x.strict)],
    rate: ['严格有效率', (x) => ratio(x.rate)],
    screened: '已筛',
    passed: '严格通过',
    pending: '待筛',
    passRate: ['已筛通过率', (x) => ratio(x.passRate)],
  }
  const nav = `<form class="panel stack cloud-filters"><div class="toolbar"><strong>采集范围</strong><input type="date" aria-label="开始日期" name="start" required value="${r.start}">至<input type="date" aria-label="结束日期" name="end" required value="${r.end}"><button class="primary">查询</button><button type="button" id="latest-cloud">最近同步</button><div class="grow"></div><a class="btn" href="#xdata">${user.readOnly && !can('cloud_sync') ? '查看云端批次' : '更新云端数据'}</a></div></form>`
  const site = r.fieldSite ? `<span class="badge">${esc(r.fieldSite)} · 仅限名单内</span> ` : ''
  const focus = { overview: '按天看全场产出和审核进度' }[page]
  const info = `<header><small>${site}${focus ? focus + ' · ' : ''}场景 ${esc(r.scene)} · 已同步 ${r.daysCovered} / ${r.daysRequested} 天${r.daysCovered < r.daysRequested ? ' · 缺少快照的日期不参与计算' : ''}${available ? ' · 最新截止 ' + esc(stamp(r.cutoff)) : ''}</small>${page === 'overview' ? '<a href="#analytics">查看详细分析 →</a>' : ''}</header>`
  const cards = `<div class="meters">${card('严格有效产出', fmt(t.strict), n(t.passed) + ' 条严格通过', 'pulse')}${card('上传时长', fmt(t.uploaded), n(t.uploadedCount) + ' 条上传', 'cloud')}${card('严格有效率', ratio(t.rate), '严格通过时长 ÷ 上传时长', 'bars')}${card('待筛选', n(t.pending) + ' 条', '已筛通过率 ' + ratio(t.passRate), 'task')}</div>`
  const progress = `<section class="panel stack"><header><h2>审核进度</h2><span class="badge">${t.uploadedCount ? ratio(t.screened / t.uploadedCount) : '—'}</span></header><div class="bar"><i style="width:${t.uploadedCount ? (t.screened / t.uploadedCount) * 100 : 0}%"></i></div>
  <header>已筛选<strong>${n(t.screened)} / ${n(t.uploadedCount)} 条</strong></header><header>忽略触觉通过<strong>${fmt(t.ignored)}</strong></header>
  <header>采集员 / 客户端 / 任务<strong>${t.people} / ${t.clients} / ${t.taskCount}</strong></header>
  <small>${t.pending ? '待筛记录审核后，严格产出可能变化。' : ''}${t.missing ? '存在时长缺失，请核对数据。' : ''}云端不含考勤和工资，暂无人工成本。</small></section>`
  el.classList.add('cloud-readonly')
  el.innerHTML =
    nav +
    info +
    (!available
      ? '<section class="panel empty">所选日期尚未同步。点击「最近同步」查看已有数据，或进入云端数据拉取该日期。</section>'
      : cards +
        `<div class="split">${trend('每日产出 · 小时', r.daily, { uploaded: '上传', strict: '严格通过', ignored: '忽略触觉' })}${progress}</div>` +
        (detail
          ? `<div class="grid">${trend('每日筛选 · 条', r.daily, { screened: '已筛', pending: '待筛' })}${trend(
              '按条与按时长 · %',
              r.daily.map((x) => ({
                ...x,
                ratio: x.rate == null ? null : x.rate * 100,
                pass: x.passRate == null ? null : x.passRate * 100,
              })),
              { ratio: '严格有效率', pass: '已筛通过率' },
            )}</div>`
          : '') +
        (page === 'analytics' ? dailyShare(r) : '') +
        '<section class="panel stack"><div class="toolbar" id="dimensions"></div><div id="facts"></div></section>')
  const form = el.querySelector('.cloud-filters')
  const run = async (query) => {
    const buttons = [...form.querySelectorAll('input,button')].filter((x) => !x.disabled)
    buttons.forEach((x) => (x.disabled = true))
    form.setAttribute('aria-busy', 'true')
    try {
      return await operating(
        page,
        el,
        query,
        el.querySelector('[data-dimension].primary')?.dataset.dimension,
      )
    } finally {
      form.removeAttribute('aria-busy')
      buttons.forEach((x) => (x.disabled = false))
    }
  }
  mountFilters(form, r, f, run)
  el.querySelector('#latest-cloud').onclick = () => run({ latest: '1' })
  const more = el.querySelector('a[href="#analytics"]')
  if (more)
    more.onclick = () => {
      carryFilter = { uid: user.id, query: { ...f, start: r.start, end: r.end } }
      delete carryFilter.query.latest
    }
  if (!available) return form
  if (!r.matchedRows)
    el.querySelector('.meters').insertAdjacentHTML(
      'beforebegin',
      '<p class="cloud-note">所选条件下没有采集记录，请调整筛选条件或日期范围。</p>',
    )
  const tabs = {
    daily: '按日汇总',
    persons: '采集员',
    tasks: '任务',
    devices: '客户端',
    ...(r.lines ? { lines: '成绩明细' } : {}),
  }
  const show = (key) => {
    const box = el.querySelector('#facts')
    for (const button of el.querySelectorAll('[data-dimension]'))
      button.classList.toggle('primary', button.dataset.dimension === key)
    if (key === 'daily')
      return table(
        box,
        [...r.daily]
          .reverse()
          .map((x) => ({ ...x, version: x.batch ? '#' + x.batch : '未同步', asOf: stamp(x.cutoff) })),
        { day: '采集日', people: '人数', ...fields, version: '批次', asOf: '数据截止' },
      )
    if (key === 'lines')
      return table(box, r.lines, {
        day: '采集日',
        person: '采集员',
        user_id: '人员 ID',
        task: '任务',
        device: '客户端',
        device_id: '设备号',
        task_id: '任务 ID',
        uploadedMs: '上传 ms',
        strictMs: '严格 ms',
        ignoredMs: '忽略触觉 ms',
        uploadedCount: '上传',
        passed: '通过',
        pending: '待筛',
        batch: '批次',
      })
    table(
      box,
      r[key].filter((x) => x.uploadedCount || x.uploadedMs).sort((a, b) => b.strictMs - a.strictMs),
      { name: tabs[key], id: '云端 ID', ...fields },
    )
  }
  const toolbar = el.querySelector('#dimensions')
  for (const [k, label] of Object.entries(tabs)) {
    const btn = document.createElement('button')
    btn.dataset.dimension = k
    btn.textContent = label
    btn.onclick = () => show(k)
    toolbar.append(btn)
  }
  show(tabs[previousTab] ? previousTab : page === 'quality' && r.lines ? 'lines' : 'daily')
  return form
}
async function overview(page, el, f = {}) {
  if (user.cloudScene) return operating(page, el, f)
  const detail = page === 'analytics'
  let start = new Date(Date.parse(today()) - 13 * 86400000).toISOString().slice(0, 10)
  let r = await api('/analytics?' + new URLSearchParams({ start, end: today(), ...f })),
    t = r.totals
  let select = (key, name, obj) =>
    `<select name="${key}" aria-label="${name}"><option value="">全部${name}</option>${options(obj, f[key])}</select>`
  let list = (a) => Object.fromEntries(a.map((x) => [x.id, x.name]))
  let vals = (a) => Object.fromEntries(a.map((x) => [x, x]))
  let top = r.persons.filter((x) => x.strict != null).sort((a, b) => b.strict - a.strict)
  let metric = (k, v, unit, l, s) =>
    `<div class="panel metric"><header><span class="muted">${k}</span>${icon(s)}</header><strong>${v} <small>${unit}</small></strong><small>${l}</small></div>`
  let d = r.daily.map((x) => ({ ...x, target: x.achievement == null ? null : x.achievement * 100 }))
  el.innerHTML = `<form class="toolbar"><strong>${esc(user.site.project)}</strong><div class="grow"></div><input name="start" aria-label="开始日期" type="date" required value="${r.start}">至<input name="end" aria-label="结束日期" type="date" required value="${r.end}">${detail ? (can('pay') ? select('user_id', '人员', list(r.persons)) : '') + select('device_id', '设备', list(r.devices)) + select('task_id', '任务', list(r.tasks)) + select('kind', '班型', vals(['早班', '中班', '晚班', '临时班'])) + select('version', '制度', vals(r.versions)) + select('review', '质检', vals(['待审', '已审'])) + `<input name="glove" placeholder="手套事件编号" value="${esc(f.glove)}">` : ''}<button class="primary">查询</button>${detail ? '' : '<a class="btn" href="#analytics">详细分析 →</a>'}</form>
 <div class="meters">${metric('严格有效产出', num(t.strict), 'h', '目标达成 ' + pct(t.achievement), 'pulse')}${metric('单位有效成本', num(t.cost), '元/h', 'B 方案 ' + num(t.costB) + ' 元/h', 'pay')}${metric('严格有效率', pct(t.rate), '', '上传 ' + num(t.uploaded) + ' h', 'bars')}${metric('工资合计', num(t.total), '元', t.paid + ' 计薪人日 · 含暂算', 'people')}</div>
 <div class="split">${trend('每日产出 · 小时', d, { recorded: '录制', uploaded: '上传', strict: '严格有效' })}<section class="panel stack"><header><h2>生产进度</h2><span class="badge">${t.people} 人参与</span></header>${[
   ['录制', t.recorded, t.recordTarget],
   ['严格有效', t.strict, t.target],
 ]
   .map(
     ([l, v, g]) =>
       `<div class="stack"><header>${l}<strong>${num(v)} / ${g} h</strong></header><div class="bar"><i style="width:${g ? Math.min(100, (100 * v) / g) : 0}%"></i></div></div>`,
   )
   .join(
     '',
   )}<div><header class="rowitem">待筛选 <strong>${t.pending} 条</strong></header><header class="rowitem">待上传估计 <strong>${num(t.awaiting)} h</strong></header><header class="rowitem">配对到场 <strong>${num(t.hours)} h</strong></header></div></section></div>
 <p class="muted">含待审成绩，成本以严格通过为分母。缺失数据用 — 表示。目标与人员覆盖按场地计算，任务等筛选切分人日时不分摊工资。</p>
 <div class="grid">${bars('设备严格有效率', by(r.devices, 'rate', 100), '%', 100)}${bars('工资构成', { 整班津贴: t.base, 上传奖励: t.bonus, 有效绩效: t.performance }, '元')}${bars('人时效率', { 上传占比: t.uploadRate == null ? null : t.uploadRate * 100, 综合效率: t.efficiency == null ? null : t.efficiency * 100, 设备利用率: t.utilization == null ? null : t.utilization * 100, 人员覆盖率: t.coverage == null ? null : t.coverage * 100 }, '%', 100)}</div>
 ${
   detail
     ? `<div class="grid">${trend('单位成本 · 元/h', d, { cost: '当前', costB: '方案 B' })}${trend('每日达成 · %', d, { target: '严格目标' })}</div>
 <div class="grid">${trend('待审积压 · 条', d, { pending: '待筛选' })}${trend('触觉补偿 · h', d, { compensation: '折算时长' })}</div>
 <div class="grid">${bars('全场招募与培训', r.funnel, '人')}${bars('故障时长 · 近 31 日', r.faults, '秒')}${bars('时间构成 · 近 31 日', Object.fromEntries(Object.entries(r.losses).map(([k, v]) => [k, v / 3600])), 'h')}</div>
 <div class="grid">${scatter(top)}${bars('薪资对比', { A: t.plan_a, B: t.plan_b, 中位时薪: t.median, 加权时薪: t.hourly }, '元')}${bars('两班 / 三班 · 各制度严格产出', Object.fromEntries(Object.entries(r.systems).map(([k, v]) => [k, v.strict])), 'h')}</div>
 <div class="grid">${bars('人员有效率分布', Object.fromEntries([0, 20, 40, 60, 80].map((x) => [x + '–' + (x + 20) + '%', top.filter((p) => p.rate != null && p.rate * 100 >= x && (p.rate * 100 < x + 20 || x === 80)).length])), '人')}${bars('核心人员产出贡献', by(top.slice(0, 5), 'strict', 100 / (t.strict || 1)), '%')}</div>
 <p class="muted">人均课程跨度 ${num(r.trainingMinutes)} 分钟 · 获取稳定人员成本 ${num(r.acquisition)} 元 · 供给热力图见排班中心。设备、招募和损失为场地级汇总。</p>`
     : ''
 }
 ${detail ? '<div class="grid">' + bars('质检口径', { 全部严格通过: t.strict, 已审完记录严格通过: t.reviewed, 忽略触觉通过: t.ignored, 触觉折算增量: t.compensation }, 'h') + '</div>' : ''}
 ${t.unmatched ? '<p class="muted">有 ' + t.unmatched + ' 个成绩人日尚无可配对工资，单位成本暂不展示。</p>' : ''}
 <div class="panel stack"><h2>生产明细</h2><div id="detail"></div></div>`
  table(el.querySelector('#detail'), [...r.daily].reverse(), {
    day: '日期',
    people: '参与人数',
    hours: '到场 h',
    recorded: '录制 h',
    uploaded: '上传 h',
    strict: '严格 h',
    pending: '待审',
    total: '工资 ¥',
    cost: ['单位成本', (x) => num(x.cost)],
  })
  el.querySelector('form').onsubmit = (e) => {
    e.preventDefault()
    overview(page, el, Object.fromEntries(new FormData(e.target)))
  }
}
const categories =
  '采集员操作规范 管理员工作规范 任务及场景分类 现场管理制度 排班及薪资制度 新人培训手册 常见设备故障 每日运营日志 每周经营复盘 历史制度及变更记录'
    .split(' ')
    .map((x, i) => String(i + 1).padStart(2, '0') + ' ' + x)
function markdown(s) {
  return esc(s)
    .split('\n')
    .map((x) =>
      x.startsWith('## ')
        ? '<h3>' + x.slice(3) + '</h3>'
        : x.startsWith('# ')
          ? '<h2>' + x.slice(2) + '</h2>'
          : '<p>' + x.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>') + '</p>',
    )
    .join('')
}
function editDoc(r = {}) {
  let b = form(
    '知识文档',
    {
      category: ['目录', Object.fromEntries(categories.map((x) => [x, x]))],
      title: '标题',
      body: ['正文 Markdown', 'textarea'],
      attachment: '图片或附件?',
      course: '关联章节编号?',
      link: '飞书链接?',
      visibility: '角色英文代码（逗号分隔，留空面向审核后用户）?',
      public: ['发布', 'checkbox'],
    },
    (d) => api('/knowledge', { ...d, id: r.id }),
    r,
  )
  upload(b, 'attachment', 'knowledge')
  let sync = document.createElement('button')
  sync.textContent = '从飞书读取至草稿'
  sync.type = 'button'
  b.querySelector('form').append(sync)
  sync.onclick = async () => {
    let result = await api('/knowledge/sync', { link: b.querySelector('[name=link]').value })
    b.querySelector('textarea').value = result.body
    toast(result.mock ? '模拟内容' : '已读取')
  }
}
async function knowledge(el) {
  let r = await api('/knowledge')
  const editable = can('teach') && !user.readOnly
  async function readDoc(x) {
    const b = modal(
      x.title,
      '<div class="prose">' + (await api('/knowledge/preview', { body: x.body })).html + '</div>',
    )
    await asset(b, x.attachment, '查看附件')
  }
  el.innerHTML = `<div class="panel stack"><header><h2>文档与操作规范</h2>${editable ? '<button>编写文档</button>' : ''}</header><small>集中维护采集规范、设备操作说明和验收要求。可以搜索正文，培训时用同一份说明。</small><input placeholder="搜索标题或正文"><div id="docs"></div></div>`
  if (editable) el.querySelector('button').onclick = () => editDoc()
  let filter = el.querySelector('input')
  filter.oninput = () =>
    table(
      el.querySelector('#docs'),
      r.documents.filter((x) => (x.title + x.body).includes(filter.value)),
      {
        category: '分类',
        title: '文档',
        stamp: '更新',
        public: ['状态', (x) => (x.public ? '已发布' : '草稿')],
        course: '课程',
      },
      () =>
        '<button data-act="read">查看</button>' +
        (editable ? '<button data-act="edit">编辑</button>' : '') +
        (can('teach') ? '<button data-act="versions">历史</button>' : ''),
      async (a, x) => {
        if (a === 'edit') return editDoc(x)
        if (a === 'versions') {
          let b = modal('历史版本', '')
          return table(
            b,
            r.versions.filter((v) => v.target === x.id),
            { stamp: '时间', actor: '操作员' },
            () => `<button data-act="restore">${editable ? '载入' : '查看版本'}</button>`,
            (k, v) => (editable ? editDoc : readDoc)(JSON.parse(v.snapshot)),
          )
        }
        await readDoc(x)
      },
    )
  filter.oninput()
}
async function reports(el) {
  let data = await api('/reports')
  const defaultEnd =
    !user.readOnly && user.cloudScene && can('analytics') ? (await api('/analytics')).end : today()
  el.innerHTML = `<section class="panel stack"><form class="toolbar"><label>截止日期<input type="date" required value="${defaultEnd}"></label><select><option>日报</option><option>周报</option></select><button class="primary">生成报告</button></form><small>按截止日期保存日报或周报，方便交接和回顾变化。管理员可以在系统设置的「品牌与招募」中开启定时生成，生成后可先核对再发布。</small><div></div></section>`
  if (user.readOnly) {
    el.querySelector('form').remove()
    el.querySelector('small').textContent = '只读模式 · 可预览已生成的日报、周报和数据来源。'
  } else
    el.querySelector('form').onsubmit = async (e) => {
      e.preventDefault()
      await api('/reports', {
        end: el.querySelector('input').value,
        kind: el.querySelector('select').value,
      })
      refresh()
    }
  table(
    el.querySelector('section>div'),
    data,
    { title: '名称', start: '开始', end: '截止', stamp: '生成时间' },
    () =>
      '<button data-act="preview">预览</button>' +
      (user.readOnly ? '' : '<button data-act="edit">编辑</button>') +
      '<button data-act="source">来源</button>',
    async (a, r) => {
      let post = (d) => api('/reports/' + r.id, d)
      if (a === 'source')
        return modal(
          '数据来源',
          '<pre class="prose">' + esc(JSON.stringify(JSON.parse(r.snapshot), null, 2)) + '</pre>',
        )
      if (a === 'edit') return form(r.title, { body: ['正文', 'textarea'] }, post, r)
      let b = modal(
        r.title,
        `<div class="stack"><div class="toolbar"><button>Markdown</button><button>HTML</button>${user.readOnly ? '' : '<button>分析建议</button>'}${can('settings') && !user.readOnly ? '<button>发布飞书</button>' : ''}</div><div class="prose">${markdown(r.body)}</div></div>`,
      )
      let [md, html, ai, pub] = b.querySelectorAll('button')
      md.onclick = () => download(r.title + '.md', new Blob([r.body]))
      html.onclick = () =>
        download(
          r.title + '.html',
          new Blob([
            '<!doctype html><meta charset="utf-8"><style>body{max-width:760px;margin:5% auto;font:16px/1.8 sans-serif}</style>' +
              markdown(r.body),
          ]),
        )
      if (ai)
        ai.onclick = async () => modal('推断与建议 · 待确认', esc((await post({ explain: true })).text))
      if (pub)
        pub.onclick = async () => {
          if (confirm('已配置真实飞书时将写入团队文档。确认发布或追加？')) {
            let x = await post({ publish: true, link: r.link })
            modal('发布结果', x.mock ? '模拟发布完成，未发送外部请求' : esc(x.link))
          }
        }
    },
  )
}
export async function render(page, el) {
  if (page === 'reports') return reports(el)
  if (page === 'knowledge') return knowledge(el)
  return overview(page, el)
}
