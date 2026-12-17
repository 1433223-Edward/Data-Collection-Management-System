// Adapted from salary counter/weekly.html. Data comes only from the authenticated DCMS API.
const template = `<style>
:host{--ink:#142e39;--muted:#576e79;--line:#dce6e7;--paper:#f3f7f7;--sea:#007d72;--blue:#4064b6;--sand:#a05a10;--light:#e1f3ed}
*{box-sizing:border-box}:host{margin:0;background:var(--paper);color:var(--ink);font:15px/1.6 "Segoe UI","Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}
main,nav{max-width:1280px;width:94%;margin:auto}header{background:#102f39;color:white}nav,.row,.tools,.legend,.brand,.key{display:flex;align-items:center;gap:14px}nav,.row{justify-content:space-between}nav{min-height:76px;flex-wrap:wrap;padding:14px 0}.brand{font-weight:650;letter-spacing:1px;font-size:17px}.brand svg{width:37px;height:37px}.tools{flex-wrap:wrap;gap:8px}
select,button{font:inherit;cursor:pointer;border-radius:8px;border:1px solid #ffffff40;padding:8px 14px;color:white;background:#24444f}button:hover{background:#325566}
h1,h2,h3,p{margin:0}h1{font-size:clamp(26px,3.4vw,40px);letter-spacing:-.8px}h2{font-size:22px;letter-spacing:-.3px}h3{font-size:17px}.hint,small{color:var(--muted);font-size:13px}.kicker{color:var(--sea);font-size:13px;font-weight:bold;letter-spacing:1.3px}
.lead{padding:30px 0 22px;flex-wrap:wrap}.toggle{background:#dfe9e9;border-radius:11px;padding:4px;display:flex;gap:4px}.toggle button{border:0;background:transparent;color:var(--muted);font-weight:600;padding:9px 16px}.toggle button[aria-pressed=true]{background:white;color:var(--ink);box-shadow:0 1px 6px #16354418}
.metrics,.grid{display:grid;gap:16px}.metrics{grid-template-columns:repeat(4,1fr)}.grid{grid-template-columns:repeat(2,minmax(0,1fr))}.card{background:white;padding:23px 25px;border:1px solid var(--line);border-radius:16px;min-width:0}.metric{padding:20px 22px}.metric strong{display:block;font-size:clamp(26px,2.6vw,36px);letter-spacing:-.8px;line-height:1.5;margin:5px 0}.metric strong span{font-size:15px;margin-left:6px;letter-spacing:0}.metric:first-child{color:white;background:#10665f;border-color:#10665f}.metric:first-child small{color:#d4ece9}
.notice{margin:14px 0 22px;font-size:14px;color:#455e68;padding:9px 14px;border-left:3px solid #90b7b1;background:#e9f1f0}.section{margin:30px 0 12px;align-items:baseline;flex-wrap:wrap}.section b{font-size:14px;color:var(--sea);margin-right:12px}.legend{gap:18px;flex-wrap:wrap;color:var(--muted);font-size:13px;margin:12px 0 14px}.key{gap:7px}.key i{height:10px;width:10px;display:inline-block;border-radius:3px}.a{background:var(--blue)}.b{background:var(--sea)}.soft{background:#bdd2d6}.tier{padding:10px 0 15px;border-top:1px solid #edf1f3}.tier label{font-size:14px;font-weight:600}.barrow{display:grid;grid-template-columns:27px minmax(40px,1fr) 117px;gap:9px;align-items:center;font-size:13px;color:var(--muted);margin-top:5px}.track{height:10px;border-radius:4px;background:#edf2f3;overflow:hidden}.track i{display:block;height:100%;border-radius:4px}.barrow strong{text-align:right;color:var(--ink);font-size:14px}.subtle{margin-top:10px;color:var(--muted);font-size:13px}.pill{background:var(--light);color:#096459;padding:3px 10px;font-size:13px;border-radius:7px;font-weight:600;white-space:nowrap}
.sheet{overflow-x:auto;margin-top:12px}table{width:100%;border-collapse:collapse;font-size:14px;text-align:right;white-space:nowrap}th,td{padding:11px 13px;border-bottom:1px solid #e7eeee}th{background:#f2f6f6;color:var(--muted);font-weight:550;font-size:13px}td:first-child,th:first-child{text-align:left;font-weight:600}tr:last-child td{border-bottom:0}tr:hover td{background:#f5f9f9}.focus{color:var(--sea);font-weight:700}.card+.card.full,.grid+.full{margin-top:16px}.rank{display:inline-flex;align-items:center;gap:12px;justify-content:flex-end}.rank .track{width:90px;height:7px}.rank b{min-width:48px}.empty{text-align:center;color:var(--muted);padding:20px;background:var(--paper);border-radius:9px}
.callouts{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;margin-bottom:16px}.fact{padding:16px 20px;background:#e5f1ef;border-radius:13px}.fact b{display:block;font-size:19px;margin:4px 0}.fact span{color:var(--sea);font-size:13px;font-weight:bold}.fact:last-child{background:#e8eff9}.fact:last-child span{color:var(--blue)}
.daybars{display:flex;align-items:center;gap:10px;justify-content:flex-end}.daybars .track{width:110px;height:8px}.daybars b{min-width:54px}.device{background:#edf4f6;text-align:center!important;border:3px solid white;font-weight:600}.hit{background:#08766b;color:white}.blank{background:#f5f7f8;color:#89a0a7}.matrix tr:hover td.device{background:#e7eff2;color:var(--ink)}.matrix tr:hover td.hit{background:#075c56;color:white}.note{color:#775024;background:#fcf4e4;border-radius:9px;padding:12px 15px;font-size:14px;margin-top:14px}.notes{padding:25px 3px 40px;color:var(--muted);font-size:13px}.notes p{margin-top:6px}
@media(max-width:1030px){.metrics{grid-template-columns:repeat(2,1fr)}.card{padding:19px}.callouts{grid-template-columns:1fr}.daybars .track{width:65px}}
@media(max-width:750px){.grid{grid-template-columns:1fr}.tools,select{font-size:13px}.card{padding:15px}.metrics,.grid{gap:10px}.metric strong{font-size:23px}.metric strong span{font-size:12px}.lead{padding:20px 0 15px}.toggle button{font-size:13px}.row{flex-wrap:wrap;gap:7px}.sheet{margin:10px -10px 0}.sheet th,.sheet td{padding:10px}.sheet :is(th,td):first-child{position:sticky;left:0;background:white;box-shadow:2px 0 4px #132c3910}h2{font-size:20px}h3{font-size:16px}}
@media print{:host{background:white;font-size:12px;print-color-adjust:exact;-webkit-print-color-adjust:exact}main,nav{width:100%}.tools,.toggle{display:none}header{background:white;color:var(--ink)}nav{min-height:45px}.card,.callouts,.tier,tr{break-inside:avoid}.card{padding:12px}.metrics{grid-template-columns:repeat(4,1fr)}.grid{grid-template-columns:repeat(2,minmax(0,1fr))}.metric strong{font-size:22px}.sheet{overflow:visible}.daybars .track,.rank .track{display:none}td,th{padding:5px;font-size:11px}.barrow{grid-template-columns:22px auto 105px}.section{break-after:avoid}.lead{padding:10px 0}.matrix{white-space:normal;table-layout:fixed}.matrix td,.matrix th{overflow-wrap:anywhere}@page{size:A4 landscape;margin:10mm}}
.scope{display:flex;align-items:center;gap:4px;background:#09252f;border-radius:9px;padding:4px}.scope a{color:#c5dadd;font-weight:600;padding:7px 14px;text-decoration:none;border-radius:6px}.scope a[aria-current=page]{background:#d4f6e9;color:#075448}.scope a:hover{color:white;background:#41616c}.scope a[aria-current=page]:hover{color:#075448;background:#d4f6e9}
.meta{margin-top:6px;font-size:12px;color:var(--muted)}.meta a{color:#07635e;margin-left:10px}.status{color:#84501a;background:#fff2dc;padding:3px 8px;border-radius:6px;font-size:12px}.status.done{color:#09675c;background:#e1f3ed}.metric .hint{font-weight:500}.metric small{display:block}.notice strong{color:var(--ink)}.card .sheet+small{display:block;margin-top:6px}
@media(max-width:750px){.scope{font-size:13px}.scope a{padding:6px 12px}.metric{padding:14px 10px}.metric strong{font-size:clamp(18px,4.7vw,23px)}.metric strong span{font-size:11px;margin-left:4px}.tools select{max-width:100%}.metric small{font-size:12px}}
@media print{.scope,.meta a{display:none}.sheet th,.sheet td{white-space:nowrap;padding:4px 6px}.callouts{grid-template-columns:repeat(3,minmax(0,1fr))}.section{margin-top:14px}}
.machines .detail{margin-top:22px;padding-top:18px;border-top:1px solid var(--line);flex-wrap:wrap}.machines select{padding:6px 10px;background:#f1f6f6;color:var(--ink);border:1px solid var(--line);font-size:14px}.machines .sheet,.card:has(.daybars) .sheet{max-height:520px;overflow:auto}.machines thead,.card:has(.daybars) thead{position:sticky;top:0;z-index:2}.machines td:first-child,.machines th:first-child{position:sticky;left:0;background:white;z-index:1}.machines .near{background:#cde8de;color:#186956}.machines label{font-size:14px;cursor:pointer}.machines td,.machines th{padding:8px 10px}.machines{margin-top:16px}.machines .matrix th{text-align:center}.machines .matrix th:first-child{text-align:left}.machines .matrix th:last-child{text-align:right}
@media print{.machines .sheet,.card:has(.daybars) .sheet{max-height:none;overflow:visible}.machines .tools{display:flex}.machines{break-inside:auto}}

:host{display:block;min-width:0;max-width:100%;border-radius:14px;overflow:hidden;color-scheme:light}main{padding-bottom:18px}select{max-width:100%}.card,.tools,.filter,main,.row>div{min-width:0}.tools,.filter,.row{flex-wrap:wrap}nav a{cursor:pointer}.scope a{white-space:nowrap}svg{max-width:100%} @media(max-width:680px){.card{overflow:auto}header .tools{width:100%}.filter input{min-width:0}.metrics{grid-template-columns:repeat(2,minmax(0,1fr))}select{font-size:12px}.tools{gap:5px}}</style>
<header><nav><div class="brand"><svg viewBox="0 0 40 40" aria-hidden="true"><rect width="40" height="40" rx="11" fill="#68d8bc"/><path d="M8 20h4l3-9 5 18 4-14 3 8 2-3h4" stroke="#123c42" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" fill="none"/></svg>触觉采集运营周报</div>
<div class="scope" aria-label="周报范围"><a href="#" id="all">总览</a><a href="#" id="approved">仅审核完成</a></div>
<div class="tools"><select id="period" aria-label="查看周期"></select><button id="print">打印 / 存为 PDF</button></div></nav></header>
<main><div class="row lead"><div><div class="kicker" id="date"></div><h1 id="heading"></h1><div class="meta"><span id="stamp"></span></div></div>
<div class="toggle" role="group" aria-label="工资口径"><button data-mode="0">A　仅通过</button><button data-mode="1">B　触觉补计 80%</button></div></div>
<div id="report" aria-live="polite"></div></main>
`
export function mount(root, payload, approved = false, initial = { mode: 'B' }) {
  root.innerHTML = template

  const data = approved ? payload.approved : payload.weekly
  root.getElementById('print').onclick = () => window.print()
  const selector = root.getElementById('period')
  const bands = ['低于 10 元', '10 至不足 15 元', '15 元及以上']
  const fmt = (value, digits = 2) =>
    value == null
      ? '—'
      : Number(value).toLocaleString('zh-CN', {
          minimumFractionDigits: digits,
          maximumFractionDigits: digits,
        })
  const pct = (value) => (value == null ? '—' : fmt(value, 1) + '%')
  const cash = (value) => '¥' + fmt(value)
  const escapeText = (value) =>
    String(value).replace(
      /[&<>"']/g,
      (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char],
    )
  const sum = (values) => values.reduce((total, value) => total + (value ?? 0), 0)
  const short = (date) => date.slice(5).replace('-', '/')
  const dayName = (date) =>
    short(date) + ' 周' + '日一二三四五六'[new Date(date + 'T00:00:00Z').getUTCDay()]
  const label = (text, style) => `<span class="key"><i class="${style}"></i>${text}</span>`
  const track = (value, limit, style) =>
    `<span class="track"><i class="${style}" style="width:${limit ? Math.min(100, (100 * value) / limit) : 0}%"></i></span>`
  const metric = (title, value, unit, note) =>
    `<div class="card metric">${title}<strong>${value}<span>${unit}</span></strong><small>${note}</small></div>`
  const section = (number, title, extra) =>
    `<div class="row section"><h2><b>${number}</b>${title}</h2><span class="hint">${extra}</span></div>`
  const table = (columns, rows, style = '') =>
    `<div class="sheet"><table class="${style}"><thead><tr>${columns.map((name) => '<th>' + name + '</th>').join('')}</tr></thead><tbody>${rows.join('')}</tbody></table></div>`
  const bar = (name, value, limit, caption, style) =>
    `<div class="barrow">${name}${value == null ? '<span></span>' : track(value, limit, style)}<strong>${caption}</strong></div>`
  const approvedOnly = data.approvedOnly

  const current = root.getElementById(approvedOnly ? 'approved' : 'all')
  const alternate = root.getElementById(approvedOnly ? 'all' : 'approved')
  current.setAttribute('aria-current', 'page')
  current.onclick = (e) => e.preventDefault()
  root.getElementById('heading').textContent = approvedOnly ? '已审核人员薪资与录制' : '薪资与录制总览'
  root.getElementById('stamp').textContent = '生成于 ' + data.generated
  const params = new URLSearchParams(initial)
  let mode = params.get('mode') === 'B' ? 1 : 0
  function charts(period) {
    const samples = period.charts
    const versions = period.versions.map((pair) => pair[mode])
    const limit = Math.max(
      1,
      ...versions.flatMap((version) => version.bands.map((group) => group.mean ?? 0)),
    )
    const distribution = bands
      .map(
        (name, index) =>
          `<div class="tier"><label>${name}</label>${samples
            .map((sample, code) => {
              const size = sample.bands[index].count
              return bar(
                'AB'[code],
                size,
                sample.count,
                sample.count ? size + ' 人　' + pct((size * 100) / sample.count) : '无样本',
                code ? 'b' : 'a',
              )
            })
            .join('')}</div>`,
      )
      .join('')
    const comparison = bands
      .map((name, index) => {
        const pair = versions.map((version) => version.bands[index])
        const delta = pair.some((item) => !item.count) ? null : pair[1].mean - pair[0].mean
        return `<div class="tier"><div class="row"><label>${name}</label><small>${delta == null ? '样本不足' : '差额 ' + (delta > 0 ? '+' : '') + fmt(delta)}</small></div>${pair.map((item, code) => bar('V' + (code + 1), item.mean, limit, item.count ? fmt(item.mean) + '（' + item.count + '人）' : '无样本', code ? 'b' : 'a')).join('')}</div>`
      })
      .join('')
    return `<div class="grid"><div class="card"><div class="row"><h3>时薪三档分布</h3><span class="pill">${samples[0].count} 人可计时</span></div><div class="legend">${label('A 仅通过', 'a')}${label('B 补计后', 'b')}</div>${distribution}<p class="hint">每人按周期内可配对工资合计除以对应到场总小时，再分档。</p></div>
  <div class="card"><div class="row"><h3>V1 与 V2 档内平均时薪</h3><span class="pill">口径 ${'AB'[mode]}　元/小时</span></div><div class="legend">${versions.map((sample, idx) => label('V' + (idx + 1) + '　' + sample.count + ' 人　整体 ' + fmt(sample.overall), idx ? 'b' : 'a')).join('')}</div>${comparison}<p class="hint">各档为个人时薪的算术平均。两个版本的人员和排班不同，差额不能直接归因于方案调整。</p></div></div>`
  }
  function employeeTable(period) {
    const staff = [...period.people].sort(
      (left, right) => (right.hourly[mode] ?? -1) - (left.hourly[mode] ?? -1),
    )
    const max = Math.max(1, ...staff.map((item) => item.hourly[mode] ?? 0))
    const rows = staff.map(
      (person) =>
        `<tr><td title="${escapeText(person.account)}">${escapeText(person.name)}</td><td><span class="status ${person.status === '已审完' ? 'done' : ''}">${escapeText(person.status)}</span></td><td class="focus"><div class="rank">${person.hourly[mode] == null ? '' : track(person.hourly[mode], max, 'b')}<b>${fmt(person.hourly[mode])}</b></div></td><td>${cash(person.pay[mode])}</td><td>${person.count}</td><td>${person.mins ? fmt(person.mins / 60) : '—'}</td><td>${fmt(person.upload)}</td><td>${fmt(person.valid[mode])}</td><td>${pct(person.rates[mode])}</td><td>${pct(person.use)}</td></tr>`,
    )
    return `<div class="card full"><div class="row"><h3>员工时薪与工作量</h3><small>口径 ${'AB'[mode]}，按时薪降序</small></div>${rows.length ? table(['人员', '审核状态', '时薪（元）', '工资', '天数', '到场 h', '录制 h', '有效 h', '有效率', '录制 / 到场'], rows) : '<div class="empty">本周期没有符合当前范围的计薪人员</div>'}<p class="subtle">未提供到场时长的记录保留工资，不计入时薪和录制占比。有效率为有效时长占录制时长的比例。</p></div>`
  }
  function operations(days) {
    const peak = (field) =>
      days
        .filter((day) => day[field] > 0 || (day[field] === 0 && field === 'utilization'))
        .sort((left, right) => right[field] - left[field])[0]
    const busiest = peak('minutes'),
      best = peak('utilization'),
      most = peak('upload')
    const fact = (title, day, value, hint) =>
      `<div class="fact"><span>${title}</span><b>${day ? dayName(day.date) + '　' + value : '暂无数据'}</b><small>${hint}</small></div>`
    const maxHours = Math.max(1, ...days.map((day) => day.minutes / 60))
    const maxUpload = Math.max(1, ...days.map((day) => day.upload || 0))
    const cell = (value, limit, color) =>
      value == null
        ? '—'
        : `<div class="daybars">${track(value, limit, color)}<b>${fmt(value)}</b></div>`
    const rows = days.map(
      (day) =>
        `<tr><td>${dayName(day.date)}${day.stopped ? ' · 停产' : ''}${day.restricted ? ' *' : ''}</td><td>${day.planned || '—'}</td><td>${day.shifts || '—'}</td><td>${cell(day.minutes ? day.minutes / 60 : null, maxHours, 'soft')}</td><td>${cell(day.upload, maxUpload, 'a')}</td>${approvedOnly ? '' : `<td>${fmt(day.paidUpload)}</td>`}<td>${day.matched ? fmt(day.measured) : '—'}</td><td class="focus">${pct(day.utilization)}</td><td>${day.cost ? cash(day.cost[mode]) : '—'}</td></tr>`,
    )
    return `<div class="callouts">
    ${fact('排班最满', busiest, fmt((busiest?.minutes || 0) / 60, 1) + ' 人时', busiest ? busiest.planned + ' 人，合计 ' + busiest.shifts + ' 个排班时段' : '未提供到场时长')}
    ${fact('录制占比最高', best, pct(best?.utilization), best ? '匹配到 ' + best.matched + ' 人，录制 ' + fmt(best.measured) + ' 小时' : '缺少可配对记录')}
    ${fact('录制总量最高', most, fmt(most?.upload) + ' h', approvedOnly ? '已审完人员当天计薪录制' : '当日现场人员录制合计')}
    </div><div class="card"><div class="row"><h3>每天排班与实际录制</h3><small>排班按人时，录制按小时，工资按 ${'AB'[mode]} 计算</small></div>
    ${table(['日期', '排班人数', '时段数', '排班人时', ...(approvedOnly ? ['计薪录制'] : ['全部录制', '计薪录制']), '配对录制', '录制 / 到场', '计薪金额'], rows)}
    <p class="subtle">${approvedOnly ? '排班、录制与工资均只统计本周期已审完人员的计薪记录。' : '全部录制含已排除和待核人员的上传，计薪录制对应工资表。排班人时不含明确排除的记录。'}录制占比仅计算同日有到场时长和录制数据的记录。</p>
    ${days.some((day) => day.restricted) ? '<p class="subtle">* 导出设置了人员筛选，实际录制量可能不完整。</p>' : ''}</div>`
  }
  let deviceMonth = '',
    deviceId = '',
    hitsOnly = false
  function devices(days) {
    const ids = [...new Set(days.flatMap((day) => Object.keys(day.devices)))].sort()
    const live = days.filter((day) => !day.stopped)
    const known = live.flatMap((day) => Object.values(day.devices))
    const hits = (hours) => hours.filter((h) => h >= 8).length
    if (!ids.length)
      return '<div class="card full"><h3>单台设备录制满 8 小时</h3><p class="note">本周期缺少逐台设备记录。请核对所选采集日的云端快照。</p></div>'
    const months = [...new Set(days.map((day) => day.date.slice(0, 7)))]
    if (!months.includes(deviceMonth))
      deviceMonth = (live.filter((d) => Object.keys(d.devices).length).at(-1) || days.at(-1)).date.slice(
        0,
        7,
      )
    if (!ids.includes(deviceId)) deviceId = ''
    const summary = ids.map((id) => {
      const h = live.flatMap((day) => (Object.hasOwn(day.devices, id) ? [day.devices[id]] : []))
      const n = hits(h)
      return (
        '<tr><td>' +
        escapeText(id) +
        '</td><td>' +
        h.length +
        '</td><td class="focus">' +
        n +
        '</td><td><div class="rank">' +
        track(n, h.length, 'b') +
        '<b>' +
        pct(h.length ? (n * 100) / h.length : null) +
        '</b></div></td><td>' +
        fmt(h.length ? sum(h) : null) +
        '</td><td>' +
        fmt(h.length ? sum(h) / h.length : null) +
        '</td><td>' +
        fmt(h.length ? Math.max(...h) : null, 3) +
        '</td></tr>'
      )
    })
    const options = (items, selected) =>
      items
        .map(
          ([value, text]) =>
            '<option value="' +
            escapeText(value) +
            '"' +
            (value === selected ? ' selected' : '') +
            '>' +
            escapeText(text) +
            '</option>',
        )
        .join('')
    const monthStats = new Map(months.map((m) => [m, 0]))
    live.forEach((day) => {
      const m = day.date.slice(0, 7)
      monthStats.set(m, monthStats.get(m) + hits(Object.values(day.devices)))
    })
    const columns = deviceId ? [deviceId] : ids
    const detail = days
      .filter((day) => day.date.startsWith(deviceMonth))
      .map((day) => {
        const cells = columns.map((id) => (Object.hasOwn(day.devices, id) ? day.devices[id] : null))
        const n = hits(cells)
        if (hitsOnly && !n) return ''
        const available = cells.filter((h) => h != null)
        const body = cells
          .map(
            (h) =>
              '<td class="device ' +
              (h == null ? 'blank' : h >= 8 ? 'hit' : h >= 6 ? 'near' : '') +
              '" title="' +
              (h == null ? '未上报' : h + ' 小时') +
              '">' +
              (h == null ? '—' : fmt(h, 3)) +
              '</td>',
          )
          .join('')
        return (
          '<tr><td>' +
          dayName(day.date) +
          '</td>' +
          body +
          '<td>' +
          (day.stopped ? '停产' : available.length ? n + ' / ' + available.length : '未上报') +
          '</td></tr>'
        )
      })
      .filter(Boolean)
    return (
      '<div class="card full machines"><div class="row"><h3>单台设备录制满 8 小时</h3><span class="pill">' +
      (known.length ? hits(known) + ' 次达标 / ' + known.length + ' 个已知生产设备日' : '暂无生产记录') +
      '</span></div>' +
      '<p class="subtle">仅统计现场名单内的设备贡献 · 达标率按单台已报生产日计算。停产日和缺报不进分母。</p>' +
      table(['设备', '已报天数', '达标天数', '达标率', '累计 h', '日均 h', '最高 h'], summary) +
      '<div class="row detail"><h3>逐日明细</h3><div class="tools"><select aria-label="设备月份" id="devMonth">' +
      options(
        [...monthStats].map(([m, n]) => [m, m + ' · 全部设备 ' + n + ' 次达标']),
        deviceMonth,
      ) +
      '</select><select aria-label="选择设备" id="devId">' +
      options([['', '全部设备'], ...ids.map((id) => [id, id])], deviceId) +
      '</select><label><input type="checkbox" id="devHits" ' +
      (hitsOnly ? 'checked' : '') +
      '> 只看达标日</label></div></div>' +
      '<p class="subtle">仅显示所选周期与月份的交集 · 深绿 ≥ 8 h，浅绿 6 至不足 8 h，横线为缺报。按原始时长判定，悬停可看精确值。</p>' +
      (detail.length
        ? table(['日期', ...columns.map(escapeText), '达标 / 已报'], detail, 'matrix')
        : '<p class="empty">所选条件下没有达标日</p>') +
      '</div>'
    )
  }
  function initMachines(days) {
    const area = root.getElementById('machines')
    if (!area) return
    area.innerHTML = devices(days)
    area.onchange = (event) => {
      const input = event.target
      if (input.id === 'devMonth') deviceMonth = input.value
      if (input.id === 'devId') deviceId = input.value
      if (input.id === 'devHits') hitsOnly = input.checked
      initMachines(days)
      root.getElementById(input.id)?.focus({ preventScroll: true })
    }
  }
  function render() {
    const period = data.periods[Number(selector.value)]
    const labelMode = 'AB'[mode]
    const samples = period.charts[mode]
    const present = period.days.filter((day) => day.upload != null)
    const full = selector.selectedIndex === data.periods.length - 1
    const done = period.paid - period.pending - period.unknown
    const hours = period.valid[mode]
    const rawUpload = sum(present.map((day) => day.upload))
    const measured = period.timedCount
    const costPerHour = hours ? cash(period.total[mode] / hours) : '—'
    alternate.onclick = (e) => {
      e.preventDefault()
      mount(root, payload, !approved, { period: selector.value, mode: labelMode })
    }
    root.getElementById('date').textContent =
      (full ? '全部日期' : '自然周') +
      '　' +
      period.start +
      ' 至 ' +
      period.end +
      '　/　口径 ' +
      labelMode
    root
      .querySelectorAll('[data-mode]')
      .forEach((button) => button.setAttribute('aria-pressed', Number(button.dataset.mode) === mode))
    const notice = approvedOnly
      ? `仅纳入所选周期内<strong>所有应审日期均已审核完成</strong>的计薪人员。${period.paid} 人中有 ${samples.count} 人可计算时薪。${samples.count < 2 ? '可计时样本不足 2 人，暂不宜比较时薪分布。' : ''}`
      : `计薪人员中 <strong>${done} 人已审完</strong>，${period.pending} 人未审完，${period.unknown} 人审核情况未知。${period.held ? '另有 ' + period.held + ' 人日待核，尚未计薪。' : ''}${period.pending || period.unknown ? '待审记录按当前通过时长暂算，审核后工资可能变化。' : ''}`
    root.getElementById('report').innerHTML = `
    <div class="metrics">
      ${metric((approvedOnly ? '已审核工资 ' : '暂算工资 ') + labelMode, cash(period.total[mode]), '', period.paid + ' 人 · ' + period.count + ' 个计薪人日')}
      ${metric('加权平均时薪', fmt(samples.overall), '元/小时', samples.count + ' 人有到场时长 · ' + measured + ' 个计时人日')}
      ${metric('计薪录制时长', fmt(period.upload), '小时', approvedOnly ? '仅计已审完人员的录制' : '原始上传 ' + fmt(rawUpload) + ' 小时，未计薪 ' + fmt(rawUpload - period.upload) + ' 小时')}
      ${metric('有效时长 ' + labelMode, fmt(hours), '小时', '有效率 ' + pct(period.upload ? (hours * 100) / period.upload : null) + ' · 每有效小时 ' + costPerHour)}
    </div>
    <div class="notice">${notice}</div>
    ${section('01', '员工时薪', approvedOnly ? '仅审核完成 · 缺少到场时长的人员保留工资' : '所有已计薪人员 · 包含待审暂算')}
    ${charts(period)}${employeeTable(period)}
    ${section('02', approvedOnly ? '已审核人员每日排班与录制' : '每日排班、录制与工资', approvedOnly ? '按所选周期审核状态筛选' : '可对照工资表的每日明细与导入核对')}
    ${operations(period.days)}${approvedOnly ? '' : '<div id="machines"></div>'}
    <div class="notes"><b>统计说明</b><p>A 仅使用质检通过时长。B 额外计入因触觉问题排除时长的 80%。自 ${data.switch} 起采用 V2，之前为 V1。两种工资口径不能相加。</p>
    <p>工资仅含人员薪资。${approvedOnly ? '整台设备的运行数据无法按个人审核状态拆分，仅在总览中展示。' : '单机达标次数按设备和日期计数。'}缺失记录以“—”表示。已审核状态按所选周期逐人判断，分周筛选的人数和金额不一定能相加得到全期结果。</p>
    <p>来源为本机云端快照和现场排班。修改班次或更新成绩后，重新查询即可重算。</p></div>`
    if (!approvedOnly) initMachines(period.days)
  }
  data.periods.forEach((period, index) => {
    const prefix = index === data.periods.length - 1 ? '全期' : '周报'
    selector.add(new Option(prefix + '　' + period.start + ' 至 ' + period.end, index))
  })
  const requested = Number(params.get('period'))
  selector.selectedIndex =
    params.has('period') && Number.isInteger(requested) && data.periods[requested]
      ? requested
      : data.periods.length - 1
  selector.onchange = () => {
    deviceMonth = ''
    deviceId = ''
    hitsOnly = false
    render()
  }
  root.querySelectorAll('[data-mode]').forEach(
    (button) =>
      (button.onclick = () => {
        mode = Number(button.dataset.mode)
        render()
      }),
  )
  render()
}
