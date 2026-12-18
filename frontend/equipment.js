import { api, esc, modal, options, toast } from './ui.js'
import { recordingSummary } from './workbench.js'

const stamp = (value) => (value ? value.slice(0, 16).replace('T', ' ') : '尚未检查')
const fault = (value) => value === '异常' || value === '故障'
const status = (value) => `<span class="kit-state" data-state="${esc(value)}">${esc(value)}</span>`
const groups = [
  ['手套与连接线', 'gloveL', 'gloveR', 'gloveCable', 'cameraCable'],
  ['定位与视觉', 'emfL', 'emfR', 'headCamera', 'wristCamera'],
  ['控制与系统', 'pedal', 'host', 'network', 'software'],
]
const icons = {
  glove:
    'M8 12V5a1.5 1.5 0 1 1 3 0v6-8a1.5 1.5 0 1 1 3 0v8-6a1.5 1.5 0 1 1 3 0v7-4a1.5 1.5 0 1 1 3 0v6q0 7-6 7h-2q-3 0-5-3l-4-6q1-3 5 0Z',
  cable: 'M4 2v4m4-4v4M3 6h6v2a3 3 0 0 1-6 0ZM6 11v5a4 4 0 0 0 8 0v-4a3.5 3.5 0 0 1 7 0v4m-2 0h4v5h-4Z',
  emf: 'M9 15a4 4 0 1 1 6 0M6 18a8 8 0 1 1 12 0M12 12v10m-3 0h6',
  camera: 'M2 6h20v12H2ZM11 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM19 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z',
  pedal: 'M3 17 6 7l12-2 3 12v3H3ZM3 17h18M8 10l8-1m-9 4 10-1',
  network: 'M2 8q10-9 20 0M5 12q7-7 14 0M8 16q4-4 8 0M12 20h.01',
  software: 'M9 7l-6 5 6 5M15 7l6 5-6 5M14 3l-4 18',
  host: 'M5 2h14v20H5ZM5 9h14M8 6h2m-2 7h2m-2 4h2',
}
function icon(k) {
  const path = k.endsWith('Cable') ? 'cable' : k.endsWith('Camera') ? 'camera' : k.replace(/[LR]$/, '')
  return `<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[path]}"/></svg>`
}
const fieldTitle = (k) =>
  k === 'software' ? '软件版本号' : k === 'network' ? '网络名称' : '资产编号 / 序列号'
const route = (device, action) => '#devices?' + action + '&device=' + encodeURIComponent(device)
const blank = () => ({ asset: '', note: '', status: '待检查' })
const list = (values, selected) => options(Object.fromEntries(values.map((v) => [v, v])), selected)

