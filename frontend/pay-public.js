import {
  shifts,
  duration,
  glyph,
  dayNames,
  daySwitch,
  payGuide,
  breakdown,
  nice,
  calculationSteps,
} from './student-pay.js'

// The private offline handout embeds the default V2 schedule only. Units are 1/10000 minute.
function offlinePay(rule, d) {
  const unit = 600000n
  const money = (n) => (Number((100n * n + unit / 2n) / unit) / 100).toFixed(2)
  const rate = (k) => BigInt(rule[k][+d.holiday])
  const u = BigInt(d.uploaded_minutes) * 10000n
  const e =
    d.passed_minutes == null
      ? BigInt(d.uploaded_minutes) * BigInt(Math.round(+d.rate * 100))
      : BigInt(d.passed_minutes) * 10000n
  const eligible = e + BigInt(d.gap_minutes) * BigInt(Math.round(+rule.comp * 10000))
  const pos = (n) => (n > 0n ? n : 0n)
  const mins = d.minutes ?? shifts.find(([k]) => k === d.kind)[2]
  const temp = d.kind === '临时班'
  const base = temp ? 0n : rate('base') * BigInt(mins) * 10000n
  const bonus = temp ? 0n : u * rate('upload1') + pos(u - 2n * unit) * (rate('upload2') - rate('upload1'))
  const x = rule.basis === 'B' ? eligible : e
  const perf = temp
    ? x * rate('temp')
    : x * rate('tier1') +
      pos(x - unit) * (rate('tier2') - rate('tier1')) +
      pos(x - 2n * unit) * (rate('tier3') - rate('tier2'))
  return {
    total: money(base + bonus + perf),
    base: money(base),
    bonus: money(bonus),
    performance: money(perf),
    strict: Number(e) / Number(unit),
    effective: Number(eligible) / Number(unit),
    basis: rule.basis,
    uploaded: d.uploaded_minutes / 60,
    kind: d.kind,
  }
}

const numberBox = (name, label, value, max, unit = '分钟', min = 0) =>
  `<span class="sp-input"><input type="number" aria-label="${label}" inputmode="${unit === '%' ? 'decimal' : 'numeric'}" name="${name}" required min="${min}" max="${max}" step="${unit === '%' ? '.01' : '1'}" value="${value}"><span>${unit}</span></span>`

