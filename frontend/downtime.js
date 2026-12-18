import { api, esc, modal, options, toast } from './ui.js'

const display = (stamp) => (stamp ? stamp.slice(0, 16).replace('T', ' ') : '待恢复')
const period = (e) => display(e.start) + ' 至 ' + display(e.end)
const label = (d) => (d.name === d.id ? d.name : d.name + ' · ' + d.id)
const status = (e, clock) =>
  e.void_at ? '已作废' : e.start > clock ? '未开始' : e.end && e.end <= clock ? '已结束' : '生效中'
const mode = (s) => (s === '在用' ? 'ready' : s.includes('备用') ? 'spare' : 'paused')

export async function downtime(el, params) {
  const r = await api('/work/downtime')
  const units = r.devices.sort((a, b) => a.name.localeCompare(b.name, 'zh', { numeric: true }))
  const current = new Map(r.entries.map((e) => [e.id, e]))
  const names = Object.fromEntries(units.map((d) => [d.id, label(d)]))
  const former = Object.fromEntries(
    units.flatMap((d) =>
      d.previous.map((entry) => [entry.id, label(entry) + ' · 原设备（截至 ' + entry.until + '）']),
    ),
  )
  const initial = units.find((d) => d.aliases.includes(params.get('device')))?.id
  const editable = r.editable && units.length > 0
  el.innerHTML = `<section class="panel stack dt">
    <header><div><h2>停机与备用</h2><small>按上海时间登记，停机和备用时段会从排班可用设备数中扣除。</small></div>
    <div class="toolbar"><a href="#devices">设备组合</a><a href="#schedules">排班中心 →</a></div></header>
    <div class="dt-head"><div><strong>${r.available} 台可排</strong>　共 ${units.length} 台设备<br><small>截至 ${display(r.now)}　换机前后按同一工位计算</small></div>
    <div class="toolbar"><button data-dt-reload>刷新</button>${editable ? '<button data-dt-add class="primary">登记停机 / 备用</button>' : !r.editable ? '<span class="badge">只读</span>' : ''}</div></div>
    <div class="dt-grid">${
      units
        .map((d) => {
          const record = current.get(d.current)
          const flag = d.status === '停机' ? '严重异常停机' : d.status
          return `<article class="dt-unit ${mode(d.status)}">
        <header><b>${esc(d.name)}</b><span>${flag}</span></header>
        ${d.previous.map((e) => `<small>${esc(e.until)} 替换 ${esc(e.name)}</small>`).join('')}
        ${
          record
            ? `<small>${period(record)}</small><div>${esc(record.reason)}</div>`
            : d.status === '在用'
              ? '<small>当前可安排采集</small>'
              : `<small>${d.status === '维护' ? '当前处于维护时段。' : '请在本地主机配置中核对状态。'}</small>`
        }
        <div class="toolbar"><button data-dt-filter="${esc(d.id)}">查看记录</button>
        ${editable && d.status === '在用' ? `<button data-dt-change="${esc(d.id)}">停机 / 备用</button>` : ''}
        ${editable && record && !record.end ? `<button data-dt-restore="${record.id}" class="primary">恢复使用</button>` : ''}</div>
      </article>`
        })
        .join('') || '<small>当前场地尚未关联设备。</small>'
    }</div>
    <small>登记后，已有班次保留。请在排班中心核对受影响的人员，必要时更换设备。单日未上传不会自动判定为停机。</small>
  </section>
  <section class="panel stack dt">
    <header><h2>停机与备用记录</h2><select data-dt-select aria-label="按设备筛选记录">${options({ '': '全部设备', ...names }, initial)}</select></header>
    <div data-dt-history></div>
  </section>`
  const filter = el.querySelector('[data-dt-select]'),
    history = el.querySelector('[data-dt-history]')
  function render() {
    const entries = r.entries.filter((e) => !filter.value || e.station === filter.value)
    history.innerHTML =
      entries
        .map(
          (e) => `<details class="dt-entry">
      <summary><b>${esc(e.label)} · ${e.kind}</b><span>${period(e)}</span><span class="badge">${status(e, r.now)}</span></summary>
      <div class="stack"><span>${esc(e.reason)}</span><small>${esc(e.actor)} 登记于 ${display(e.stamp)}</small>
      ${e.retired ? '<small>已换机，旧设备的停机或备用时段截至换机日结束。</small>' : ''}
      ${e.restored_by ? `<small>${esc(e.restored_by)} 于 ${display(e.restored_at)} 登记恢复 · ${esc(e.restore_reason)}</small>` : ''}
      ${e.void_at ? `<small>${esc(e.void_by)} 于 ${display(e.void_at)} 作废 · ${esc(e.void_reason)}</small>` : ''}
      ${
        !e.void_at && r.editable
          ? `<div class="toolbar">
        ${!e.end ? `<button data-dt-restore="${e.id}">恢复使用</button>` : ''}
        ${r.correct ? `<button data-dt-void="${e.id}">作废误登</button>` : ''}
      </div>`
          : ''
      }</div>
      </details>`,
        )
        .join('') || '<small>未查到停机或备用记录。</small>'
  }
  const reload = () => downtime(el, new URLSearchParams({ device: filter.value }))
  function edit(action, source, device) {
    // A tab can stay open between a failure and recovery. Default each dialog to
    // the current Shanghai minute, not the time when the page first loaded.
    const stamp = new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 16)
    const close = action === '恢复',
      remove = action === '作废'
    const box = modal(
      close ? '恢复使用' : remove ? '作废误登' : '登记停机 / 备用',
      `<form class="stack dt-form">
      ${
        source
          ? `<p>${esc(source.label)} · ${source.kind}<br>${period(source)}<br>${esc(source.reason)}</p>`
          : `
        <label>设备号<select name="device" required>${options({ '': '请选择设备', ...names, ...former }, device || filter.value)}</select></label>
        <label>状态<select name="action"><option value="停机">严重异常停机</option><option value="备用">设为备用</option></select></label>
        <label>开始时间<input name="start" type="datetime-local" step="60" value="${stamp}" required></label>`
      }
      ${
        remove
          ? '<small>作废后此时段将不再影响排班，原始记录会保留。正常恢复请登记恢复时间。</small>'
          : `
        <label>恢复时间${close ? '' : '（选填）'}<input name="end" type="datetime-local" step="60" ${close ? `required value="${stamp}"` : ''}></label>
        <small>${close ? '从该分钟起解除本次限制。' : '不知道何时恢复请留空，设备会持续停用，直到登记恢复。'}</small>`
      }
      <label>${close ? '恢复说明' : remove ? '作废原因' : '原因'}<textarea required name="reason" rows="3" maxlength="240"></textarea></label>
      <button class="primary" type="submit">${close ? '确认恢复' : remove ? '确认作废' : '保存记录'}</button>
    </form>`,
    )
    const form = box.querySelector('form')
    form.onsubmit = async (ev) => {
      ev.preventDefault()
      const fields = Object.fromEntries(new FormData(form))
      if (fields.end === '') delete fields.end
      if (fields.end && fields.end <= (fields.start || source?.start))
        return toast('恢复时间须晚于开始时间')
      const data = source ? { ...fields, id: source.id, revision: source.revision, action } : fields
      const submit = form.querySelector('[type=submit]')
      submit.disabled = true
      try {
        await api('/work/downtime', data)
        box.close()
        filter.value = source?.station || units.find((d) => d.aliases.includes(fields.device))?.id || ''
        toast('已保存，请核对当前排班')
        await reload()
      } finally {
        submit.disabled = false
      }
    }
  }
  filter.onchange = render
  el.onclick = (e) => {
    const b = e.target.closest('button')
    if (!b) return
    if (b.hasAttribute('data-dt-reload')) return reload()
    if (b.hasAttribute('data-dt-add') || b.dataset.dtChange) return edit(null, null, b.dataset.dtChange)
    if (b.dataset.dtFilter) {
      filter.value = b.dataset.dtFilter
      render()
      history.parentElement.scrollIntoView({ block: 'nearest' })
      return
    }
    if (b.dataset.dtRestore) return edit('恢复', current.get(+b.dataset.dtRestore))
    if (b.dataset.dtVoid) return edit('作废', current.get(+b.dataset.dtVoid))
  }
  render()
  if (editable && params.has('register') && initial) edit(null, null, initial)
}
