import {
  api,
  can,
  user,
  esc,
  refresh,
  table,
  toast,
  modal,
  options,
  today,
  download,
  request,
} from './ui.js'
const base = '/xdata'
const names = {
  tasks: '任务',
  collectors: '采集员',
  'collection-clients': '设备',
  contributions: '设备人员贡献',
  screeners: '筛选员',
}
const ids = {
  tasks: 'collection_task_id',
  collectors: 'identity_id',
  'collection-clients': 'client_id',
  screeners: 'identity_id',
}
const pct = (a, b) => (a == null || !Number(b) ? '—' : ((100 * Number(a)) / Number(b)).toFixed(2) + '%')
const hours = (ms) => (ms == null ? '—' : (Number(ms) / 3600000).toFixed(4))
const key = () => 'xdata-' + user.id
const state = () => JSON.parse(sessionStorage.getItem(key()) || '{}')
const keep = (delta) => sessionStorage.setItem(key(), JSON.stringify({ ...state(), ...delta }))
const prod = {
  uploaded_count: '上传条数',
  pending: '待筛',
  passed_count: '通过条数',
  rate: '筛选通过率',
  upload: '上传 h',
  strict: '严格 h',
  uploaded_duration_ms: '上传 ms',
  passed_duration_ms: '通过 ms',
  tactile_adjusted_passed_duration_ms: '忽略触觉 ms',
  missing: '缺时长（上传/通过/忽略）',
  automatic_passed_count: '自动通过',
  automatic_excluded_count: '自动排除',
  tactile_only_excluded_count: '仅触觉排除',
}
const screen = {
  screened_count: '筛选条数',
  screened_duration_ms: '已知 ms',
  screened_duration_missing_count: '缺时长',
  sampled_count: '抽检',
  sample_passed_count: '抽检通过',
  sample_failed_count: '抽检未过',
  rate: '抽检通过率',
  covered_count: '覆盖条数',
  coverage: '覆盖率',
}
const button = (k, text) => `<button data-act="${k}">${text}</button>`
const metric = (title, value, detail) =>
  `<section class="panel metric"><small>${title}</small><strong>${esc(value)}</strong><small>${esc(detail)}</small></section>`