export async function equipment(el, params) {
  let data,
    selected = params.get('device'),
    partFilter = '',
    logMode = '全部记录',
    all = false
  el.innerHTML = `<section class="panel stack kit" data-fleet></section><section class="panel stack kit" data-unit></section><section class="panel stack kit" data-logs></section><details class="panel kit-output wb"></details>`
  const fleet = el.querySelector('[data-fleet]'),
    unit = el.querySelector('[data-unit]'),
    logs = el.querySelector('[data-logs]')
  recordingSummary(el.querySelector('.kit-output'))
  const active = () => data.devices.find((d) => d.id === selected)
  const labels = () => Object.entries(data.components)
  const issues = (d) => Object.values(d.parts).filter((p) => fault(p.status)).length
  async function reload(id = selected) {
    const fresh = await api('/work/equipment')
    if (!fleet.isConnected) return
    data = fresh
    data.devices.sort((a, b) => a.name.localeCompare(b.name, 'zh', { numeric: true }))
    selected = (data.devices.find((d) => d.id === id || d.aliases.includes(id)) || data.devices[0])?.id
    render()
  }
  function render() {
    const { devices, available, editable } = data
    const affected = devices.filter((d) => issues(d)).length
    const unchecked = devices.filter((d) => d.health === '待检查').length
    fleet.innerHTML = `<header><div><h2>设备组合</h2><small>可排 ${available} / ${devices.length} 台　异常或故障 ${affected} 台　待检查 ${unchecked} 台</small></div>
     <div class="toolbar"><a href="#devices?life">更换与寿命</a><a href="#devices?downtime">停机与备用</a><button data-kit-refresh>刷新</button>${editable ? '<button class="primary" data-kit-new>＋ 新增设备号</button>' : '<span class="badge">只读</span>'}</div></header>
     <div class="kit-fleet">${devices
       .map(
         (
           d,
           i,
         ) => `<button data-kit="${i}" aria-pressed="${d.id === selected}"><span><b>${esc(d.name)}</b>${status(d.health)}</span>
     <span class="kit-gauge" aria-hidden="true">${labels()
       .map(([k]) => `<i data-state="${d.parts[k].status}"></i>`)
       .join('')}</span>
     <small>${esc(d.status)} · ${issues(d) ? issues(d) + ' 项需处理' : Object.values(d.parts).filter((p) => p.status !== '待检查').length + ' / 12 项已检查'}</small></button>`,
       )
       .join('')}</div>`
    const strip = fleet.querySelector('.kit-fleet')
    const card = strip.querySelector('[aria-pressed=true]')
    if (card && strip.scrollWidth > strip.clientWidth)
      strip.scrollLeft = card.offsetLeft - strip.firstElementChild.offsetLeft - 12
    const d = active()
    if (!d) {
      unit.innerHTML = '<p>暂无设备号，请新增设备或先同步现场设备。</p>'
      renderLogs()
      return
    }
    unit.innerHTML = `<header><div><div class="toolbar"><h2>${esc(d.name)}</h2><span class="badge">${esc(d.status)}</span><small>${esc(d.version || '版本未登记')}</small></div>
     <small>${d.updated ? '最后更新 ' + stamp(d.updated) : '待建档，点部件可单独登记'}${d.previous.map((p) => ' · ' + esc(p.until) + ' 替换 ' + esc(p.name)).join('')}</small></div>
     <div class="toolbar">${editable ? `<button data-kit-edit>${d.configured ? '编辑组合' : '创建组合'}</button><button data-kit-issue class="primary">登记异常</button>` : ''}
     <a class="btn" href="${route(d.id, editable && d.status === '在用' ? 'downtime&register' : 'downtime')}">${editable && d.status === '在用' ? '登记停机' : '停机记录'}</a></div></header>
     ${issues(d) ? '<div class="kit-caution">异常记录用于跟踪处理进度。需要停用设备时，请另行登记停机和恢复时间。</div>' : ''}
     <div class="kit-groups">${groups
       .map(
         ([name, ...keys]) =>
           `<section><h3>${name}</h3>${keys
             .map((k) => {
               const p = d.parts[k]
               return `<button class="kit-part" data-component="${k}" title="${esc(p.note || p.asset || data.components[k])}">
       <i>${icon(k)}</i><span><b>${data.components[k]}</b><small>${esc(p.note || p.asset || (k === 'software' ? '未登记版本' : k === 'network' ? '未登记网络' : '未登记编号'))}</small></span>${status(p.status)}</button>`
             })
             .join('')}</section>`,
       )
       .join('')}</div>
     <div class="kit-links"><small>按最近一次人工检查显示健康情况。部件更换后请同步登记使用日期。</small>
     <a href="${route(d.id, 'life')}">本机更换记录 →</a></div>`
    renderLogs()
  }
  function renderLogs() {
    logs.innerHTML = `<header><h2>异常与检查日志</h2><div class="toolbar">
     <select aria-label="日志设备" data-scope>${options({ here: active()?.name || '当前设备', all: '全部设备' }, all ? 'all' : 'here')}</select>
     <select aria-label="日志部件" data-part>${options({ '': '全部部件', ...data.components }, partFilter)}</select>
     <select aria-label="日志类型" data-kind>${list(['全部记录', '异常与故障', '恢复正常'], logMode)}</select></div></header><div data-events></div>`
    const filter = () => {
      all = logs.querySelector('[data-scope]').value === 'all'
      partFilter = logs.querySelector('[data-part]').value
      logMode = logs.querySelector('[data-kind]').value
      const rows = data.entries.filter(
        (e) =>
          (all || e.device === selected) &&
          (!partFilter || e.component === partFilter) &&
          (logMode === '全部记录' ||
            (logMode === '异常与故障' ? fault(e.after.status) : e.action === logMode)),
      )
      let count = 0
      const more = () => {
        count += 15
        logs.querySelector('[data-events]').innerHTML =
          rows
            .slice(0, count)
            .map(
              (
                e,
              ) => `<article class="kit-event"><div><b>${esc(e.name)} · ${data.components[e.component]}</b><small>${stamp(e.stamp)} · ${esc(e.actor)}</small></div>
        <div><div class="toolbar">${status(e.after.status)}<strong>${esc(e.action)}</strong>${e.before.status !== e.after.status ? `<small>${e.before.status} → ${e.after.status}</small>` : ''}</div>
        ${e.before.asset !== e.after.asset ? `<small>${esc(e.before.asset || '未填写')} → ${esc(e.after.asset || '已移除')}</small>` : ''}
        <div>${esc([e.after.note, e.reason].filter(Boolean).join(' · '))}</div></div></article>`,
            )
            .join('') + (rows.length > count ? '<button data-more>查看更多</button>' : '') ||
          '<p class="kit-no-log">没有符合条件的日志</p>'
        const b = logs.querySelector('[data-more]')
        if (b) b.onclick = more
      }
      more()
    }
    logs.onchange = filter
    filter()
  }
  function edit(d, key = '', report = false) {
    const { components, statuses, editable } = data
    const full = !key && !report
    let current = key
    const title = !d
      ? '新增设备号'
      : d.name +
        ' · ' +
        (full ? (d.configured ? '编辑组合' : '创建组合') : report ? '登记异常' : components[key])
    const box = modal(
      title,
      `<form class="stack kit-form">
     ${!d ? `<div class="grid"><label>设备号<input required maxlength="50" name="number" placeholder="如 HNS07"></label><label>初始用途<select name="active"><option value="">备用，暂不占用排班名额</option><option value="yes">在用，增加可排设备</option></select></label></div>` : ''}
     ${report ? `<label>异常部件<select name="component" required>${options({ '': '选择部件', ...components })}</select></label>` : ''}
     ${full ? '<small>填写部件编号或从现场资产中选取。不了解的状态请保留「待检查」。</small>' : ''}
     <datalist id="kit-assets"></datalist>
     <div data-parts></div>
     ${
       editable
         ? `<label>操作备注<input maxlength="240" name="reason" placeholder="例如检查结果、处置方式或复查说明"></label>
       <small>保存会更新部件状态并记入日志。停机和恢复时间在「停机与备用」登记。</small>
       <button type="submit" class="primary" data-kit-save>${full ? '保存组合' : report ? '保存异常记录' : '保存检查记录'}</button>`
         : ''
     }
     </form>`,
    )
    if (full) box.closest('dialog').classList.add('kit-wide')
    const form = box.querySelector('form'),
      parts = box.querySelector('[data-parts]')
    const fields = (k) => {
      const p = d?.parts[k] || blank(),
        state = report ? (fault(p.status) ? p.status : '异常') : p.status
      return `<fieldset data-key="${k}" ${editable ? '' : 'disabled'}><legend>${components[k]}</legend>
       <label>状态<select name="status">${list(report ? ['异常', '故障'] : statuses, state)}</select></label>
       <label>${fieldTitle(k)}<input name="asset" maxlength="100" ${['software', 'network'].includes(k) ? '' : 'list="kit-assets"'} value="${esc(p.asset)}"></label>
       <label>${report ? '异常描述' : '检查说明'}<input name="note" maxlength="240" value="${esc(report ? '' : p.note)}" placeholder="${report ? '请填写异常现象' : '选填'}" ${report ? 'required' : ''}></label></fieldset>`
    }
    function show() {
      parts.innerHTML = full
        ? labels()
            .map(([k]) => fields(k))
            .join('')
        : current
          ? fields(current)
          : ''
    }
    show()
    if (report)
      form.elements.component.onchange = (e) => {
        current = e.target.value
        show()
      }
    if (!editable) return
    api('/assets')
      .then((r) => {
        box.querySelector('datalist').innerHTML = r.items
          .filter((i) => !['出库', '报废', '遗失'].includes(i.status))
          .map((a) => `<option value="${esc(a.serial)}">${esc(a.name)}</option>`)
          .join('')
      })
      .catch(() => {})
    parts.onchange = (e) => {
      if (e.target.name !== 'status') return
      const row = e.target.closest('fieldset'),
        p = d?.parts[row.dataset.key]
      const note = row.querySelector('[name=note]')
      if (fault(p?.status) && e.target.value === '正常' && note.value === p.note) note.value = ''
    }
    form.onsubmit = async (e) => {
      e.preventDefault()
      const entries = {}
      for (const row of form.querySelectorAll('fieldset')) {
        const k = row.dataset.key,
          p = d?.parts[k] || blank()
        const next = Object.fromEntries(
          [...row.querySelectorAll('[name]')].map((i) => [i.name, i.value.trim()]),
        )
        if (!full || Object.keys(next).some((f) => next[f] !== p[f])) entries[k] = next
      }
      const body = {
        revision: d?.revision || 0,
        parts: entries,
        reason:
          form.elements.reason.value.trim() ||
          (report && d.parts[current].note === entries[current].note ? '再次登记异常' : ''),
        ...(d
          ? { device: d.id }
          : { name: form.elements.number.value.trim(), active: !!form.elements.active.value }),
      }
      if (d?.configured && full && !Object.keys(entries).length) return toast('组合没有变化')
      const save = form.querySelector('[type=submit]')
      save.disabled = true
      try {
        const result = await api('/work/equipment', body)
        box.close()
        all = false
        partFilter = ''
        logMode = '全部记录'
        await reload(result.id)
        toast(report ? '异常已登记。若需停机，请点击「登记停机」。' : '设备组合已保存')
      } finally {
        save.disabled = false
      }
    }
  }
  fleet.onclick = (e) => {
    const b = e.target.closest('button')
    if (!b) return
    if (b.hasAttribute('data-kit-refresh')) return reload()
    if (b.hasAttribute('data-kit-new')) return edit(null)
    if (b.dataset.kit != null) {
      selected = data.devices[b.dataset.kit].id
      all = false
      render()
    }
  }
  unit.onclick = (e) => {
    const b = e.target.closest('button')
    if (!b) return
    if (b.hasAttribute('data-kit-edit')) return edit(active())
    if (b.hasAttribute('data-kit-issue')) return edit(active(), '', true)
    if (b.dataset.component) return edit(active(), b.dataset.component)
  }
  await reload()
}
