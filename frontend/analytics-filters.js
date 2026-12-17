import { can, esc, modal, toast } from './ui.js'

const groups = [
  ['task_id', '任务名称', '任务名称或 ID'],
  ['device_id', '设备号', '设备名或客户端 ID'],
  ['day', '采集日期', '日期或星期'],
  ['user_id', '采集员', '姓名或人员 ID'],
]
const week = ['日', '一', '二', '三', '四', '五', '六']
const byName = (a, b) =>
  a.name.localeCompare(b.name, 'zh-CN', { numeric: true }) ||
  a.id.localeCompare(b.id, 'zh-CN', { numeric: true })

function dates(start, end, synced) {
  const rows = []
  const known = new Set(synced)
  for (let t = Date.parse(end); t >= Date.parse(start); t -= 86400000) {
    const d = new Date(t),
      id = d.toISOString().slice(0, 10)
    rows.push({ id, name: id, meta: '星期' + week[d.getUTCDay()] + (known.has(id) ? '' : ' · 未同步') })
  }
  return rows
}

function choose(label, hint, rows, current, apply) {
  const selected = new Set(current)
  const box = modal(
    '选择' + label,
    `<div class="pick-list">
   <input type="search" aria-label="搜索${label}" placeholder="搜索${hint}" autocomplete="off">
   <div class="toolbar"><button data-all>全选搜索结果</button><button data-clear>清空勾选</button><div class="grow"></div><small data-count></small></div>
   <div class="pick-rows" role="group" aria-label="${label}选项"></div>
   <small>不勾选时显示全部。可多次搜索，已勾选项会保留。</small>
   <div class="toolbar"><strong aria-live="polite"></strong><div class="grow"></div><button data-cancel>取消</button><button class="primary" data-ok>确定</button></div>
 </div>`,
  )
  const q = (s) => box.querySelector(s)
  const root = q('.pick-rows'),
    input = q('input[type=search]')
  let results = []
  function update() {
    q('strong').textContent = '已选 ' + selected.size + ' 项'
    q('[data-ok]').textContent = selected.size ? '确定（' + selected.size + '）' : '确定 · 全部'
    q('[data-all]').disabled = !results.length || results.every((v) => selected.has(v.id))
    q('[data-clear]').disabled = !selected.size
  }
  function draw() {
    const keyword = input.value.trim().toLocaleLowerCase()
    results = rows.filter((x) =>
      (x.name + ' ' + x.id + ' ' + (x.meta || '')).toLocaleLowerCase().includes(keyword),
    )
    q('[data-count]').textContent = results.length + ' / ' + rows.length + ' 项'
    root.innerHTML =
      results
        .map(
          (x, i) =>
            `<label><input type="checkbox" data-idx="${i}" ${selected.has(x.id) ? 'checked' : ''}><span>${esc(x.name)}</span><small>${esc(x.meta || (x.name === x.id ? '' : 'ID ' + x.id))}</small></label>`,
        )
        .join('') || '<p class="empty">没有匹配项</p>'
    root.scrollTop = 0
    update()
  }
  root.onchange = (e) => {
    const row = results[Number(e.target.dataset.idx)]
    if (e.target.checked) selected.add(row.id)
    else selected.delete(row.id)
    update()
  }
  input.oninput = draw
  q('[data-all]').onclick = () => {
    results.forEach((x) => selected.add(x.id))
    draw()
  }
  q('[data-clear]').onclick = () => {
    selected.clear()
    draw()
  }
  q('[data-cancel]').onclick = box.close
  q('[data-ok]').onclick = () => {
    box.close()
    apply([...selected])
  }
  draw()
  input.focus()
}

export function filters(form, r, state, run) {
  const q = (s) => form.querySelector(s)
  const available = groups.filter(([key]) => key !== 'user_id' || can('pay'))
  const fields = Object.fromEntries(available.map(([k]) => [k, state[k] || []]))
  const choices = { ...r.choices, day: dates(r.start, r.end, r.syncedDates) }
  for (const [k] of available) {
    if (k !== 'day') choices[k].sort(byName)
    const ids = new Set(choices[k].map((row) => row.id))
    for (const id of fields[k])
      if (!ids.has(id)) choices[k].unshift({ id, name: id, meta: '本区间无记录' })
  }
  function apply(changes = {}) {
    if (!form.reportValidity()) return
    const start = form.elements.start.value,
      end = form.elements.end.value
    if (end < start || Date.parse(end) - Date.parse(start) > 365 * 86400000)
      return toast('请选择 1 至 366 天')
    const next = { start, end, ...fields, ...changes }
    if (start !== r.start || end !== r.end) next.day = []
    return run(next)
  }
  form.onsubmit = (e) => {
    e.preventDefault()
    apply()
  }
  const row = document.createElement('div')
  row.className = 'conditions'
  row.innerHTML =
    available
      .map(([k, label]) => {
        const n = fields[k].length
        const single = n === 1 ? choices[k].find((x) => x.id === fields[k][0])?.name : ''
        return `<button type="button" class="pick-trigger ${n ? 'picked' : ''}" aria-haspopup="dialog" data-pick="${k}"><span>${label}</span><b>${esc(single || (n ? '已选 ' + n + ' 项' : '全部'))}</b><i aria-hidden="true">⌄</i></button>`
      })
      .join('') + '<button type="button" id="clear-cloud">清空筛选</button>'
  form.append(row)
  for (const [k, label, hint] of available) {
    q('[data-pick="' + k + '"]').onclick = async () => {
      if (form.elements.start.value !== r.start || form.elements.end.value !== r.end) {
        const newForm = await apply()
        newForm?.querySelector('[data-pick="' + k + '"]')?.click()
        return
      }
      choose(label, hint, choices[k], fields[k], (items) => apply({ [k]: items }))
    }
  }
  q('#clear-cloud').onclick = () => run({ start: r.start, end: r.end })
  const selected = available.filter(([k]) => fields[k].length)
  if (selected.length) {
    const summary = document.createElement('div')
    summary.className = 'toolbar picked-summary'
    summary.innerHTML =
      selected
        .map(([k, label]) => {
          const requested = new Set(fields[k])
          const tags = choices[k].filter((x) => requested.has(x.id)).map((x) => x.name)
          const text =
            tags.slice(0, 3).join('、') + (tags.length > 3 ? ' 等 ' + tags.length + ' 项' : '')
          return `<button type="button" data-remove="${k}" aria-label="取消${label}筛选"><span>${label} · ${esc(text)}</span> ×</button>`
        })
        .join('') + `<small>匹配 ${r.matchedRows} 条贡献明细</small>`
    for (const btn of summary.querySelectorAll('button'))
      btn.onclick = () => apply({ [btn.dataset.remove]: [] })
    form.append(summary)
  } else {
    q('#clear-cloud').disabled = true
  }
}