function decorate(r) {
  let item = r.contribution
  return {
    ...r,
    pending: r.uploaded_count - r.screened_count,
    upload: hours(r.uploaded_duration_ms),
    strict: hours(r.passed_duration_ms),
    rate:
      r.sampled_count != null
        ? pct(r.sample_passed_count, r.sampled_count)
        : pct(r.passed_count, r.screened_count),
    coverage: pct(r.covered_count, r.screened_count),
    missing: [
      r.uploaded_duration_missing_count,
      r.passed_duration_missing_count,
      r.tactile_adjusted_passed_duration_missing_count,
    ].join('/'),
    person: item?.display_name || '未归属',
    identity: item?.identity_id || '未归属',
    upShare: pct(r.uploaded_duration_ms, item?.client_uploaded_duration_ms),
    passShare: pct(r.passed_duration_ms, item?.client_passed_duration_ms),
  }
}
function bindButton(btn, fn) {
  btn.onclick = async () => {
    btn.disabled = true
    try {
      await fn()
    } finally {
      btn.disabled = false
    }
  }
}
function showRows(el, records, cols) {
  if (!records.length) {
    el.innerHTML = '<p class="empty">当前范围没有记录</p>'
    return
  }
  table(el, records, cols)
}
const splitCols = {
  period_start: '采集归属日',
  collection_task_id: '任务 ID',
  client_id: '客户端',
  identity: '人员 ID',
  person: '姓名',
  upShare: '上传占比',
  passShare: '通过占比',
  ...prod,
  total_size_bytes: '上传字节',
  latest_committed_at: '最近提交',
}
function showReport(el, d, b, kind, demo, cloud) {
  let list = d.reports[kind].map(decorate),
    isContrib = kind === 'contributions'
  let cols = isContrib
    ? { ...splitCols }
    : {
        period_start: '日期',
        [ids[kind]]: 'XData ID',
        display_name: '名称',
        ...(kind === 'screeners' ? screen : prod),
      }
  if (kind === 'collection-clients')
    Object.assign(cols, { total_size_bytes: '上传字节', latest_committed_at: '最近提交' })
  if (isContrib) delete cols.collection_task_id
  if (kind !== 'screeners') cols.period_start = b.basis === 'captured' ? '采集日' : '上传日'
  let hint =
    kind === 'screeners'
      ? '按筛选与抽检事件时间统计，内容时长不代表工时。'
      : isContrib
        ? '占比以同日同设备的全体贡献为分母，包含未归属。'
        : '点击拆分查看逐任务的设备与人员明细。'
  el.innerHTML = `<header><p class="muted">${hint}</p><div class="toolbar"><button data-raw>上游 CSV</button>${!demo || ['collectors', 'contributions'].includes(kind) ? '<button data-zip>按日 ZIP</button>' : ''}</div></header><div id="groups"></div><div id="rows"></div>`
  if (cloud || user.readOnly) el.querySelector('.toolbar').remove()
  if (isContrib) {
    let groups = new Map()
    for (let r of list) {
      let id = r.period_start + ' · ' + r.client_id
      if (!groups.has(id)) groups.set(id, [])
      groups.get(id).push(r)
    }
    el.querySelector('#groups').innerHTML = `<div class="grid">${[...groups]
      .slice(0, 6)
      .map(
        ([id, rs]) =>
          `<div class="panel"><h3>${esc(id)}</h3>${rs.map((r) => `<div class="rowitem"><header><span>${esc(r.person)}</span><small>上传 ${r.upShare} · 通过 ${r.passShare}</small></header><div class="bar"><i style="width:${r.upShare === '—' ? '0%' : r.upShare}"></i></div></div>`).join('')}</div>`,
      )
      .join('')}</div>`
  }
  for (let n of el.querySelectorAll('[data-raw],[data-zip]'))
    bindButton(n, async () => {
      let daily = n.hasAttribute('data-zip')
      let response = await request(`${base}/${b.id}/export/${kind}?daily=${daily}`, {})
      download(`${kind}-${b.start}-${b.end}.${daily ? 'zip' : 'csv'}`, await response.blob())
    })
  table(
    el.querySelector('#rows'),
    list,
    cols,
    kind === 'screeners' ? undefined : () => button('drill', '拆分'),
    (_, r) => {
      let target = modal(
        r.period_start + ' · ' + (r.display_name || '未归属') + ' · 单任务设备日占比',
        '',
      )
      target.closest('dialog').style.width = 'min(1150px,95vw)'
      let match = d.split.filter(
        (x) =>
          x.period_start === r.period_start &&
          (isContrib
            ? x.client_id === r.client_id && x.contribution.identity_id === r.contribution.identity_id
            : kind === 'collectors'
              ? x.contribution.identity_id === r.identity_id
              : x[ids[kind]] === r[ids[kind]]),
      )
      showRows(target, match.map(decorate), { ...splitCols, period_start: cols.period_start })
    },
  )
}
function estimate(el, d, b, demo) {
  let tasks = [...new Map(d.reports.tasks.map((r) => [r.collection_task_id, r.display_name]))]
  el.innerHTML = `<p>仅模拟按任务通过时长计价，按人跨设备合并后一次舍入到分。未归属不计入，待筛结果可能变化。此处不写入工资单。</p><form class="stack"><div class="grid">${tasks.map(([id, n]) => `<label>${esc(n)} · ${esc(id)}（分 / 小时）<input type="number" min="0" max="10000000" step="1" name="${esc(id)}" value="${demo ? { 61: 3000, 62: 4500 }[id] || '' : ''}"></label>`).join('')}</div><header><small>${demo ? '当前单价为交付包虚构样例。' : '留空的单价将标记为缺失。'}</small><button class="primary">模拟试算</button></header></form><div></div>`
  el.querySelector('form').onsubmit = async (e) => {
    e.preventDefault()
    let rates = Object.fromEntries(
      [...new FormData(e.target)].filter(([, v]) => v !== '').map(([k, v]) => [k, +v]),
    )
    let r = await api(base + '/' + b.id + '/trial', rates)
    table(
      el.lastChild,
      r.map((x) => ({
        ...x,
        amount: x.cents == null ? '待核' : (x.cents / 100).toFixed(2),
        reason: x.errors.join('、') || '—',
      })),
      { identity: '人员 ID', numerator: '毫秒 × 分/小时', amount: '模拟金额（元）', reason: '异常' },
      () => button('lines', '计算过程'),
      (_, x) =>
        showRows(modal('批次 #' + b.id + ' · ' + x.identity, ''), x.lines, {
          day: '日期',
          task: '任务',
          client: '设备',
          ms: '严格 ms',
          rate: '分/小时',
        }),
    )
  }
}
function review(el, d, b) {
  const r = d.review,
    locked = !!b.import_id
  const external = []
  for (let [k, field] of Object.entries(ids)) {
    if (k === 'screeners') continue
    let values = new Map(
      d.reports[k].filter((x) => x[field] != null).map((x) => [x[field], x.display_name]),
    )
    for (let [id, name] of values) {
      let links = d.links.filter(
        (x) => x.kind === k && x.external === id && x.end >= b.start && x.start <= b.end,
      )
      for (let link of links.length ? links : [{}])
        external.push({
          kind: k,
          label: names[k],
          id,
          name,
          link,
          local: d.targets[k].find((i) => i.id === link.local_id)?.name || '未绑定',
          start: link.start,
          end: link.end,
        })
    }
  }
  el.innerHTML = `<h3>身份与资产映射</h3><small>按 ID 和有效日期绑定。客户端是安装实例，换机时需调整映射。${locked ? '此处保留导入时的映射。' : ''}</small><div id="links"></div><div id="approve" class="stack"></div>`
  table(
    el.querySelector('#links'),
    external,
    { label: '类型', id: '外部 ID', name: '名称', local: '本地对象', start: '起始', end: '截止' },
    locked || user.readOnly
      ? undefined
      : (r) => button('add', '绑定') + (r.link.id ? button('remove', '撤回') : ''),
    async (action, row) => {
      if (action === 'remove') {
        if (confirm('撤回此映射？已导入的批次不变。')) {
          await api(base + '/links/' + row.link.id + '/revoke', {})
          refresh()
        }
        return
      }
      let box = modal(
        '绑定 ' + row.label + ' · ' + row.id,
        `<form class="stack"><label>DCMS 对象<select required name="local_id"><option value="">选择已核实的对象</option>${options(Object.fromEntries(d.targets[row.kind].map((x) => [x.id, x.name + ' #' + x.id])))}</select></label><label>生效日<input required name="start" type="date" value="${b.start}"></label><label>截止日<input required name="end" type="date" value="${b.end}"></label><button class="primary">保存映射</button></form>`,
      )
      box.firstChild.onsubmit = async (e) => {
        e.preventDefault()
        e.submitter.disabled = true
        try {
          await api(base + '/' + b.id + '/links', {
            kind: row.kind,
            external: row.id,
            ...Object.fromEntries(new FormData(e.target)),
          })
          box.close()
          refresh()
        } finally {
          e.submitter.disabled = false
        }
      }
    },
  )
  let section = el.querySelector('#approve')
  if (locked) {
    section.innerHTML = `<a href="#quality">成绩批次 #${b.import_id} · ${b.revoked ? '已撤销' : '已导入'} · 复核人 #${b.reviewer} · ${esc(b.reviewed)}</a>`
    return
  }
  section.innerHTML = `<h3>导入前检查 · ${r.days} 个可匹配人日</h3><p>按采集日替换完整人日成绩。待筛只暂算，缺排班不结算。未归属保留在云端报表。试算单价不参与 DCMS 核算。</p><div id="issues"></div><div id="preview"></div>${[...r.blocks, ...r.warnings].map((x) => `<p class="muted">${esc(x)}</p>`).join('')}<header><small>待筛 ${r.pending} 条 · 未归属 ${r.orphan} 行</small><button id="commit" class="primary" ${r.blocks.length ? 'disabled' : ''}>确认导入成绩</button></header>`
  if (r.issues.length)
    showRows(section.querySelector('#issues'), r.issues, {
      line: '行',
      day: '日期',
      identity: '人员',
      task: '任务',
      client: '设备',
      reason: '异常',
    })
  if (r.preview.length)
    showRows(
      section.querySelector('#preview'),
      r.preview.map((x) => ({ ...x, ...x.ms })),
      {
        line: '行',
        day: '日期',
        name: '采集员',
        device_id: '主机',
        task_id: '任务',
        match: '班表',
        uploaded: '上传 ms',
        strict: '严格 ms',
        ignored: '忽略触觉 ms',
        pending: '待筛',
      },
    )
  if (user.readOnly) return section.querySelector('#commit').remove()
  bindButton(section.querySelector('#commit'), async () => {
    if (
      !confirm(
        `复核批次 #${b.id}，导入 ${r.days} 个人日，排除 ${r.orphan} 行未归属记录，替换 ${r.warnings.length} 个已有成绩人日。确认继续？`,
      )
    )
      return
    let x = await api(base + '/' + b.id + '/import', {
      confirm: true,
      exclude_orphans: true,
      replace: true,
      token: r.token,
    })
    toast('已写入成绩批次 #' + x.id + '，待核 ' + x.issues + ' 个人日')
    refresh()
  })
}
function trace(el, d, b) {
  el.innerHTML = `<p>${b.previous ? '对比同范围上批 #' + b.previous + '，贡献变更 ' + d.changes.length + ' 行' : '无同范围历史批次'}</p><div id="changes"></div><h3>请求与 SHA-256 校验</h3><div id="pages"></div>`
  if (d.changes?.length)
    table(
      el.querySelector('#changes'),
      d.changes,
      { day: '日期', task: '任务', client: '设备', person: '人员' },
      () => button('view', '变更前后'),
      (_, x) =>
        modal('前 → 后', '<pre class="prose">' + esc(JSON.stringify(x.change, null, 2)) + '</pre>'),
    )
  table(
    el.querySelector('#pages'),
    d.pages,
    { seq: '序号', path: '上游路径', digest: '摘要' },
    () => button('view', '条件'),
    (_, x) =>
      modal('请求条件', '<pre class="prose">' + esc(x.params) + '<br>' + esc(x.digest) + '</pre>'),
  )
}
export async function render(page, el) {
  if (user.cloudScene) {
    const { cloudWorkspace } = await import('./cloud.js')
    return cloudWorkspace(el, showSnapshot, names)
  }
  if (user.demo) {
    const online = location.hash === '#xdata?cloud'
    el.innerHTML =
      '<div class="toolbar cloud-mode"><a class="btn ' +
      (online ? '' : 'primary') +
      '" href="#xdata">本地样例</a><a class="btn ' +
      (online ? 'primary' : '') +
      `" href="#xdata?cloud">登录云平台 · ${user.readOnly ? '查看批次' : '拉取与导出'}</a></div><div class="stack" id="xd-workspace"></div>`
    el = el.querySelector('#xd-workspace')
    if (online) {
      const { cloudWorkspace } = await import('./cloud.js')
      return cloudWorkspace(el, showSnapshot, names)
    }
  }
  el.innerHTML = '<div class="loading">正在检查场景授权…</div>'
  let info = await api(base)
  if (info.mode === 'off') {
    el.innerHTML =
      '<section class="panel stack"><h2>本场地尚未配置 XData</h2><p>请在服务器设置 XDATA_ORIGIN、XDATA_BINDINGS、XDATA_USERNAME、XDATA_PASSWORD 及 XDATA_LIVE。账号需要 analytics.read 权限。</p><a href="#quality">继续使用文件导入</a></section>'
    return
  }
  let demo = info.mode === 'sample',
    b = info.history.find((x) => x.id === state().batch) || info.history[0]
  el.innerHTML = `<section class="panel stack"><header><div class="toolbar"><h2>XData · ${esc(info.name)}</h2><span class="badge">场景 ${esc(info.scene)}</span></div><small>${demo ? '仅使用本地合成响应 · 不连接云平台' : '服务端只读连接 · 上海业务日'}</small></header>
 <form id="pull" class="toolbar"><label>开始日期<input name="start" type="date" ${demo ? 'readonly' : ''} value="${demo ? '2026-10-26' : b?.start || today()}" required></label><label>结束日期<input name="end" type="date" ${demo ? 'readonly' : ''} value="${demo ? '2026-10-27' : b?.end || today()}" required></label>
 <label>归属口径<select name="basis"><option value="captured">采集日</option>${demo ? '' : `<option value="uploaded" ${b?.basis === 'uploaded' ? 'selected' : ''}>上传日（核对）</option>`}</select></label>
 <label>截止时间（可选）<input name="cutoff" placeholder="默认取云端时间" ${demo ? 'value="2026-10-29T00:00:00Z" readonly' : ''}></label><button class="primary">${demo ? '同步样例' : '拉取并对账'}</button></form>
 <small>每批最多 31 天。同步只创建候选批次，待财务核对后才能写入成绩。</small></section><div id="current" class="stack"></div>`
  const pull = el.querySelector('#pull')
  if (user.readOnly) {
    pull.nextElementSibling.textContent = '只读模式 · 可查阅历史批次及映射。'
    pull.remove()
  } else
    pull.onsubmit = async (e) => {
      e.preventDefault()
      let btn = e.submitter,
        old = btn.textContent
      btn.disabled = true
      btn.textContent = '正在对账…'
      try {
        let data = await api(base + '/sync', Object.fromEntries(new FormData(e.target)))
        keep({ batch: data.id, tab: 'contributions' })
        if (data.duplicate) toast('内容与截止时间相同，已打开原批次')
        refresh()
      } finally {
        btn.disabled = false
        btn.textContent = old
      }
    }
  let main = el.querySelector('#current')
  if (!b) {
    main.innerHTML =
      '<section class="panel empty">还没有同步批次。首次同步将核对任务、人员、设备和筛选员日报。</section>'
    return
  }
  main.innerHTML = `<div class="toolbar"><select aria-label="批次">${options(Object.fromEntries(info.history.map((x) => [x.id, `#${x.id}　${x.start} 至 ${x.end} · ${x.basis === 'captured' ? '采集日' : '上传日'} · ${x.revoked ? '已撤销' : x.status}`])), b.id)}</select><small>截止 ${esc(b.cutoff || '—')} · 操作人 #${b.actor}</small></div><div class="stack" id="snapshot">读取快照…</div>`
  main.querySelector('select').onchange = (e) => {
    keep({ batch: +e.target.value })
    refresh()
  }
  let d = await api(base + '/' + b.id),
    body = main.querySelector('#snapshot')
  if (d.error) {
    body.innerHTML = `<div class="panel stack"><h2>同步失败 · 未写入成绩</h2><p>${esc(d.error)}</p><div></div></div>`
    trace(body.querySelector('div div'), { ...d, changes: [] }, b)
    return
  }
  showSnapshot(body, d, b, demo)
}
function dailyTotals(el, d, b) {
  const groups = new Map()
  for (let t = Date.parse(b.start); t <= Date.parse(b.end); t += 86400000) {
    groups.set(new Date(t).toISOString().slice(0, 10), [])
  }
  for (const row of d.reports.tasks) groups.get(row.period_start).push(row)
  const days = [...groups].map(([day, records]) => {
    const sum = (k) => records.reduce((total, row) => total + Number(row[k]), 0)
    const duration = (k) => {
      const values = records.map((x) => x[k]).filter((v) => v != null)
      if (records.length && !values.length) return null
      return values.reduce((total, value) => total + BigInt(value), 0n).toString()
    }
    const uploadMs = duration('uploaded_duration_ms'),
      passedMs = duration('passed_duration_ms')
    const missing = sum('uploaded_duration_missing_count') + sum('passed_duration_missing_count')
    const uploaded = sum('uploaded_count'),
      screened = sum('screened_count'),
      passed = sum('passed_count')
    return {
      day,
      uploaded,
      screened,
      pending: uploaded - screened,
      passed,
      upload: hours(uploadMs),
      strict: hours(passedMs),
      effective: missing ? '待核' : pct(passedMs, uploadMs),
      rate: pct(passed, screened),
      uploadMs,
      passedMs,
      status: missing ? '时长不完整' : !uploaded ? '无上传' : screened < uploaded ? '待筛' : '已筛完',
    }
  })
  el.innerHTML = '<small>按任务日报汇总，每天一行。待筛数据会随审核更新。</small><div></div>'
  table(el.lastChild, days, {
    day: b.basis === 'captured' ? '采集日' : '上传日',
    uploaded: '上传条数',
    screened: '已筛',
    pending: '待筛',
    passed: '严格通过条数',
    upload: '上传 h',
    strict: '严格 h',
    effective: '严格有效率',
    rate: '已筛通过率',
    uploadMs: '上传 ms',
    passedMs: '严格通过 ms',
    status: '状态',
  })
  if (!user.cloudScene) el.querySelector('[data-export]').textContent = '导出每日汇总 CSV'
}
function showSnapshot(body, d, b, demo, cloud = false) {
  if (user.cloudScene) body.classList.add('cloud-readonly')
  let a = d.totals.tasks,
    s = d.totals.screeners
  let tabs = {
    ...(cloud ? { daily: '每日汇总' } : {}),
    contributions: names.contributions,
    tasks: '任务',
    collectors: '采集员',
    'collection-clients': '设备',
    screeners: '筛选员',
    ...(can('pay') && !cloud && !user.readOnly ? { trial: '任务试算' } : {}),
    ...(can('pay') && !cloud ? { review: user.readOnly ? '查看映射' : '映射与导入' } : {}),
    trace: '对账追溯',
  }
  body.innerHTML = `<div class="meters">${metric('上传时长 · h', hours(a.uploaded_duration_ms), a.uploaded_count + ' 条 · 待筛 ' + (a.uploaded_count - a.screened_count) + ' 条')}${metric('严格通过 · h', hours(a.passed_duration_ms), a.passed_count + ' 条 · 已筛通过率 ' + pct(a.passed_count, a.screened_count))}${metric('抽检通过率', pct(s.sample_passed_count, s.sampled_count), '覆盖率 ' + pct(s.covered_count, s.screened_count) + ' · 缺时长 ' + s.screened_duration_missing_count + ' 条')}${metric('未归属贡献 · 行', d.reports.contributions.filter((x) => x.contribution.identity_id === null).length, d.pages.length + ' 份响应 · ' + d.split.length + ' 行分任务贡献')}</div>
 <section class="panel stack"><div class="toolbar" id="tabs">${Object.entries(tabs)
   .map(([k, v]) => `<button data-tab="${k}">${v}</button>`)
   .join('')}</div><div id="display" class="stack"></div></section>`
  let display = body.querySelector('#display')
  function show(tab) {
    if (!cloud) keep({ tab })
    body
      .querySelectorAll('[data-tab]')
      .forEach((btn) => btn.classList.toggle('primary', btn.dataset.tab === tab))
    if (tab === 'daily') return dailyTotals(display, d, b)
    if (tab === 'review') return review(display, d, b)
    if (tab === 'trial') return estimate(display, d, b, demo)
    if (tab === 'trace') return trace(display, d, b)
    showReport(display, d, b, tab, demo, cloud)
  }
  body.querySelectorAll('[data-tab]').forEach((btn) => (btn.onclick = () => show(btn.dataset.tab)))
  show(cloud ? 'daily' : tabs[state().tab] ? state().tab : 'contributions')
}
