// Shared by the anonymous project page, the calculator and the offline handout.
export const shifts = [
  ['早班', '08:30–12:30', 240, 'dawn'],
  ['中班', '12:30–17:30', 300, 'day'],
  ['晚班', '17:30–22:30', 300, 'moon'],
  ['临时班', '单独约时间', 180, 'clock'],
  ['多整班', '同一天上多个整班', 540],
  ['整班＋临时', '同一天整班加临时班', 450],
]
export const dayNames = ['工作日', '周末及节假日']
export const nice = (n) => String(+Number(n).toFixed(2))
export function duration(minutes) {
  const v = +nice(minutes)
  const hours = Math.floor(v / 60)
  return (hours ? hours + ' 小时' : '') + (v % 60 || !hours ? ' ' + nice(v % 60) + ' 分钟' : '')
}

export function glyph(icon) {
  const lines = {
    dawn: 'M2 19h20M3 15h18M7 15a5 5 0 0 1 10 0M12 7V2m-3 3 3-3 3 3M4 8l2 2m12 0 2-2',
    day: 'M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5',
    moon: 'M21 14A9.5 9.5 0 0 1 10 3a9 9 0 1 0 11 11ZM17 3v6m-3-3h6',
    clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 7v5l3 2',
    calc: 'M6 2h12q2 0 2 2v16q0 2-2 2H6q-2 0-2-2V4q0-2 2-2ZM8 7h8M8 12h.3m3.5 0h.4m3.5 0h.3M8 17h.3m3.5 0h.4m3.5 0h.3',
    card: 'M4 5h16q2 0 2 2v10q0 2-2 2H4q-2 0-2-2V7q0-2 2-2ZM2 10h20M6 15h3',
    paper: 'M5 3h10l4 4v14H5zM14 3v5h5M9 12h6m-6 4h4',
    arrow: 'M4 12h16m-6-6 6 6-6 6',
    check: 'M4 12l5 5L20 6',
    reset: 'M3 11a9 9 0 1 1 2 7M3 5v6h6',
    trend: 'M3 17l7-7 4 4 7-8M15 6h6v6',
    shield: 'M12 2 3.5 6v6q0 6 8.5 10 8.5-4 8.5-10V6ZM8 12l3 3 5-6',
    calendar: 'M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2ZM7 3v4m10-4v4M3 10h18m-13 5h3',
  }
  return `<svg class="sp-icon" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${lines[icon]}"/></svg>`
}

export function daySwitch(day = 0) {
  return `<div class="sp-switch" role="group" aria-label="工作日期类型">${dayNames
    .map((label, i) => `<button type="button" data-day="${i}" aria-pressed="${day === i}">${label}</button>`)
    .join('')}</div>`
}

export function allowance(rule, idx, holiday) {
  if (idx === 3) return 0
  if (rule.model === 'V1') return +rule.legacyBase[holiday]
  return (+rule.base[holiday] * shifts[idx][2]) / 60
}

export function calculationSteps(rule, day, r, minutes) {
  if (rule.model !== 'V2' || !r) return ''
  const rate = (key) => nice(rule[key][day])
  const paid = 60 * +(r.basis === 'B' ? r.effective : r.strict)
  const up = 60 * +r.uploaded
  function explain(title, value, pieces) {
    const text = pieces
      .filter(([m]) => m > 0.00001)
      .map(([m, key]) => `${nice(m)} 分钟按每小时 ${rate(key)} 元算`)
      .join('，接下来 ')
    return `<li><b>${title}　${Number(value).toFixed(2)} 元</b><br>${text || '没有这部分计费时间'}。</li>`
  }
  return `<div class="sp-detail-list"><h3>这次的计算过程</h3><ul>${
    r.kind === '临时班'
      ? explain('合格时间收入', r.performance, [[paid, 'temp']])
      : explain('整班津贴', r.base, [[minutes, 'base']]) +
        explain('上传奖励', r.bonus, [
          [Math.min(up, 120), 'upload1'],
          [up - 120, 'upload2'],
        ]) +
        explain('合格时间收入', r.performance, [
          [Math.min(paid, 60), 'tier1'],
          [Math.min(paid - 60, 60), 'tier2'],
          [paid - 120, 'tier3'],
        ])
  }</ul></div>`
}

export function payGuide(rule, day, temp = false) {
  const rate = (k) => nice(rule[k][day])
  const per = (keys) =>
    keys.map(([part, key]) => `<div><span>${part}</span><b>${rate(key)} 元 / 小时</b></div>`).join('')
  const first = rule.model === 'V1'
  return `<div class="sp-guide">
    <p>${dayNames[day]} · ${temp ? '全天只上临时班' : '当天有整班'}</p>
    ${
      temp
        ? `只按合格时间计费，每小时 ${rate('temp')} 元。没有整班津贴和上传奖励。`
        : first
          ? `整班津贴 ${rate('legacyBase')} 元。上传满 ${nice(rule.threshold)} 小时，另加 ${rate('legacyBonus')} 元。合格时间每小时从 ${nice(rule.floor)} 元起，超过 2 小时后，每多 1 小时，全部合格时间的单价提高 ${rate('legacyStep')} 元，最高每小时 ${nice(rule.cap)} 元。`
          : `<div class="sp-prices">
      <section><b>按时做完整班并交接</b>${per([['整班津贴', 'base']])}</section>
      <section><b>成功上传的奖励</b>${per([
        ['前 2 小时', 'upload1'],
        ['超过 2 小时的部分', 'upload2'],
      ])}</section>
      <section><b>按合格时间算的钱</b>${per([
        ['第 1 小时', 'tier1'],
        ['第 2 小时', 'tier2'],
        ['超过 2 小时的部分', 'tier3'],
      ])}</section>
    </div><p>不足 1 小时按实际时间算。只有超过分界线的那段时间用新单价。比如合格 90 分钟，前 60 分钟算 ${rate('tier1')} 元，后 30 分钟算 ${nice(+rate('tier2') / 2)} 元。</p>`
    }
    ${rule.basis === 'B' && +rule.comp > 0 ? `<p>如果一段记录只有手套的受力信号没通过，审核确认后，这段时间按 ${nice(+rule.comp * 100)}% 计入工资。其他没通过的时间不按这个比例补。</p>` : ''}
    </div>`
}

export function breakdown(result, temp = false) {
  const lines = temp
    ? [['合格时间收入', 'performance', 'good']]
    : [
        ['整班津贴', 'base', 'fixed'],
        ['上传奖励', 'bonus', 'upload'],
        ['合格时间收入', 'performance', 'good'],
      ]
  const values = lines.map(([, key]) => Math.round(Number(result[key]) * 100))
  const diff = values.reduce((a, b) => a + b, 0) !== Math.round(Number(result.total) * 100)
  return `<div class="sp-strip" aria-hidden="true">${lines
    .map(([, , key], i) => `<span class="sp-${key}" style="flex:${values[i]}"></span>`)
    .join('')}</div>
    <div class="sp-parts">${lines
      .map(
        ([title, key, cls]) =>
          `<div><span><i class="sp-${cls}"></i>${title}</span><b>¥${Number(result[key]).toFixed(2)}</b></div>`,
      )
      .join('')}</div>
    ${diff ? '<small>每项单独显示到分，加起来可能差 1 分。总额按未取整的金额相加后计算。</small>' : ''}`
}