export function payPublic(el, rule, server, adminView = null, initialDay = 0) {
  const comp = rule.basis === 'B' && +rule.comp > 0
  const range = (name, label) =>
    `<input type="range" data-range="${name}" aria-label="${label}" min="0" max="300" step="1">`
  el.innerHTML = `<div class="sp-calc">
    <div class="sp-title"><h2>工资计算器</h2><button data-reset>${glyph('reset')} 恢复示例</button></div>
    <div class="sp-mobile-total" aria-hidden="true"><span>当天预计</span><b data-mobile>…</b><span data-mobile-hour></span><div data-mobile-warning></div></div>
    <div class="sp-grid">
      <section class="sp-sheet sp-settings">
        <h3><i>1</i>你打算什么时候来？</h3>
        ${daySwitch(initialDay)}
        <label class="sp-kind"><span>当天班次</span>
          <select name="kind">${shifts.map(([k, t], i) => `<option value="${k}" ${i === 1 ? 'selected' : ''}>${i < 4 ? k + '　' + t : t}</option>`).join('')}</select>
        </label>
        <div class="sp-field" data-time hidden><b data-time-title>当天总共在场</b>${numberBox('hours', '当天合计分钟数', 300, 1440, '分钟', 1)}</div>
        <p class="sp-help" data-shift-help></p>
        <hr>
        <h3><i>2</i>成功上传了多久？</h3>
        <div class="sp-field"><span data-upload-time></span>${numberBox('uploaded', '上传分钟数', 180, 300)}</div>
        ${range('uploaded', '拖动调整上传分钟数')}
        <div class="sp-scale"><span>0 分钟</span><span data-upload-end></span></div>
        <p class="sp-help">只填成功传上去的录制时间。签到、准备设备和休息的时间都不算在里面。</p>
        <hr>
        <h3><i>3</i>其中有多少合格？</h3>
        <div class="sp-method" role="group" aria-label="填写合格时间的方式">
          <button type="button" data-method="rate" aria-pressed="true">按通过比例</button>
          <button type="button" data-method="passed" aria-pressed="false">直接填分钟</button>
        </div>
        <div class="sp-field"><span data-passed-time></span>
         ${numberBox('rate', '通过比例', 70, 100, '%')}${numberBox('passed', '合格分钟数', 126, 180)}</div>
        ${range('quality', '拖动调整合格比例或分钟数')}
        <div class="sp-scale"><span data-from>0%</span><span data-to>100%</span></div>
        <p class="sp-help" data-pass-help></p>
        <details data-gap ${comp ? '' : 'hidden'}><summary>只有手套信号没通过？（选填）</summary>
          <p>仅在审核明确标出这段时间时填写，其他情况留 0。比如有 10 分钟只有手套受力信号没通过，其中 ${nice(10 * +rule.comp)} 分钟会计入工资。</p>
          <div class="sp-field">仅手套信号未通过 ${numberBox('gap', '仅手套信号未通过的分钟数', 0, 1440)}</div>
        </details>
      </section>
      <div class="sp-side">
        <section class="sp-receipt" aria-live="polite" aria-atomic="true">
          <div class="sp-payhead">
            <div class="sp-cap"><span>当天预计收入</span><span data-recap></span></div>
            <strong data-total>…</strong>
            <div data-average></div>
          </div>
          <div class="sp-receipt-main">
            <div data-message hidden></div>
            <div data-result></div>
          </div>
        </section>
        <div class="sp-tip" hidden data-tip></div>
        <p class="sp-help">估算以完成确认的班次并交接为前提。实际金额看出勤和审核记录。工资由学校统一发到本人银行卡。</p>
        <div data-compare></div>
      </div>
    </div>
    <details class="sp-sheet sp-details"><summary>查看这次怎么算、每小时多少钱</summary><div data-steps></div><div data-guide></div></details>
    ${server ? '' : '<p class="sp-help">离线示例使用生成时的单价。请到报名页核对最新标准。</p>'}
  </div>`
  const root = el.querySelector('.sp-calc')
  const q = (s) => root.querySelector(s)
  const field = (name) => q(`[name="${name}"]`)
  const kind = field('kind'),
    hours = field('hours'),
    uploaded = field('uploaded'),
    rate = field('rate'),
    passed = field('passed'),
    gap = field('gap')
  const slide = (name) => q(`[data-range="${name}"]`)
  const calc = server || ((data) => offlinePay(rule, data))
  let day = initialDay,
    method = 'rate',
    seq = 0,
    timer

  function updateShift() {
    const idx = kind.selectedIndex
    const [, , minutes] = shifts[idx]
    hours.value = minutes
    q('[data-time]').hidden = idx < 3
    q('[data-time-title]').textContent = idx === 3 ? '当天总共在场' : '各段合计时长'
    if (+uploaded.value > minutes) uploaded.value = minutes
    if (+passed.value > +uploaded.value) passed.value = uploaded.value
  }

  function paintRange(input, max, value, text) {
    input.max = max
    input.value = value
    input.style.setProperty('--fill', (max ? (+input.value / max) * 100 : 0) + '%')
    input.setAttribute('aria-valuetext', text)
  }

  function feedback(text) {
    root.removeAttribute('aria-busy')
    const box = q('[data-message]')
    box.hidden = !text
    box.textContent = text
    q('[data-total]').textContent = q('[data-mobile]').textContent = '—'
    q('[data-mobile-hour]').textContent = text ? '请检查输入' : '计算中…'
    q('[data-mobile-warning]').textContent = text
    q('[data-steps]').replaceChildren()
    q('[data-average]').textContent = ''
    q('[data-result]').replaceChildren()
    q('[data-tip]').hidden = true
    q('[data-compare]').replaceChildren()
  }

  function render(r, d, arrival, alternative, increase) {
    const temp = d.kind === '临时班'
    const total = '¥' + Number(r.total).toFixed(2)
    const average = ((Number(r.total) * 60) / arrival).toFixed(2)
    const good = Number(r.strict) * 60
    const paid = (r.basis === 'B' ? Number(r.effective) : Number(r.strict)) * 60
    const bonus = paid - good
    q('[data-message]').hidden = true
    q('[data-mobile-warning]').textContent = ''
    q('[data-steps]').innerHTML = calculationSteps(rule, day, r, arrival)
    q('[data-total]').textContent = q('[data-mobile]').textContent = total
    q('[data-mobile-hour]').textContent = '平均 ' + average + ' 元/小时'
    q('[data-average]').textContent = `按在场 ${duration(arrival)} 平均，每小时 ${average} 元`
    q('[data-result]').innerHTML = `<h3>这笔钱由什么组成？</h3>${breakdown(r, temp)}
      <div class="sp-math">${
        temp
          ? `${duration(paid)} 按每小时 ${nice(rule.temp[day])} 元计算。没有整班津贴和上传奖励。`
          : `上传 ${d.uploaded_minutes} 分钟，其中 ${nice(good)} 分钟通过了检查。`
      }
         ${bonus > 0.00001 ? `另有 ${d.gap_minutes} 分钟仅手套受力信号没通过，按 ${nice(100 * rule.comp)}% 补计 ${nice(bonus)} 分钟，共按 ${nice(paid)} 分钟算。` : ''}
         ${!d.uploaded_minutes ? '没有上传记录时，需要先核实出勤和数据情况，不能凭试算领取工资。' : ''}</div>`
    const tip = q('[data-tip]')
    tip.hidden = false
    const diff = alternative && Math.round((+alternative.total - +r.total) * 100)
    tip.innerHTML =
      diff > 0
        ? `<h3>${glyph('trend')} 多合格 ${increase} 分钟会怎样？</h3>
      <p>班次和上传时间相同，预计多 <b>${(diff / 100).toFixed(2)} 元</b>，当天共 <b>${Number(alternative.total).toFixed(2)} 元</b>。</p>`
        : `<h3>${glyph('trend')} 怎样减少返工？</h3><p>录制时让镜头看清两只手套上的定位码，跟着示范做完整个动作。发现设备异常先联系领班。</p>`
    if (adminView) q('[data-compare]').innerHTML = adminView(r)
  }

  function update(immediate = false) {
    clearTimeout(timer)
    const ticket = ++seq
    const index = kind.selectedIndex,
      temp = index === 3,
      multi = index > 3
    const arrival = +hours.value
    const total = +uploaded.value
    const isRate = method === 'rate'
    const good = isRate ? (total * +rate.value) / 100 : +passed.value
    const dayRate = nice(rule.base[day])
    q('[data-recap]').textContent = dayNames[day] + ' · ' + (multi ? shifts[index][1] : kind.value)
    q('[data-shift-help]').textContent = temp
      ? '全天只有临时班，按合格时间计费。在场时长只用来计算平均每小时收入。'
      : multi
        ? '请把同一天各段时间加起来填，包含临时班。当天津贴按全部登记时间算，上传和合格时间也按全天合计。'
        : `按时上满 ${duration(arrival)} 并交接，整班津贴 ${nice(rule.model === 'V1' ? rule.legacyBase[day] : (arrival * dayRate) / 60)} 元。${rule.model === 'V1' ? '' : '这笔基础收入按每小时 ' + dayRate + ' 元算。'}`
    q('[data-guide]').innerHTML = payGuide(rule, day, temp)
    for (const btn of root.querySelectorAll('[data-day]'))
      btn.setAttribute('aria-pressed', +btn.dataset.day === day)
    for (const btn of root.querySelectorAll('[data-method]'))
      btn.setAttribute('aria-pressed', btn.dataset.method === method)
    rate.parentElement.hidden = !isRate
    passed.parentElement.hidden = isRate
    const maximum = Math.min(1440, Math.max(0, arrival))
    uploaded.max = maximum
    passed.max = total
    q('[data-upload-end]').textContent = duration(maximum)
    q('[data-upload-time]').textContent = duration(total)
    q('[data-passed-time]').textContent = isRate
      ? `合格 ${nice(good)} 分钟`
      : `约占 ${total > 0 ? nice((100 * good) / total) : 0}%`
    q('[data-pass-help]').textContent = isRate
      ? '通过比例是指上传的录制里有多少合格。比如 70% 就是每上传 10 分钟，有 7 分钟通过检查。'
      : '填检查后直接合格的录制分钟数。只有手套信号没通过的时间，可以在下方单独填写。'
    q('[data-from]').textContent = isRate ? '0%' : '0 分钟'
    q('[data-to]').textContent = isRate ? '100%' : total + ' 分钟'
    paintRange(slide('uploaded'), maximum, total, duration(total))
    paintRange(
      slide('quality'),
      isRate ? 100 : total,
      isRate ? +rate.value : good,
      isRate ? rate.value + '%' : duration(good),
    )
    if (!hours.validity.valid) return feedback('在场时间请填 1 到 1440 之间的整数分钟。')
    if (!uploaded.validity.valid)
      return feedback(`上传时间请填 0 到 ${arrival} 之间的整数分钟，不能超过在场时间。`)
    if (isRate && !rate.validity.valid) return feedback('通过比例请填 0 到 100 之间的数字，最多两位小数。')
    if (!isRate && !passed.validity.valid)
      return feedback(`合格时间请填 0 到 ${total} 之间的整数分钟，不能超过上传时间。`)
    const available = Math.floor(total - good + 1e-8)
    if (!gap.validity.valid || +gap.value > available) {
      q('[data-gap]').open = true
      return feedback(`只有手套信号没通过的时间不能超过剩余时间。请填 0 到 ${available} 之间的整数分钟。`)
    }
    const data = { kind: kind.value, holiday: !!day, uploaded_minutes: total, gap_minutes: +gap.value }
    if (multi) data.minutes = arrival
    if (isRate) data.rate = +rate.value
    else data.passed_minutes = good
    const target = Math.min(total - +gap.value, Math.floor(good + 30 + 1e-8))
    const increase = +nice(target - good)
    root.setAttribute('aria-busy', 'true')
    timer = setTimeout(
      async () => {
        try {
          const next = { ...data, passed_minutes: target }
          delete next.rate
          const [result, alternative] = await Promise.all([
            calc(data),
            increase >= 1 ? Promise.resolve(calc(next)).catch(() => null) : null,
          ])
          if (ticket !== seq || !root.isConnected) return
          render(result, data, arrival, alternative, increase)
        } catch {
          if (ticket === seq) feedback('暂时算不出结果，请检查网络后再试。')
        } finally {
          if (ticket === seq) root.removeAttribute('aria-busy')
        }
      },
      immediate ? 0 : 110,
    )
  }

  root.addEventListener('input', (e) => {
    const target = e.target
    if (target === kind) updateShift()
    if (target === slide('uploaded')) uploaded.value = target.value
    if (target === slide('quality')) field(method).value = target.value
    update()
  })
  root.addEventListener('click', (e) => {
    const btn = e.target.closest('button')
    if (!btn) return
    if (btn.hasAttribute('data-reset')) {
      method = 'rate'
      day = 0
      kind.selectedIndex = 1
      uploaded.value = 180
      rate.value = 70
      gap.value = 0
      passed.value = 126
      q('[data-gap]').open = false
      updateShift()
    } else if (btn.hasAttribute('data-day')) {
      day = +btn.dataset.day
    } else if (btn.dataset.method && btn.dataset.method !== method) {
      method = btn.dataset.method
      if (method === 'rate') rate.value = +uploaded.value ? nice((+passed.value * 100) / +uploaded.value) : '0'
      else passed.value = Math.round((+uploaded.value * +rate.value) / 100)
    } else return
    update(true)
  })
  updateShift()
  update(true)
}
