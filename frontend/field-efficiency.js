// Adapted from salary counter/efficiency.html. Data comes only from the authenticated DCMS API.
const template = `<style>
:host{--ink:#182e38;--note:#566e79;--line:#d8e3e3;--t:#007969;--b:#4967b0;--o:#bf6524;--bg:#f4f6f3;--lite:#e2f2eb}
*{box-sizing:border-box}:host{margin:0;color:var(--ink);background:var(--bg);font:14px/1.65 "Segoe UI","Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}main,header>div{width:min(1220px,94%);margin:auto}
header{background:#12353d;color:white;padding:28px 0 32px}h1,h2,h3,p{margin:0}h1{font-size:clamp(24px,3vw,38px);letter-spacing:-1px;margin:6px 0}header small{color:#bbe2d7}header .eyebrow{font-weight:650;letter-spacing:2px;color:#9de5ce}header a{color:#dbefe9;text-decoration:none;margin-right:20px}nav{margin-top:16px}
.row,.filter,.legend{display:flex;flex-wrap:wrap;align-items:center;gap:10px}.row{justify-content:space-between}button,select,input{font:inherit;color:inherit;background:white;border:1px solid #cad8da;border-radius:8px;padding:6px 10px;max-width:100%}button,select,summary{cursor:pointer}button:hover,button[aria-pressed=true]{background:var(--ink);color:white}.filter{padding:16px 0;gap:10px 15px}.filter label{font-size:13px;font-weight:600}.filter label>*{margin-left:5px}.filter span{display:flex;gap:3px}.filter button{font-weight:600}
.grid,.kpis,.tri{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}.kpis{grid-template-columns:repeat(4,minmax(0,1fr))}.tri{grid-template-columns:repeat(3,minmax(0,1fr))}.card{padding:20px 22px;border-radius:14px;background:white;border:1px solid var(--line);min-width:0}.kpis b{font-size:clamp(25px,2.5vw,34px);display:block;line-height:1.55}.kpis .card:first-child{background:var(--t);color:white;border-color:var(--t)}.kpis .card:first-child small{color:#d6f6ed}small,.dim{font-size:13px;color:var(--note)}small{display:block}strong{color:var(--t)}.warn{color:#954704}.title{margin:28px 0 12px;align-items:baseline}h2{font-size:22px;letter-spacing:-.4px}h2 span{color:var(--t);font-size:15px;margin-right:12px}h3{font-size:17px;margin-bottom:6px}.note{padding:12px 16px;background:#e3eeeb;border-left:3px solid var(--t);margin-top:12px;border-radius:3px 9px 9px 3px}.warning{background:#fcf0df;border-color:#c17120}.pad{margin-top:14px}.line{padding:12px 0;border-bottom:1px solid #edf1f1}.line:last-child{border:0}.stack,.meter{display:flex;height:21px;border-radius:6px;overflow:hidden;background:#edf2f1;margin:10px 0}.meter{height:9px;margin:5px 0}.stack i,.meter i{display:block}.dot{display:inline-block;height:10px;width:10px;border-radius:3px;margin-right:7px}.trackrow{display:grid;grid-template-columns:76px 1fr 80px;gap:10px;align-items:center;padding:7px 0}.trackrow b{text-align:right}.trackrow .meter{height:17px}.equation{font-size:clamp(16px,2vw,22px);font-weight:650;margin:12px 0 4px}.scroll{overflow:auto;max-height:490px;margin-top:10px}table{border-collapse:separate;border-spacing:0;width:100%;font-size:13px;white-space:nowrap;text-align:right}td,th{padding:10px 11px;border-bottom:1px solid #edf1f0}th{background:#eff4f3;color:#445d67;position:sticky;top:0;z-index:2;font-weight:600}td:first-child,th:first-child{position:sticky;left:0;text-align:left;font-weight:600;background:white;z-index:1}th:first-child{z-index:3;background:#eff4f3}tbody tr:hover td{background:#f1f8f5}.num{font-size:15px;font-weight:700;color:var(--t)}.tag{padding:3px 7px;border-radius:5px;background:#edf3f3;font-size:12px}.hot{background:#fcead6;color:#954704}.bar{display:inline-block;vertical-align:middle;width:55px;height:7px;margin-right:8px;border-radius:3px;overflow:hidden;background:#e9efee}.bar i{display:block;height:100%}.scenario b{font-size:27px;line-height:1.7}.scenario .big{display:block;font-size:15px;font-weight:600}.scenario{border-top:4px solid var(--t)}.scenario:nth-child(2){border-color:var(--o)}.scenario:nth-child(3){border-color:var(--b)}
svg{display:block;width:100%;max-height:355px;overflow:visible}svg text{fill:var(--note);font:12px "Segoe UI","Microsoft YaHei",sans-serif}circle{cursor:pointer;stroke:white;stroke-width:1.5}circle:hover,circle:focus{stroke:#16373c;stroke-width:3}#point{min-height:82px}.tip{background:#f2f6f5;border-radius:8px;padding:12px;margin-top:9px}.big{font-weight:650;font-size:18px}.empty{padding:35px;text-align:center;color:var(--note)}.link{padding:0;border:0;color:var(--t);background:none;font-weight:600;text-decoration:underline;text-underline-offset:3px}.link:hover{color:var(--ink);background:transparent}details summary{font-weight:600}footer{padding:24px 0 50px;font-size:13px;color:var(--note)}footer p{margin-top:7px}
@media(max-width:940px){.kpis{grid-template-columns:repeat(2,minmax(0,1fr))}.grid,.tri{grid-template-columns:1fr}.card{padding:16px}.title{gap:3px}.grid,.kpis,.tri{gap:9px}.filter{gap:8px}.filter label{display:grid}.filter label>*{margin:0}.filter select,.filter input,.filter button{padding:6px}h2{font-size:19px}.kpis small{font-size:12px}.kpis .card{padding:14px}.kpis b{font-size:24px}}
@media print{@page{size:A4 landscape;margin:10mm}:host{background:white;print-color-adjust:exact;-webkit-print-color-adjust:exact}.filter,nav,header button{display:none}.scroll{max-height:none;overflow:visible}.card,tr{break-inside:avoid}.card:has(table){break-inside:auto}th,td{position:static!important;font-size:11px;padding:5px}.title{break-after:avoid}.kpis{grid-template-columns:repeat(4,1fr)}main,header>div{width:100%}}

:host{display:block;min-width:0;max-width:100%;border-radius:14px;overflow:hidden;color-scheme:light}main{padding-bottom:18px}select{max-width:100%}.card,.tools,.filter,main,.row>div{min-width:0}.tools,.filter,.row{flex-wrap:wrap}nav a{cursor:pointer}.scope a{white-space:nowrap}svg{max-width:100%} @media(max-width:680px){.card{overflow:auto}header .tools{width:100%}.filter input{min-width:0}.metrics{grid-template-columns:repeat(2,minmax(0,1fr))}select{font-size:12px}.tools{gap:5px}}</style>
<header><div><div class="row"><span class="eyebrow">触觉采集　/　内部生产分析</span><small id="stamp"></small></div>
<h1>生产效率与单位有效数据成本</h1>
<nav><a href="#cost">成本构成</a><a href="#schedule">排班与日期</a><a href="#staff">人员差异</a><a href="#whatif">改善测算</a></nav></div></header>
<main>
<div class="filter">
<label>从<input id="start" type="date"></label><label>至<input id="end" type="date"></label>
<label>样本<select id="scope"><option value="day">已审完人日</option><option value="all">全部计薪 · 含待审</option><option value="person">全期已审完人员</option></select></label>
<label>薪资方案<select id="version"><option value="">全部方案</option><option>V1</option><option>V2</option></select></label>
<span><button data-mode="0">A 仅通过</button><button data-mode="1">B 补计触觉</button></span><button id="reset">重置</button></div>
<div id="view" aria-live="polite"></div>
<footer id="notes"></footer>
</main>
`
export function mount(root, payload) {
  root.innerHTML = template

  const $ = (id) => root.getElementById(id)
  const data = payload.efficiency
  const teal = '#007969',
    orange = '#ce7735',
    blue = '#4967b0',
    slate = '#94a8af'
  const esc = (x) =>
    String(x).replace(
      /[&<>"']/g,
      (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
    )
  const fmt = (x, n = 2) =>
    x == null ? '—' : x.toLocaleString('zh-CN', { minimumFractionDigits: n, maximumFractionDigits: n })
  const pct = (x) => (x == null ? '—' : fmt(100 * x, 1) + '%'),
    money = (x) => (x == null ? '—' : '¥' + fmt(x)),
    ratio = (a, b) => (b > 0 ? a / b : null)
  const sum = (rows, fn) => rows.reduce((a, r) => a + fn(r), 0)
  const count = (rows, fn) => new Set(rows.map(fn)).size
  const group = (rows, fn) => {
    const m = new Map()
    for (const r of rows) {
      const k = fn(r)
      if (!m.has(k)) m.set(k, [])
      m.get(k).push(r)
    }
    return [...m]
  }
  const note = (s, w = false) => `<div class="note ${w ? 'warning' : ''}">${s}</div>`
  const title = (id, num, name, caption) =>
    `<div id="${id}" class="row title"><h2><span>${num}</span>${name}</h2><small>${caption}</small></div>`
  const tile = (name, value, caption) =>
    `<div class="card">${name}<b>${value}</b><small>${caption}</small></div>`
  const table = (head, body) =>
    `<div class="scroll"><table><thead><tr>${head.map((t) => '<th>' + t + '</th>').join('')}</tr></thead><tbody>${body.map((row) => '<tr>' + row.map((t) => '<td>' + t + '</td>').join('') + '</tr>').join('')}</tbody></table></div>`
  const bar = (value, color) =>
    value == null
      ? '—'
      : `<span class="bar"><i style="background:${color};width:${Math.min(value * 100, 100)}%"></i></span>${pct(value)}`
  const line = (k, v) => `<div class="row line"><span>${k}</span><b>${v}</b></div>`
  const dot = (color, name) => `<i class="dot" style="background:${color}"></i>${name}`
  let mode = 0,
    active = [],
    person = '',
    sort = 'hours'
  function stats(rows, m = mode) {
    const timed = rows.filter((r) => r.time),
      time = sum(timed, (r) => r.time) / 60,
      rec = sum(timed, (r) => r.u),
      valid = (r) => (m ? r.effective : r.a)
    const v = sum(rows, valid),
      u = sum(rows, (r) => r.u),
      pay = sum(rows, (r) => r.money[m]),
      tv = sum(timed, valid),
      tp = sum(timed, (r) => r.money[m])
    return {
      n: rows.length,
      people: count(rows, (r) => r.id),
      days: count(rows, (r) => r.date),
      wait: rows.filter((r) => r.pending).length,
      u,
      v,
      pay,
      unit: ratio(pay, v),
      yield: ratio(v, u),
      time,
      rec,
      tv,
      tp,
      timed: timed.length,
      hourly: ratio(tp, time),
      use: ratio(rec, time),
      pairedYield: ratio(tv, rec),
      pairedUnit: ratio(tp, tv),
      a: sum(rows, (r) => r.a),
      touch: sum(rows, (r) => r.relaxed - r.a),
      other: sum(rows, (r) => r.u - r.relaxed),
      fixed: sum(rows, (r) => r.fixed),
      bonus: sum(rows, (r) => r.reward),
    }
  }
  function composition(pieces, denom, units) {
    const stack = pieces
      .map(
        ([label, value, color]) =>
          `<i title="${label} ${fmt(value)}" style="width:${denom ? (100 * value) / denom : 0}%;background:${color}"></i>`,
      )
      .join('')
    return (
      '<div class="stack">' +
      stack +
      '</div>' +
      pieces
        .map(([label, v, color]) =>
          line(dot(color, label), fmt(v) + ' ' + units + '　' + pct(ratio(v, denom))),
        )
        .join('')
    )
  }
  function breakdown(s) {
    const other = s.wait ? '其他差额（含尚待审核）' : '其他未通过'
    const paired = [
      ['到场', s.time, slate],
      ['录制', s.rec, blue],
      ['有效', s.tv, teal],
    ]
      .map(
        ([n, v, c]) =>
          `<div class="trackrow">${n}<div class="meter"><i style="background:${c};width:${s.time ? (100 * v) / Math.max(s.rec, s.time) : 0}%"></i></div><b>${fmt(v)} h</b></div>`,
      )
      .join('')
    const p = s.v
      ? [
          ['整班津贴', s.fixed, teal],
          ['上传奖励', s.bonus, blue],
          ['绩效与临时班', s.pay - s.fixed - s.bonus, orange],
        ].map(([k, x, c]) => [k, x / s.v, c])
      : []
    const a = stats(active, 0),
      b = stats(active, 1)
    return `<div class="grid"><div class="card"><h3>每个有效小时的工资构成</h3><small>按实际日薪汇总，分摊到 ${fmt(s.v)} 小时有效数据</small>
 ${p.length ? composition(p, s.unit, '元') : note('没有有效时长，单位成本无法计算，工资仍计入总额。')}
 <small class="pad">整班津贴随班次发放。相同津贴下，单班有效产出越少，每小时分摊越高。</small></div>
 <div class="card"><h3>录制时长去了哪里</h3><small>按原始审核结果拆分 · 切换 A / B 不改变实际通过量</small>
 ${composition(
   [
     ['审核通过', s.a, teal],
     ['仅因触觉问题排除', s.touch, orange],
     [other, s.other, slate],
   ],
   s.u,
   'h',
 )}
 <small class="pad">A 单位成本 ${money(a.unit)}　·　B 单位成本 ${money(b.unit)}。B 补入 ${fmt(0.8 * s.touch)} h，同时调整绩效工资。</small></div></div>
 <div class="grid pad"><div class="card"><h3>到场时间转化为多少有效数据</h3><small>只看有到场时长的 ${s.timed} 人日 · 缺失 ${s.n - s.timed} 人日</small>${s.timed ? paired : '<p class="empty">没有可配对的到场时长</p>'}
 <small>到场时间与录制的差额可能包含准备、休息、换机或等待。</small></div>
 <div class="card"><h3>同一批人日的单位成本</h3><small>平均时薪 ÷ 录制占到场比例 ÷ 有效率</small>
 <div class="equation">${money(s.hourly)} ÷ ${pct(s.use)} ÷ ${pct(s.pairedYield)} = ${money(s.pairedUnit)}</div>
 ${line('每到场 1 小时的有效分钟', s.time ? fmt((s.tv * 60) / s.time, 1) + ' 分钟' : '—')}
 <small class="pad">仅使用有到场数据的工资与产出。顶部单位成本包含缺少到场记录的计薪人日。</small></div></div>`
  }

  function comparisons(by) {
    const daily = by === 'date'
    const parts = group(active, (r) => (daily ? r.date : [r.version, r.shift, r.kind].join(' · '))).sort(
      ([x], [y]) => x.localeCompare(y, 'zh'),
    )
    const rows = parts.map(([label, rs]) => {
      const s = stats(rs)
      return [
        esc(label),
        s.n + ' / ' + s.wait,
        s.timed + '/' + s.n,
        fmt(s.time || null),
        bar(s.use, blue),
        bar(s.yield, teal),
        bar(ratio(s.touch, s.u), orange),
        fmt(s.v),
        money(ratio(s.fixed, s.v)),
        `<span class="num">${money(s.unit)}</span>`,
      ]
    })
    return `<div class="card pad"><h3>${daily ? '按日期找共同波动' : '按排班比较成本与产出'}</h3>
 <small>${daily ? '触觉占比为仅因触觉排除的时长占上传的比例。缺少符合筛选条件的人日时不列出该日期。' : '同人多段只保留全天合计，避免把全天录制量分配给某一班。方案、工作日与人员构成均可能影响结果。'}</small>
 ${table([daily ? '日期' : '方案 · 班次 · 班型', '人日 / 待审', '有到场', '人时', '录制 / 到场', '有效 / 录制', '触觉占比', '有效 h', '津贴 / 有效 h', '元 / 有效 h'], rows)}
 <small class="pad">录制占到场比例只用已配对人日，其他产出与成本指标使用该行全部计薪记录。分母为零显示“—”。</small></div>`
  }
  function highlights() {
    const byDay = group(
      active.filter((r) => !r.pending),
      (r) => r.date,
    )
      .map(([date, rows]) => ({ date, rows, ...stats(rows) }))
      .sort((a, b) => b.touch - a.touch)
    const top = byDay[0],
      total = sum(byDay, (d) => d.touch)
    if (!total) return note('当前样本未发现已审完的触觉排除时长。未审完的数据不能据此判断最终通过率。')
    const affected = top.rows.filter((r) => r.relaxed > r.a)
    return note(
      `<b>优先排查 ${top.date} 的触觉记录</b>　当天 ${affected.length} / ${top.n} 位已审完者出现触觉排除，共 ${fmt(top.touch)} h，占所选已审完样本触觉差额的 ${pct(top.touch / total)}。${affected.length > 1 ? '可优先查当天的设备、任务和采集流程。' : '先回看对应记录。'}现有设备数据没有人员与设备的逐段对应关系，无法将个人记录逐条归到设备。`,
    )
  }
  function equipment() {
    const rows = data.quality.filter(
      (r) => r.date >= $('start').value && r.date <= $('end').value && r.u > 0,
    )
    if (!rows.length) return ''
    const done = rows.filter((r) => !r.pending)
    const ranking = rows.filter((r) => r.touch > 0).sort((a, b) => b.touch - a.touch)
    const overall = sum(rows, (r) => r.touch)
    const priority = ranking.find((r) => !r.pending)
    const devices = group(rows, (r) => r.device)
      .map(([id, rs]) => {
        const t = sum(rs, (r) => r.touch),
          vol = sum(rs, (r) => r.u),
          hits = rs.filter((r) => r.touch > 0)
        return {
          t,
          values: [
            esc(id),
            rs.length,
            rs.filter((r) => !r.pending).length,
            hits.length,
            fmt(vol),
            fmt(t),
            bar(ratio(t, vol), orange),
            bar(ratio(t, overall), blue),
          ],
        }
      })
      .sort((a, b) => b.t - a.t)
    const days = ranking.map((r) => [
      r.date,
      esc(r.device),
      r.pending
        ? `<span class="tag hot">待审 ${r.pending} 条</span>`
        : '<span class="tag">已审完</span>',
      fmt(r.u, 3),
      fmt(r.a, 3),
      fmt(r.touch, 3),
      bar(ratio(r.touch, r.u), orange),
    ])
    const msg = priority
      ? `已审完的设备日中，触觉差额最大的是 <b>${priority.date} · ${esc(priority.device)}</b>。录制 ${fmt(priority.u, 3)} h，触觉排除 ${fmt(priority.touch, 3)} h，占 ${pct(priority.touch / priority.u)}。建议先抽查原始片段、触觉通道与当日任务设置。`
      : '当前没有已审完且出现触觉差额的设备日。'
    return `<div class="card pad"><div class="row"><h3>设备质检 · 触觉问题集中在哪里</h3><span class="tag">仅随日期筛选 · ${done.length} / ${rows.length} 个有录制的设备日已审完</span></div>
 <small>仅统计现场名单内的设备贡献，包含未计薪人员。待审设备日只显示目前已识别的差额，后续可能变化。设备数据不与人员时长相加。</small>
 ${note(msg)}
 ${table(
   [
     '设备',
     '有录制天数',
     '已审完天数',
     '出现触觉排除',
     '录制 h',
     '触觉差额 h',
     '占本机录制',
     '占全部触觉差额',
   ],
   devices.map((d) => d.values),
 )}
 ${days.length ? `<details class="pad" open><summary>按触觉差额查看设备与日期（${days.length} 条）</summary>${table(['采集日期', '设备', '审核', '录制 h', '通过 h', '触觉差额 h', '占当日该机录制'], days)}</details>` : ''}
 <small class="pad">同一设备出现多次差额值得回看。现有数据无法区分设备故障、任务设置和操作差异，也不能逐段匹配操作人员。</small></div>`
  }
  function scatter(s) {
    const groups = group(
      active.filter((r) => r.time && r.u > 0),
      (r) => r.id,
    ).map(([id, rows]) => ({ id, name: rows[0].name, ...stats(rows) }))
    if (!groups.length) return '<div class="empty">没有可配对的录制与到场记录</div>'
    const xmax = Math.max(1, ...groups.map((r) => r.use)),
      X = (x) => 48 + (x * 439) / xmax,
      Y = (y) => 264 - 232 * y
    let plot = ''
    for (let i = 0; i <= 4; i++) {
      const f = i / 4
      plot += `<path d="M48 ${Y(f)}H487 M${X(f * xmax)} 32V264" stroke="#e4ebec" fill="none"/><text x="40" y="${Y(f) + 4}" text-anchor="end">${i * 25}%</text><text x="${X(f * xmax)}" y="284" text-anchor="middle">${Math.round(f * 100 * xmax)}%</text>`
    }
    plot += `<path d="M${X(s.use)} 32V264 M48 ${Y(s.pairedYield)}H487" stroke="#597c82" stroke-dasharray="5 4" fill="none"/>`
    groups
      .sort((a, b) => b.time - a.time)
      .forEach((g) => {
        const t = esc(g.name) + ' · 录制占比 ' + pct(g.use) + ' · 有效率 ' + pct(g.yield)
        plot += `<circle r="${5 + 7 * Math.sqrt(g.time / groups[0].time)}" cx="${X(g.use)}" cy="${Y(g.yield)}" fill="${g.wait ? slate : g.yield < s.pairedYield ? orange : teal}" opacity=".87" tabindex="0" data-id="${esc(g.id)}" role="button" aria-label="${t}"><title>${t}</title></circle>`
      })
    return `<svg viewBox="0 0 520 314" aria-label="按人员比较录制占比与有效率"><text x="12" y="16">有效 / 录制 ↑</text>${plot}<text x="485" y="309" text-anchor="end">录制 / 到场 →</text></svg><div class="legend dim">${dot(teal, '有效率不低于均值')}${dot(orange, '低于均值')}${dot(slate, '含待审')}</div>`
  }
  function staff(s) {
    const groups = group(active, (r) => r.id).map(([id, rows]) => ({
      id,
      name: rows[0].name,
      ...stats(rows),
    }))
    groups.sort((a, b) =>
      sort === 'hours'
        ? b.u - a.u
        : sort === 'unit'
          ? (b.unit ?? -1) - (a.unit ?? -1)
          : a.name.localeCompare(b.name, 'zh'),
    )
    if (!groups.some((g) => g.id === person)) person = groups.find((g) => g.timed)?.id || groups[0].id
    const rows = groups.map((g) => [
      `<button class="link" data-id="${esc(g.id)}">${esc(g.name)}</button>`,
      g.n + ' / ' + g.wait,
      g.timed,
      fmt(g.u),
      bar(g.use, blue),
      bar(g.yield, teal),
      fmt(g.touch),
      fmt(g.v),
      money(g.pay),
      money(g.unit),
    ])
    return `<div class="grid"><div class="card"><h3>时间利用与有效率</h3><small>每点一人，大小反映到场人时。虚线为配对样本的加权均值。点击圆点查看明细。</small>${scatter(s)}</div>
 <div class="card"><div class="row"><h3>同日同班对照</h3><select aria-label="人员" id="who">${groups.map((g) => `<option value="${esc(g.id)}" ${g.id === person ? 'selected' : ''}>${esc(g.name)}</option>`).join('')}</select></div>
 <div id="point"></div></div></div>
 <div class="card pad"><div class="row"><h3>个人产出与人工成本</h3><select aria-label="排序" id="order"><option value="hours">按录制时长</option><option value="unit">按单位成本</option><option value="name">按姓名</option></select></div>
 <small>点击姓名查看逐日对照。小样本或有效时长接近零时，单位成本容易被放大。</small>
 ${table(['人员', '人日 / 待审', '有到场', '录制 h', '录制 / 到场', '有效 / 录制', '触觉差额 h', '有效 h', '工资', '元 / 有效 h'], rows)}</div>`
  }
  function focusPerson(id) {
    person = id
    $('who').value = id
    const selected = active.filter((r) => r.id === id),
      s = stats(selected)
    const diffs = []
    const rows = selected.map((r) => {
      const self = stats([r])
      const comparable = (x) =>
        !x.pending && x.time && x.u > 0 && !['未指定', '多段合并'].includes(x.shift)
      const peers = comparable(r)
        ? active.filter(
            (x) =>
              x.id !== id &&
              x.date === r.date &&
              x.shift === r.shift &&
              x.kind === r.kind &&
              comparable(x),
          )
        : []
      const peer = stats(peers)
      if (peer.n >= 2) diffs.push([self.use - peer.use, self.yield - peer.yield])
      return [
        r.date.slice(2).replaceAll('-', '/') + ' ' + esc(r.shift),
        r.pending ? '待审' : '已审',
        pct(self.use),
        pct(self.yield),
        peer.n >= 2 ? pct(peer.use) + ' / ' + pct(peer.yield) : '—',
        peer.n,
      ]
    })
    const delta = (i) => {
      const n = (100 * sum(diffs, (d) => d[i])) / diffs.length
      return (n > 0 ? '+' : '') + fmt(n, 1)
    }
    $('point').innerHTML =
      `<div class="tip"><b>${esc(selected[0].name)} · ${s.n} 人日</b>　有效 ${fmt(s.v)} h　触觉差额 ${fmt(s.touch)} h<br>
 ${diffs.length ? '可对照 ' + diffs.length + ' 天。平均每天录制占比相差 ' + delta(0) + ' 个百分点，有效率相差 ' + delta(1) + ' 个百分点。' : '缺少足够的同班样本，暂不比较个人差异。'}${diffs.length < 3 ? ' 对照不足 3 天，暂不判断持续性。' : ''}</div>
 ${table(['日期 / 班次', '审核', '录制占比', '有效率', '同班两项均值', '同伴'], rows)}
 <small class="pad">同一天、同一班次和班型，双方均已审完，有到场和录制。剔除本人后至少 2 人才展示同伴汇总比例。跨日差取每日差值的平均。多段和未指定班次不做同班比较。</small>`
    root.querySelectorAll('circle[data-id]').forEach((c) => {
      c.style.stroke = c.dataset.id === id ? '#15373c' : 'white'
      c.style.strokeWidth = c.dataset.id === id ? 3 : 1.5
    })
  }
  function simulate() {
    const sample = active.filter((r) => r.sims),
      base = stats(sample)
    if (!base.v) return note('当前样本中没有同时具备已审完、到场记录和有效产出的数据，暂不做改善测算。')
    const cases = ['录制占到场提高 10 个百分点', '挽回 25% 的触觉排除时长', '挽回 25% 的其他未通过时长']
    const items = cases.map((name, i) => {
      const v = sum(sample, (r) => r.sims[i][mode]),
        cost = sum(sample, (r) => r.sims[i][mode + 2]),
        unit = cost / v
      const diff = unit - base.unit
      return `<div class="card scenario"><span class="big">${name}</span><b>${money(unit)}</b> / 有效小时
 <div class="${diff > 0 ? 'warn' : 'num'}">${Math.abs(diff) < 0.005 ? '单位成本基本不变' : (diff > 0 ? '增加 ' : '减少 ') + money(Math.abs(diff)) + ' / h'}</div>
 ${line('新增有效时长', fmt(v - base.v) + ' h')}${line('工资变化', (cost > base.pay ? '+' : '') + money(cost - base.pay))}</div>`
    })
    return `<p class="dim">同一批已审完且有到场数据的 ${sample.length} 人日，基准为 ${money(base.unit)} / 有效小时。各情景单独重算日薪。</p><div class="tri pad">${items.join('')}</div>
 <details class="card pad"><summary>测算假设及边界</summary>
 <p>第一项保持个人当天的通过率和触觉差额比例，增加录制量，最多补到到场时长。零录制不外推。第二项把触觉差额的四分之一转成实际通过，B 口径已经补计其中的 80%。第三项把忽略触觉后仍未通过的时长挽回四分之一，两类通过时长同步增加。</p>
 <p>班型、到场时长和计薪日保持不变，按原方案重算津贴、上传奖励和绩效。未计入修复、设备、培训等额外投入。三项情景的幅度和实施难度不同，不能直接相加或视作可兑现的节省金额。</p></details>`
  }

  function render() {
    const start = $('start').value,
      end = $('end').value,
      scope = $('scope').value,
      version = $('version').value
    const inRange = (d) => d >= start && d <= end
    const all = data.rows.filter((r) => inRange(r.date)),
      pool = all.filter((r) => !version || r.version === version)
    const blocked = data.blocked.filter(([d]) => inRange(d))
    const uncertain = new Set([
      ...all.filter((r) => r.pending).map((r) => r.id),
      ...blocked.filter((r) => r[2]).map((r) => r[1]),
    ])
    active = pool.filter((r) => scope === 'all' || (scope === 'day' ? !r.pending : !uncertain.has(r.id)))
    root
      .querySelectorAll('[data-mode]')
      .forEach((b) => b.setAttribute('aria-pressed', Number(b.dataset.mode) === mode))
    const view = $('view')
    $('notes').innerHTML =
      `<b>数据范围与定义</b><p>人工成本只含计薪工资。单位成本为工资合计除以对应有效小时合计，含有效时长为零的人日工资。A 只计实际通过。B 为通过时长加上触觉差额的 80%，属于薪资折算值，不能当作实际可用数据量。</p>
 <p>一人一天合并为一个人日。已审完人日要求当天未筛选条数为零。全期已审完人员要求所选日期内每个未排除人日审核完成且无缺失，再筛选薪资方案。已审完的样本可能不代表整批。</p>
 <p>所选日期内待核 ${blocked.length} 人日，停产 ${data.stops.filter(inRange).length} 天。本批另有 ${data.excluded} 人日按计薪规则排除。人员和排班的相关差异不能单独证明原因。</p>`
    if (!start || !end || start > end) {
      view.innerHTML = note('请选择有效日期范围，开始日期不能晚于结束日期。', true)
      return
    }
    const s = stats(active),
      complete = pool.filter((r) => !r.pending).length
    const caption = `${start} 至 ${end}　·　${$('scope').selectedOptions[0].textContent}　·　${version || '全部方案'}　·　口径 ${'AB'[mode]}`
    const explanation = `日期及方案范围内，${pool.length} 个计薪人日中 ${complete} 个已审完。当前纳入 <b>${s.n} 人日 / ${s.people} 人</b>。${s.wait ? '含 ' + s.wait + ' 个待审人日，分母与工资都可能变化，不能把未通过的差额全部解释为质量问题。' : '未纳入待审记录。'}`
    if (!s.n) {
      view.innerHTML =
        note(explanation) +
        `<div class="card empty pad">${data.stops.includes(start) && start === end ? '本日停产' : '没有符合当前条件的计薪记录'}，请调整筛选范围。</div>${equipment()}`
      return
    }
    view.innerHTML = `<p class="dim" style="margin-bottom:10px">${caption}</p><div class="kpis">
 ${tile('每有效小时人工成本', money(s.unit), '工资合计 ÷ 有效小时')}
 ${tile('人工成本', money(s.pay), s.days + ' 天有计薪记录')}
 ${tile('有效时长 ' + 'AB'[mode], fmt(s.v) + ' h', '录制 ' + fmt(s.u) + ' h · 有效率 ' + pct(s.yield))}
 ${tile('录制占到场比例', pct(s.use), s.timed + ' 人日有到场数据 · ' + fmt(s.time) + ' 人时')}</div>
 ${note(explanation, s.wait > 0)}
 ${title('cost', '01', '单位成本如何形成', '工资构成与产出损失分开看')}${breakdown(s)}
 ${title('schedule', '02', '问题集中在哪些班次和日期', '按计薪人日汇总')}${highlights()}${comparisons('shift')}${comparisons('date')}${equipment()}
 ${title('staff', '03', '个人差异是否持续', '先看同班对照，再回看个人记录')}${staff(s)}
 ${title('whatif', '04', '改善一项指标会怎样', '仅看已审完且有到场数据的人日')}${simulate()}`
    $('order').value = sort
    $('order').onchange = (e) => {
      sort = e.target.value
      render()
    }
    $('who').onchange = (e) => focusPerson(e.target.value)
    root.querySelectorAll('[data-id]').forEach((el) => {
      el.onclick = () => {
        focusPerson(el.dataset.id)
        if (el.tagName === 'BUTTON' || innerWidth < 940) $('point').scrollIntoView({ block: 'center' })
      }
      if (el.tagName === 'circle')
        el.onkeydown = (e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault()
            el.onclick()
          }
        }
    })
    focusPerson(person)
  }
  function reset() {
    $('start').value = data.start
    $('end').value = data.end
    $('scope').value = 'day'
    $('version').value = ''
    mode = 0
    sort = 'hours'
    person = ''
    render()
  }
  for (const id of ['start', 'end', 'scope', 'version']) {
    const el = $(id)
    el.onchange = render
    if (el.type === 'date') {
      el.min = data.start
      el.max = data.end
    }
  }
  $('stamp').textContent = '生成于 ' + data.generated
  $('reset').onclick = reset
  root.querySelectorAll('[data-mode]').forEach(
    (b) =>
      (b.onclick = () => {
        mode = Number(b.dataset.mode)
        render()
      }),
  )
  reset()

  root.querySelectorAll('nav a').forEach(
    (a) =>
      (a.onclick = (e) => {
        e.preventDefault()
        root.querySelector(a.hash)?.scrollIntoView({ block: 'start' })
      }),
  )
}
