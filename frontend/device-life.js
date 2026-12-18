import { api, esc, modal, options, toast } from './ui.js'

function duration(ms) {
  if (ms == null) return '待同步'
  return ms && ms < 18000 ? '不足 0.01 h' : (ms / 3600000).toFixed(2) + ' h'
}
const list = (items) => Object.fromEntries(items.map((v) => [v, v]))
const label = (device, name) => (device === name ? device : name + ' · ' + device)

function coverage(u) {
  return [
    u.unsynced && u.unsynced + ' 天未同步',
    u.absent && u.absent + ' 天未上报',
    u.partial && u.partial + ' 天时长待核',
    ...u.splitDays.map((d) => d + ' 录制中更换，整日暂不归属（' + duration(u.splitUploads[d]) + '）'),
  ]
    .filter(Boolean)
    .join(' · ')
}

export async function life(el, params) {
  const r = await api('/work/life')
  const devices = Object.fromEntries(
    Object.entries(r.devices).map(([id, name]) => [id, label(id, name)]),
  )
  const assets = new Map(r.assets.map((a) => [a.serial, a.name]))
  const totals = new Map(Object.entries(r.totals))
  const heading = r.site ? esc(r.site) + '名单内上传' : '当前场景上传'
  el.innerHTML = `<section class="panel stack wb life-head">
    <header><h2>更换与寿命</h2><div class="toolbar"><a href="#devices">设备组合</a><a href="#assets">资产履历</a>
      ${r.editable ? `<button class="primary" data-install ${Object.keys(devices).length ? '' : 'disabled'}>登记上机 / 更换</button>` : '<span class="badge">只读</span>'}</div></header>
    <p>按${heading}时长估算部件使用寿命，最近同步采集日 ${r.latest || '—'}。同一编号重新安装后继续累计。</p>
    <div class="toolbar"><select data-life-device aria-label="筛选设备">${options({ '': '全部设备', ...devices }, params.get('device'))}</select>
    <input data-life-serial type="search" aria-label="搜索实物编号" placeholder="搜索实物编号" value="${esc(params.get('serial') || '')}">
    <button data-reload-life>刷新</button></div>
    <small>首次使用请登记上机日期和实物编号。录制中更换的当天无法按零件拆分，整日单列。仅统计已上传的录制，未同步或缺报的时长待核。此处不改动库存。</small>
  </section><section class="panel stack wb"><header><h2>正在使用</h2><small data-life-count></small></header>
  <div class="life-grid" data-mounted></div></section>
  <section class="panel stack wb"><header><h2>更换记录</h2><small>按登记的更换日期倒序</small></header><div data-history-life></div></section>`
  const filter = el.querySelector('[data-life-device]'),
    search = el.querySelector('[data-life-serial]')
  const matching = () =>
    r.entries.filter(
      (e) =>
        (!filter.value || filter.value === e.device) &&
        (e.serial + ' ' + e.old).toLowerCase().includes(search.value.trim().toLowerCase()),
    )
  function render() {
    const entries = matching(),
      current = entries.filter(
        (e) =>
          e.serial && !e.until && e.serial.toLowerCase().includes(search.value.trim().toLowerCase()),
      )
    el.querySelector('[data-life-count]').textContent =
      current.length + ' 件在用 · ' + entries.length + ' 条记录'
    el.querySelector('[data-mounted]').innerHTML =
      current
        .map((e) => {
          const u = e.usage,
            t = totals.get(e.serial)
          return `<article class="life-unit">
        <header><b>${esc(r.devices[e.device])}</b><span class="badge">${esc(e.part)}</span></header>
        <span>${esc(e.serial)}　<small>${esc(assets.get(e.serial) || '未关联资产')}</small></span>
        <div><strong>${duration(t.total)}</strong>　<small>${t.pending ? '已知累计 · 待核' : '累计使用'}</small></div>
        <small>${e.day} 上机 · 本次已报 ${u.reported} 天${t.count > 1 ? ' · 本次 ' + duration(u.uploadedMs) : ''}</small>
        ${coverage(u) ? `<small class="life-note">${esc(coverage(u))}</small>` : ''}
        ${r.editable ? `<button data-swap="${e.id}">更换 / 拆下</button>` : ''}
      </article>`
        })
        .join('') ||
      `<small>${!Object.keys(devices).length ? '当前现场没有已上报设备，请先同步采集数据。' : r.entries.length ? '当前筛选范围没有在用部件。' : '还没有上机记录。首次登记后将自动按录制时长统计。'}</small>`
    el.querySelector('[data-history-life]').innerHTML =
      entries
        .map((e) => {
          const u = e.usage,
            t = totals.get(e.serial)
          const event = e.old
            ? e.serial
              ? esc(e.old) + ' → ' + esc(e.serial)
              : '拆下 ' + esc(e.old)
            : '安装 ' + esc(e.serial)
          const range = u && (u.calendarDays ? u.start + ' 至 ' + u.end : '暂无完整采集日')
          return `<details class="life-record">
        <summary><span>${e.day} · ${esc(e.phase)}</span>
        <span>${esc(r.devices[e.device])} · ${esc(e.part)}</span>
        <b>${event}</b>
          <span>${u ? (e.until ? '已结束' : '在用') + ' · ' + duration(u.uploadedMs) + (u.provisional && u.uploadedMs != null ? ' · 待核' : '') : '已拆下'}</span></summary>
        <div class="stack"><small>设备 ID　${esc(e.device)}　·　${esc(e.actor)} 登记于 ${esc(e.stamp.slice(0, 16).replace('T', ' '))}</small>
          <span>${esc(e.reason)}</span>
          ${
            u
              ? `<span>计入区间　${range} · 已报 ${u.reported} 天${e.until ? ' · ' + e.until + ' ' + e.untilPhase + ' 卸下' : ''}</span>
          <span>实物 ${esc(e.serial)} 共上机 ${t.count} 次 · ${t.pending ? '已知' : ''}累计 ${duration(t.total)}</span>
          ${coverage(u) ? `<small class="life-note">${esc(coverage(u))}</small>` : ''}`
              : ''
          }
          ${r.correct ? `<div class="toolbar"><button data-fix="${e.id}">更正</button><button data-void="${e.id}">撤销记录</button></div>` : ''}
        </div>
      </details>`
        })
        .join('') || '<small>暂无记录</small>'
  }
  function reload() {
    return life(el, new URLSearchParams({ device: filter.value, serial: search.value }))
  }
  function edit(source, action) {
    const fix = action === 'fix',
      remove = action === 'void'
    const selected = source?.device || filter.value
    const title = remove ? '撤销更换记录' : fix ? '更正记录' : source ? '更换 / 拆下' : '登记上机 / 更换'
    const box = modal(
      title,
      `<form class="stack life-editor">
    ${
      remove
        ? `<p>撤销 ${source.day} ${esc(source.part)} 的变更？系统会重新计算前后部件的使用时长。</p>`
        : `
    <div class="grid">
      <label>采集设备<select required name="device">${options({ '': '请选择设备', ...devices }, selected)}</select></label>
      <label>部位<select name="part">${options(list(r.parts), source?.part)}</select></label>
      <label>实际日期<input type="date" name="day" required max="${r.today}" value="${fix ? source.day : r.today}"></label>
      <label>更换时段<select required name="phase">${options({ '': '选择时段', ...list(r.phases) }, fix ? source.phase : '')}</select></label>
    </div>
    <small>录制前换新，当天记给新件。录制后换新，当天记给旧件。录制中换新，当天不计入任何一件。</small>
    <div class="field-note" data-old></div>
    <label>操作<select name="action">${options({ 安装: '安装或更换', 拆下: '只拆下，不装新件' }, fix && !source.serial ? '拆下' : '安装')}</select></label>
    <label>新件编号<input name="serial" maxlength="80" required list="serials" placeholder="可填资产序列号" value="${fix ? esc(source.serial) : ''}"></label>
    <datalist id="serials">${r.assets.map((a) => `<option value="${esc(a.serial)}">${esc(a.name)}</option>`).join('')}</datalist>
    `
    }
    <label>${remove ? '撤销原因' : '登记说明'}<input required name="reason" maxlength="200" value="${fix ? esc(source.reason) : ''}" placeholder="请填写原因"></label>
    <button class="primary">${remove ? '确认撤销' : '保存记录'}</button></form>`,
    )
    const form = box.querySelector('form')
    if (!remove) {
      const { device, part, day, phase, serial } = form.elements,
        choice = form.elements.namedItem('action')
      function preview() {
        const prior = r.entries.find(
          (e) =>
            e.device === device.value &&
            e.part === part.value &&
            (!fix || e.id !== source.id) &&
            (e.day < day.value ||
              (e.day === day.value && r.phases.indexOf(e.phase) < r.phases.indexOf(phase.value))),
        )
        box.querySelector('[data-old]').textContent =
          !device.value || !phase.value || !day.value
            ? '选择设备和时段后显示原件编号。'
            : prior?.serial
              ? '原件编号　' + prior.serial
              : '该时段未登记在用部件。'
        serial.disabled = choice.value === '拆下'
        serial.parentElement.hidden = serial.disabled
      }
      form.onchange = preview
      preview()
    }
    form.onsubmit = async (ev) => {
      ev.preventDefault()
      const fields = Object.fromEntries(new FormData(form))
      const payload = remove
        ? {
            device: source.device,
            part: source.part,
            day: source.day,
            phase: source.phase,
            action: '撤销',
            reason: fields.reason,
          }
        : fields
      ev.submitter.disabled = true
      try {
        await api('/work/life', { ...payload, version: r.version, id: fix || remove ? source.id : null })
        box.close()
        toast(remove ? '记录已撤销' : '记录已保存')
        filter.value = payload.device
        search.value = ''
        await reload()
      } finally {
        ev.submitter.disabled = false
      }
    }
  }
  filter.onchange = search.oninput = render
  el.onclick = (e) => {
    const b = e.target.closest('button')
    if (!b) return
    if (b.hasAttribute('data-reload-life')) return reload()
    if (b.hasAttribute('data-install')) return edit()
    for (const action of ['swap', 'fix', 'void'])
      if (b.dataset[action])
        return edit(
          r.entries.find((e) => e.id === Number(b.dataset[action])),
          action,
        )
  }
  render()
}
