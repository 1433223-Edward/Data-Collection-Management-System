// Offline V2 estimate uses integer micro-hours and the public rules embedded at build time.
export function payPublic(el, rule, server, admin = false) {
  el.innerHTML = `<section class="panel stack">
  <h2>薪资模拟器</h2>
  <div class="grid">
    <label>计薪日<select name="holiday"><option value="0">工作日</option><option value="1">周末及节假日</option></select></label>
    <label>班型<select name="kind"><option>早班</option><option selected>中班</option><option>晚班</option><option>临时班</option><option>多整班</option><option>整班＋临时</option></select></label>
    <label><span data-duration>实际到场（小时）</span><input name="hours" value="5" type="number" min="0" max="24" step=".01"></label>
    <label>上传（小时）<input name="uploaded" value="3" type="number" min="0" max="24" step=".01"></label>
    <label>严格有效率（%）<input name="rate" value="70" type="number" min="0" max="100" step=".01"></label>
    <label>仅因触觉被排除（小时）<input name="gap" value="0" min="0" max="24" type="number" step=".01"></label>
  </div>
  <div aria-live="polite" class="stack"></div>
  <small class="muted">按 ${rule.model} 估算，方案 B 按 ${+rule.comp * 100}% 折算触觉差额。实际工资以核对后的结算记录为准。</small>
  </section>`
  function offline(d) {
    // All input controls accept two decimal places. V2 defaults have integer rates.
    const unit = 100000000n,
      cents = (v) => BigInt(Math.round(+v * 100))
    const u = cents(d.uploaded) * 1000000n,
      e = (u * cents(d.rate)) / 10000n
    const b = e + (cents(d.gap) * 1000000n * cents(rule.comp)) / 100n
    const money = (n) => (Number((n + 500000n) / 1000000n) / 100).toFixed(2)
    const rate = (k) => BigInt(rule[k][+d.holiday]),
      pos = (x) => (x > 0n ? x : 0n)
    const hours = d.kind === '早班' ? 4n : d.kind === '临时班' ? 0n : 5n
    const base = d.minutes ? (rate('base') * BigInt(d.minutes) * unit) / 60n : rate('base') * hours * unit
    const bonus = hours
      ? u * rate('upload1') + pos(u - 2n * unit) * (rate('upload2') - rate('upload1'))
      : 0n
    const perf = (x) =>
      hours
        ? x * rate('tier1') +
          pos(x - unit) * (rate('tier2') - rate('tier1')) +
          pos(x - 2n * unit) * (rate('tier3') - rate('tier2'))
        : x * rate('temp')
    return {
      base: money(base),
      bonus: money(bonus),
      performance: money(perf(b)),
      plan_a: money(base + bonus + perf(e)),
      plan_b: money(base + bonus + perf(b)),
      total: money(base + bonus + perf(b)),
      strict: Number(e) / 1e8,
      effective: Number(b) / 1e8,
      basis: 'B',
    }
  }
  const out = el.querySelector('[aria-live]'),
    field = (k) => el.querySelector('[name="' + k + '"]')
  let seq = 0,
    timer
  async function update() {
    let ticket = ++seq
    if ([...el.querySelectorAll('input')].some((i) => i.value === '' || !i.validity.valid)) {
      out.textContent = '请填写有效数值，保留至多两位小数'
      return
    }
    const data = {
      holiday: !!+field('holiday').value,
      kind: field('kind').value,
      uploaded: field('uploaded').value,
      rate: field('rate').value,
      gap: field('gap').value,
    }
    if (+data.gap > +data.uploaded * (1 - data.rate / 100) + 1e-10) {
      out.textContent = '触觉差额不能超过未严格通过的上传时长'
      return
    }
    const multi = ['多整班', '整班＋临时'].includes(data.kind)
    if (multi) data.minutes = +field('hours').value
    const duration = multi ? data.minutes / 60 : +field('hours').value
    try {
      const r = server ? await server(data) : offline(data)
      if (ticket !== seq) return
      out.innerHTML = `<div class="toolbar"><strong style="font-size:1.7rem;color:var(--accent)">¥${r.total}</strong><span>方案 ${r.basis} · 时薪 ${duration ? (+r.total / duration).toFixed(2) : '—'} 元</span></div>
      <div class="toolbar"><span>整班津贴 ${r.base}</span><span>上传奖励 ${r.bonus}</span><span>有效绩效 ${r.performance}</span></div>
      <div>严格通过 ${(+r.strict).toFixed(3)} h · A 工资 ¥${r.plan_a}</div>
      <div>补偿计薪 ${(+r.effective).toFixed(3)} h · B 工资 ¥${r.plan_b}</div>`
      if (admin) {
        const costs = r.curve || []
        out.insertAdjacentHTML(
          'beforeend',
          `<p>单位严格有效成本 ${+r.strict ? (r.total / r.strict).toFixed(2) : '—'} 元/h</p>`,
        )
        if (costs.length)
          out.insertAdjacentHTML(
            'beforeend',
            `<div class="muted">严格有效率 10% 至 100% 时的单位成本（无触觉差额）</div>
        <svg style="width:100%;max-width:740px" viewBox="0 0 550 154"><polyline fill="none" stroke="var(--accent)" stroke-width="2" points="${costs.map((y, i) => 29 + 54 * i + ',' + (118 - (y / Math.max(...costs, 1)) * 94)).join(' ')}"/>
        ${costs.map((y, i) => `<text fill="currentColor" font-size="11" text-anchor="middle" x="${29 + 54 * i}" y="${110 - (y / Math.max(...costs, 1)) * 94}">${(+y).toFixed(1)}</text><text x="${29 + 54 * i}" y="144" font-size="11" text-anchor="middle" fill="currentColor">${(i + 1) * 10}%</text>`).join('')}</svg>`,
          )
      }
    } catch (e) {
      if (ticket === seq) out.textContent = e.message
    }
  }
  el.oninput = (e) => {
    if (e.target.name === 'kind') {
      const kind = e.target.value
      const multi = ['多整班', '整班＋临时'].includes(kind)
      el.querySelector('[data-duration]').textContent = multi ? '各段合计（分钟）' : '实际到场（小时）'
      Object.assign(field('hours'), {
        min: multi ? 1 : 0, max: multi ? 1440 : 24, step: multi ? 1 : 0.01,
        value: { 早班: 4, 临时班: 2, 多整班: 540, '整班＋临时': 450 }[kind] ?? 5,
      })
    }
    clearTimeout(timer)
    timer = setTimeout(update, 150)
  }
  update()
}
