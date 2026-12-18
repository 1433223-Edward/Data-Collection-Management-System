import { api, user, can, esc, table, modal, toast, today, refresh, form } from './ui.js'

const pairs = (labels) => Object.fromEntries(labels.split(' ').map((k) => [k, k]))
const categories = pairs('触觉手套 EMF 相机 踏板 迷你主机 数据线 网络设备 物料套件 其他')
const status = pairs('可用 使用中 备用 待检测 维修中 已返厂 遗失 报废 出库')
const names = (rows) => Object.fromEntries(rows.map((r) => [r.id, r.name]))
const btn = (key, label, cls = '') => `<button class="${cls}" data-act="${key}">${label}</button>`
const on = (el, key, fn) => (el.querySelector(`[data-act="${key}"]`).onclick = fn)
const hours = (s) => (s == null ? '—' : (s / 3600).toFixed(2))
const pct = (v) => (v == null ? '—' : (v * 100).toFixed(1) + '%')
const pad = (n) => String(n).padStart(2, '0')
const hm = (min) => pad(Math.floor(min / 60)) + ':' + pad(Math.floor(min % 60))
const seconds = (s) => hm(s / 60) + ':' + pad(s % 60)
const labels = {
  录制: '#0f9483',
  登录准备: '#7285ac',
  开录准备: '#709dd6',
  计划维护: '#5e6585',
  上传等待: '#dc962d',
  交接: '#9f6ed5',
  任务切换: '#50b4ca',
  休息: '#8bbc61',
  设备故障: '#df5e5e',
  未排班: '#95a4b6',
  未解释: 'var(--line)',
}
const heading = (title, actions = '') =>
  `<header><h2>${title}</h2><div class="toolbar">${actions}</div></header>`
const panel = (title, id, actions) =>
  `<section class="panel stack">${heading(title, actions)}<div id="${id}"></div></section>`
const chart = (label, n, d, color = 'var(--accent)') =>
  `<header><span>${esc(label)}</span><b>${esc(n)} / ${esc(d)}</b></header><div class="bar"><i style="width:${Math.min(100, (n / d) * 100)}%;background:${color}"></i></div>`

async function devices(el) {
  const { items, maintenance } = await api('/devices'),
    dn = names(items)
  el.innerHTML =
    panel('工位与主机', 'stations', user.readOnly ? '' : btn('new', '登记主机', 'primary')) +
    panel('计划维护', 'service')
  const edit = (r = {}) =>
    form(
      r.id ? '修改主机' : '登记主机',
      {
        name: '名称',
        status: ['状态', pairs('运行 备用 故障')],
        scenarios: '适用场景（逗号分隔，留空不限）?',
      },
      (d) => api('/devices', { ...d, id: r.id }),
      r,
    )
  const service = (s = {}) =>
    form(
      '登记维护区间',
      {
        device_id: ['主机', dn],
        day: ['日期', 'date'],
        start: ['开始', 'time'],
        end: ['结束', 'time'],
        reason: '维护原因',
      },
      async (d) => {
        const minute = (t) => +t.slice(0, 2) * 60 + +t.slice(3, 5)
        const { conflicts } = await api('/devices/maintenance', {
          ...d,
          id: s.id,
          start: minute(d.start),
          end: minute(d.end),
        })
        if (conflicts) toast(`影响 ${conflicts} 个班位，请复核排班`)
      },
      {
        device_id: s.device_id,
        day: s.day || today(),
        start: hm(s.start ?? 510),
        end: hm(s.end ?? 570),
        reason: s.reason,
      },
    )
  if (!user.readOnly) on(el, 'new', () => edit())
  table(
    el.querySelector('#stations'),
    items,
    { id: '编号', name: '主机', status: '状态', scenarios: ['场景', (r) => esc(r.scenarios || '不限')] },
    user.readOnly ? null : () => btn('edit', '修改') + btn('service', '安排维护'),
    (k, r) => (k === 'edit' ? edit(r) : service({ device_id: r.id })),
  )
  table(
    el.querySelector('#service'),
    maintenance.map((r) => ({ ...r, name: dn[r.device_id] })),
    {
      name: '主机',
      day: '日期',
      start: ['开始', (r) => hm(r.start)],
      end: ['结束', (r) => hm(r.end)],
      reason: '维护原因',
    },
    user.readOnly ? null : () => btn('edit', '修改'),
    (_, r) => service(r),
  )
}

function scan(input, multi = false) {
  input.placeholder = '可手输或使用扫码枪'
  if (!window.BarcodeDetector || !navigator.mediaDevices) return
  const button = document.createElement('button')
  button.type = 'button'
  button.textContent = '相机扫码'
  input.parentElement.after(button)
  button.onclick = async () => {
    const detector = new BarcodeDetector({ formats: ['qr_code'] })
    const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } })
    const m = modal('对准资产二维码', '<video muted playsinline style="width:100%"></video>'),
      v = m.querySelector('video')
    m.closest('dialog').addEventListener('close', () =>
      stream.getTracks().forEach((track) => track.stop()),
    )
    v.srcObject = stream
    try {
      await v.play()
      while (m.isConnected) {
        const [result] = await detector.detect(v)
        if (result) {
          input.value = (multi ? input.value + '\n' : '') + result.rawValue.trim()
          m.close()
          return
        }
        await new Promise((resolve) => setTimeout(resolve, 200))
      }
    } catch (e) {
      m.close()
      toast('扫码失败，可手动输入编号')
    }
  }
}

const checkedOut = (r) => ['出库', '报废'].includes(r.status)
const onSite = (r) => !checkedOut(r) && !['已返厂', '遗失'].includes(r.status)
const tally = (rows, test) => rows.filter(test).length
const overview = (cards) =>
  `<div class="ops-counts">${cards.map(([value, label, sub]) => `<div><small>${esc(label)}</small><b>${esc(value)}</b><small>${esc(sub)}</small></div>`).join('')}</div>`
const properties = (fields) =>
  `<dl class="ops-fields">${Object.entries(fields)
    .map(([label, value]) => `<div><dt>${esc(label)}</dt><dd>${esc(value || '—')}</dd></div>`)
    .join('')}</dl>`
const filterbar = (prompt, filters) =>
  `<div class="ops-filter"><input type="search" aria-label="${prompt}" placeholder="${prompt}">${filters
    .map(
      ([name, label, items]) =>
        `<select name="${name}" aria-label="${label}">${Object.entries(items)
          .map(([k, v]) => `<option value="${esc(k)}">${esc(v)}</option>`)
          .join('')}</select>`,
    )
    .join('')}</div>`
function filterList(el, render) {
  const filters = el.querySelector('.ops-filter')
  const update = () => {
    const query = filters.querySelector('input').value.trim().toLowerCase()
    const match = (...values) => !query || values.join(' ').toLowerCase().includes(query)
    render(
      match,
      Object.fromEntries(Array.from(filters.querySelectorAll('select'), (s) => [s.name, s.value])),
    )
  }
  filters.oninput = update
  update()
}

// Keep the same rows, paging, actions and export in both table and phone layouts.
function stockTable(target, rows, columns, ...actions) {
  if (!rows.length) {
    target.innerHTML = '<p class="ops-empty">暂无记录</p>'
    return
  }
  target.classList.add('ops-list')
  const cells = {}
  for (const [key, column] of Object.entries(columns)) {
    const [label, render] = Array.isArray(column) ? column : [column, (r) => esc(r[key] ?? '')]
    cells[key] = [label, (r) => `<span class="ops-caption">${esc(label)}</span>${render(r) || '—'}`]
  }
  table(target, rows, cells, ...actions)
}

async function assetDetails(r, dn = {}) {
  const { qr, movements } = await api('/assets/' + r.id)
  const m = modal(
    r.serial + ' · ' + r.name,
    `<div class="stack"><header><img width="108" height="108" src="data:image/png;base64,${qr}" alt="资产二维码"><a download="${esc(r.serial)}.png" href="data:image/png;base64,${qr}">下载标签</a></header>${properties(
      {
        状态: r.status,
        位置: r.location,
        保管人: r.keeper,
        批次: r.batch,
        入库日期: r.received,
        绑定主机: dn[r.device_id],
        累计录制: r.life && r.life !== '—' ? r.life + ' h' : '',
        手工累计: r.hours != null ? r.hours + ' h' : '',
        故障次数: r.faults != null ? String(r.faults) : '',
        备注: r.notes,
      },
    )}<h3>履历记录</h3><div id="movements"></div></div>`,
  )
  stockTable(
    m.querySelector('#movements'),
    movements.map((x) => ({ ...x, host: dn[x.device_id], operator: x.operator || x.actor })),
    {
      created_at: '时间',
      action: '变更',
      status: '状态',
      location: '位置',
      host: '主机',
      keeper: '保管人',
      operator: '操作人',
      reason: '说明',
      change: '库存增减',
    },
  )
}

async function assets(el) {
  const { items, devices, history } = await api('/assets'),
    dn = names(devices)
  let totals
  if (user.cloudScene && items.length) {
    try {
      totals = new Map(Object.entries((await api('/work/life')).totals))
    } catch {
      toast('录制寿命暂时无法读取，仍可查看资产台账')
    }
  }
  const serial = Object.fromEntries(items.map((r) => [r.id, r.serial]))
  const position = {
    status: ['状态', status],
    location: '所在位置',
    device_id: ['绑定主机（使用中必选）?', { '': '未配对', ...dn }],
    keeper: '保管人?',
  }
  const send = (url, d) => api(url, { ...d, device_id: +d.device_id || null })
  function register() {
    const m = form(
      '资产入库',
      {
        serial: '资产编号 / 序列号',
        name: '名称',
        category: ['类型', categories],
        batch: '批次?',
        side: ['左右手?', { '': '请选择侧别', 左: '左手', 右: '右手' }],
        ...position,
        received: ['入库日期', 'date'],
        hours: ['累计使用小时', 'number'],
        faults: ['累计故障次数', 'number'],
        notes: '备注?',
      },
      (d) => send('/assets', d),
      { received: today(), hours: 0, faults: 0, device_id: '', category: '触觉手套' },
    )
    const { category, side } = m.querySelector('form').elements
    category.onchange = () => {
      const glove = category.value === '触觉手套'
      side.closest('label').hidden = !glove
      side.required = glove
      if (!glove) side.value = ''
    }
    category.onchange()
    scan(m.querySelector('[name=serial]'))
  }
  function replacement(r = {}) {
    const m = form(
      '更换手套',
      {
        old: '当前手套编号',
        new: '替换手套编号',
        reason: '更换原因',
        destination: '原手套去向',
        cable: ['同时更换数据线', 'checkbox'],
      },
      (d) => api('/assets/replace', d),
      { old: r.serial, destination: '收纳箱' },
    )
    for (const key of ['old', 'new']) scan(m.querySelector('[name=' + key + ']'))
  }
  const stock = items.filter((r) => !checkedOut(r))
  const present = stock.filter(onSite)
  const perType = Object.keys(categories).map((k) => [k, tally(present, (r) => r.category === k)])
  const concern = (r) => ['维修中', '待检测', '已返厂', '遗失'].includes(r.status)
  const summary = overview([
    [present.length, '现场实物', '按登记状态统计'],
    [stock.length, '在账资产', '含返厂、遗失，排除出库和报废'],
    [
      tally(present, (r) => r.status === '使用中'),
      '使用中',
      '可用及备用 ' + tally(present, (r) => ['可用', '备用'].includes(r.status)) + ' 件',
    ],
    [tally(stock, concern), '需跟进', '待检测、维修、返厂或遗失'],
  ])
  el.innerHTML =
    `<section class="panel stack">
    ${heading('现场总资产', user.readOnly ? '' : btn('replace', '更换手套') + btn('new', '新增资产', 'primary'))}
    ${summary}
    <div class="ops-breakdown">${perType.map(([k, n]) => `<span>${esc(k)} <b>${n}</b></span>`).join('')}</div>
    <small>按实物编号逐件登记。云端采集端和按数量盘点的物料不直接计入资产件数。${user.cloudScene ? '<a href="#devices?life">查看更换与寿命 →</a>' : ''}</small>
    ${!devices.length && !user.readOnly
      ? user.cloudScene
        ? '<small>使用中资产需绑定主机，请先在 <a href="#devices">设备管理</a> 选择设备号，创建并保存设备组合。</small>'
        : '<small>使用中资产需绑定主机，请先在 <a href="#localDevices">本地主机配置</a> 登记对应主机。</small>'
      : ''}
    </section>
    <section class="panel stack">${heading('资产清单')}
    ${filterbar('搜索名称、编号、位置或保管人', [
      ['category', '资产类型', { '': '全部类型', ...categories }],
      [
        'scope',
        '资产范围',
        {
          stock: '全部在账',
          present: '现场实物',
          attention: '需跟进',
          archive: '出库或报废',
          all: '全部记录',
        },
      ],
      ['state', '资产状态', { '': '全部状态', ...status }],
    ])}
    <div id="ledger"></div></section>` + panel('手套更换记录', 'gloves')
  if (!user.readOnly) {
    on(el, 'new', register)
    on(el, 'replace', () => replacement())
  }
  const rows = items.map((r) => {
    const t = totals?.get(r.serial)
    return {
      ...r,
      host: dn[r.device_id],
      life: t
        ? t.total == null
          ? '待同步'
          : (t.total / 3600000).toFixed(2) + (t.pending ? ' · 待核' : '')
        : '—',
    }
  })
  function action(k, r) {
    if (k === 'edit')
      return form(
        '更新资料 · ' + r.serial,
        {
          name: '资产名称',
          batch: '批次?',
          received: ['入库日期', 'date'],
          notes: ['备注?', 'textarea'],
          reason: '更新原因',
        },
        (d) => api('/assets/update', { ...d, id: r.id }),
        r,
      )
    if (k === 'move')
      return form(
        '流转 · ' + r.serial,
        { ...position, hours_added: ['本次补记使用小时', 'number'], reason: '原因 / 维修或交接说明' },
        (d) => send('/assets/move', { ...d, id: r.id }),
        { ...r, device_id: r.device_id || '', hours_added: 0 },
      )
    if (k === 'replace') return replacement(r)
    return assetDetails(r, dn)
  }
  filterList(el, (match, { scope, state, category }) => {
    const filtered = rows.filter((r) => {
      if ((category && r.category !== category) || (state && r.status !== state)) return false
      if (
        (scope === 'stock' && checkedOut(r)) ||
        (scope === 'present' && !onSite(r)) ||
        (scope === 'archive' && !checkedOut(r)) ||
        (scope === 'attention' && !concern(r))
      )
        return false
      return match(r.name, r.serial, r.host, r.location, r.keeper, r.batch)
    })
    const target = el.querySelector('#ledger')
    if (!filtered.length) {
      target.innerHTML = items.length
        ? '<p class="ops-empty">当前筛选范围内没有资产。</p>'
        : '<p class="ops-empty">尚未登记资产。按实物编号登记后，即可查看分类数量、位置和变更历史。</p>'
      return
    }
    stockTable(
      target,
      filtered,
      {
        name: '资产名称',
        serial: '资产编号',
        category: '类型',
        status: '状态',
        location: '位置',
        keeper: '保管人',
        host: '绑定主机',
        ...(user.cloudScene ? { life: '累计录制 h' } : {}),
      },
      (r) =>
        btn('history', '详情') +
        (user.readOnly
          ? ''
          : btn('edit', '修改') +
            (r.status === '报废' ? '' : btn('move', '流转')) +
            (r.side && r.device_id ? btn('replace', '更换') : '')) +
        (user.cloudScene
          ? `<a href="#devices?life&serial=${encodeURIComponent(r.serial)}" class="btn">寿命</a>`
          : ''),
      action,
    )
  })
  const manage = can('manage')
  stockTable(
    el.querySelector('#gloves'),
    history
      .slice()
      .reverse()
      .map((r) => ({ ...r, host: dn[r.device_id], old: serial[r.old_id], next: serial[r.new_id] })),
    {
      created_at: '更换时间',
      host: '主机',
      side: '侧别',
      old: '原手套',
      next: '新手套',
      reason: '原因',
      destination: '原件去向',
      cable: ['换线', (r) => (r.cable ? '是' : '否')],
      actor: '操作人 ID',
      confirmed_by: ['确认人 ID', (r) => r.confirmed_by || '待确认'],
    },
    (r) => (manage && !r.confirmed_by ? btn('confirm', '确认') : ''),
    async (_, r) => {
      await api('/assets/confirm', { id: r.id })
      refresh()
    },
  )
}

async function inventory(el) {
  const { materials, kits, checks, balance } = await api('/inventory')
  const amounts = new Map()
  for (const row of materials) amounts.set(row.unit, (amounts.get(row.unit) || 0) + row.quantity)
  const counts = overview([
    [materials.length, '散件物料条目', '按名称、规格、单位和位置区分'],
    [tally(materials, (r) => r.quantity === 0), '零库存条目', '保留历次盘点记录'],
    [kits.filter(onSite).length, '现场物料套件', '在账 ' + kits.length + ' 套，已纳入资产清单'],
    [tally(checks, (r) => !r.closed_at), '进行中的扫码盘点', '按资产编号核对'],
  ])
  el.innerHTML =
    `<section class="panel stack">
    ${heading('现场物料清单', user.readOnly ? '' : btn('material', '登记物料', 'primary'))}
    ${counts}
    ${amounts.size ? `<div class="ops-breakdown"><span>散件库存</span>${[...amounts].map(([unit, qty]) => `<span><b>${qty}</b> ${esc(unit)}</span>`).join('')}</div>` : ''}
    <small>散件按数量盘点，带编号的套件从 <a href="#assets">资产履历</a> 自动列出，无需重复登记。任务清单里的物料要求不计作实存。</small>
    ${filterbar('搜索物料、规格、位置或保管人', [
      ['scope', '物料范围', { all: '全部物料', loose: '散件物料', kit: '编号套件', empty: '零库存' }],
    ])}
    <div id="materials"></div>
    </section>` + panel('资产扫码盘点记录', 'checks', user.readOnly ? '' : btn('new', '创建盘点'))
  function edit(r = null) {
    const fields = {
      name: '物料名称',
      spec: '规格 / 型号?',
      location: '存放位置',
      keeper: '保管人?',
      notes: ['备注?', 'textarea'],
    }
    if (!r) Object.assign(fields, { unit: '计量单位（件、盒、卷等）', quantity: ['实存数量', 'number'] })
    else fields.reason = '修改原因'
    const m = form(
      r ? '修改物料 · ' + r.name : '登记散件物料',
      fields,
      (d) =>
        api(
          '/materials',
          r ? { ...r, ...d, action: '更新资料' } : { ...d, action: '登记', reason: '首次登记' },
        ),
      r || { unit: '件' },
    )
    if (!r) {
      const field = m.querySelector('[name=quantity]')
      field.step = 1
      field.min = 0
    }
  }
  if (!user.readOnly) on(el, 'material', () => edit())
  async function itemAction(key, row) {
    if (row.kit) {
      const { items, devices } = await api('/assets')
      const asset = items.find((a) => a.id === row.id)
      if (!asset) return toast('资产信息已变化，请刷新')
      return assetDetails(asset, names(devices))
    }
    const r = materials.find((x) => x.id === row.id)
    if (key === 'edit') return edit(r)
    if (key === 'count') {
      const m = form(
        '盘点 · ' + r.name,
        { quantity: ['实存数量（' + r.unit + '）', 'number'], reason: '盘点或变动说明' },
        (d) => api('/materials', { ...r, ...d, action: '盘点' }),
      )
      const field = m.querySelector('[name=quantity]')
      field.min = 0
      field.step = 1
      field.placeholder = '账面 ' + r.quantity + ' ' + r.unit
      return
    }
    const { movements } = await api('/materials/' + r.id)
    modal(
      r.name + ' · 物料履历',
      `<div class="stack">${movements
        .map((x) => {
          const s = x.snapshot
          return `<article class="ops-trace">
       <header><b>${esc(x.action)} · ${x.quantity} ${esc(s.unit)}</b><span class="badge">${x.change > 0 ? '+' : ''}${x.change}</span></header>
       <small>${esc(x.created_at.slice(0, 16).replace('T', ' '))}　${esc(x.operator || x.actor)}</small>
       <p>${esc(x.reason)}</p>${properties({ 名称: s.name, 规格: s.spec, 存放位置: s.location, 保管人: s.keeper, 备注: s.notes })}</article>`
        })
        .join('')}</div>`,
    )
  }
  const rows = [
    ...materials.map((r) => ({ ...r, type: '散件', qty: r.quantity + ' ' + r.unit })),
    ...kits.map((r) => ({ ...r, kit: true, spec: r.serial, type: '编号套件', qty: r.status })),
  ]
  filterList(el, (match, { scope }) => {
    const filtered = rows.filter(
      (r) =>
        (scope === 'all' ||
          (scope === 'loose' && !r.kit) ||
          (scope === 'kit' && r.kit) ||
          (scope === 'empty' && r.quantity === 0)) &&
        match(r.name, r.spec, r.keeper, r.location, r.notes),
    )
    const target = el.querySelector('#materials')
    if (!filtered.length) {
      target.innerHTML = rows.length
        ? '<p class="ops-empty">当前筛选范围内没有物料。</p>'
        : '<p class="ops-empty">现场还没有登记物料。登记名称、数量和存放位置后，可在此核对实存及变动。</p>'
      return
    }
    stockTable(
      target,
      filtered,
      {
        name: '物料',
        spec: '规格 / 编号',
        qty: '库存 / 状态',
        type: '类型',
        location: '位置',
        keeper: '保管人',
        notes: '备注',
      },
      (r) =>
        btn('detail', '详情') +
        (r.kit
          ? '<a class="btn" href="#assets">资产履历</a>'
          : user.readOnly
            ? ''
            : btn('count', '盘点') + btn('edit', '修改')),
      itemAction,
    )
  })
  el.querySelector('#checks').insertAdjacentHTML(
    'beforebegin',
    `<div class="ops-breakdown">${balance.map((b) => `<span>${esc(b.category)}　应扫 ${b.theory}　遗失 ${b.missing.length}</span>`).join('') || '<small>按资产编号建账后，可按类型扫码盘点。</small>'}</div>`,
  )
  function start(r = {}) {
    const m = form(
      r.id ? '继续盘点' : '创建盘点',
      {
        category: [
          '范围',
          r.id
            ? { [r.category]: r.category }
            : Object.fromEntries(
                balance.filter((b) => b.theory > 0).map((b) => [b.category, b.category]),
              ),
        ],
        scanned: ['新增扫码编号（换行或逗号分隔）?', 'textarea'],
        notes: '交接备注?',
        close: ['完成盘点并锁定结果', 'checkbox'],
      },
      (d) => api('/inventory', { ...d, id: r.id, scanned: d.scanned.split(/[\s,，]+/) }),
      { category: r.category, notes: r.notes },
    )
    scan(m.querySelector('[name=scanned]'), true)
  }
  if (!user.readOnly) {
    on(el, 'new', () => start())
    el.querySelector('[data-act=new]').disabled = !balance.some((b) => b.theory > 0)
  }
  stockTable(
    el.querySelector('#checks'),
    checks
      .slice()
      .reverse()
      .map((r) => ({
        ...r,
        state: r.closed_at ? '已完成' : '盘点中',
        qty: r.expected.length,
        actual: r.scanned.length,
        missing: r.expected.filter((x) => !r.scanned.includes(x)).join('、'),
        extra: r.scanned.filter((x) => !r.expected.includes(x)).join('、'),
      })),
    {
      id: '批次',
      category: '范围',
      state: '进度',
      qty: '理论',
      actual: '实扫',
      missing: '未扫编号',
      extra: '账外编号',
      created_at: '开始',
      closed_at: '完成',
      actor: '负责人 ID',
      notes: '说明',
    },
    (r) => btn('view', '详情') + (user.readOnly || r.closed_at ? '' : btn('scan', '继续扫码')),
    (key, r) =>
      key === 'scan'
        ? start(r)
        : modal(
            '盘点 #' + r.id,
            `<p>应有　${esc(r.expected.join('、'))}</p><p>实扫　${esc(r.scanned.join('、'))}</p><p>未扫　${esc(r.missing || '无')}</p><p>账外　${esc(r.extra || '无')}</p>`,
          ),
  )
}

async function tasks(el) {
  const { items, assignments } = await api('/tasks')
  const tn = names(items)
  const states = pairs('待分配 已分配 录制中 已录制 已上传 待质检 已通过 待返工')
  const fields = {
    name: '任务名称',
    category: '分类?',
    scenario: '场景?',
    status: ['进度', states],
    description: ['任务说明?', 'textarea'],
    instructions: ['操作规范?', 'textarea'],
    priority: ['优先级 1–100', 'number'],
    difficulty: ['难度系数 0.1–10', 'number'],
    deadline: ['截止日期?', 'date'],
    devices: '适用主机 ID（逗号分隔）?',
    material: '套件编号?',
    skill: '培训资格?',
    target: ['目标数量', 'number'],
    target_hours: ['目标小时', 'number'],
    recorded_count: ['已录制', 'number'],
    uploaded_count: ['已上传', 'number'],
    accepted: ['已验收', 'number'],
    rework: ['待返工', 'number'],
  }
  const edit = (r = {}) =>
    form(r.id ? '编辑任务' : '创建任务', fields, (d) => api('/tasks', { ...d, id: r.id }), {
      priority: 1,
      target: 1,
      difficulty: 1,
      target_hours: 0,
      recorded_count: 0,
      uploaded_count: 0,
      accepted: 0,
      rework: 0,
      ...r,
    })
  el.innerHTML =
    `<div class="grid">${Object.keys(states)
      .filter((s) => items.some((r) => r.status === s))
      .map((s) => {
        const subset = items.filter((r) => r.status === s)
        return `<section class="panel stack">${heading(s, `<span class="badge">${subset.length} 项</span>`)}
      ${chart(
        '验收进度',
        subset.reduce((n, r) => n + r.accepted, 0),
        subset.reduce((n, r) => n + r.target, 0),
      )}</section>`
      })
      .join('')}</div>` +
    panel('任务库', 'tasks', btn('new', '创建任务', 'primary')) +
    panel('个人任务与反馈', 'assigned')
  on(el, 'new', () => edit())
  table(
    el.querySelector('#tasks'),
    items,
    {
      id: '编号',
      name: '任务',
      status: '进度',
      priority: '优先级',
      scenario: '场景',
      material: ['套件', (r) => esc(r.material) + (r.ready ? '' : ' · 不可用')],
      remaining: '剩余数量',
      accepted: '已验收',
      target: '目标',
      strict: ['已审严格 h', (r) => (r.strict == null ? '—' : r.strict.toFixed(2))],
      target_hours: '目标 h',
      recorded_count: '已录制',
      uploaded_count: '已上传',
      rework: '返工',
      deadline: '截止日期',
      skill: '资格',
      devices: '适用设备',
    },
    () => btn('edit', '编辑') + btn('assign', '分配 / 反馈'),
    (k, r) => {
      if (k === 'edit') return edit(r)
      if (!r.ready || !Object.keys(r.candidates).length || !Object.keys(r.compatible).length)
        return toast('暂无匹配的物料、设备或合格人员')
      form(
        '个人消息 · ' + r.name,
        {
          user_id: ['合格人员', r.candidates],
          device_id: ['适用设备', r.compatible],
          message: ['任务安排或个人反馈', 'textarea'],
        },
        (d) => api('/tasks/assign', { task_id: r.id, ...d }),
        { message: r.instructions },
      )
    },
  )
  table(
    el.querySelector('#assigned'),
    assignments.reverse().map((r) => ({ ...r, task: tn[r.task_id] })),
    {
      created_at: '时间',
      task: '任务',
      device_id: '主机 ID',
      user_id: '人员 ID',
      message: '内容',
      actor: '操作人 ID',
    },
  )
}

const eventLabels = {
  CLIENT_STARTED: '客户端已启动',
  USER_LOGIN: '人员已登录',
  TASK_SELECTED: '任务已选',
  RECORD_PAGE_ENTERED: '准备开录',
  RECORD_STARTED: '录制中',
  RECORD_STOPPED: '录制结束',
  SAVE_COMPLETED: '已保存',
  UPLOAD_STARTED: '上传中',
  UPLOAD_COMPLETED: '已上传',
  UPLOAD_FAILED: '上传失败',
  UPLOAD_RETRY: '上传重试',
  DEVICE_ERROR: '设备异常',
  DEVICE_RECOVERED: '已恢复',
  GLOVE_CONNECTED: '手套已连接',
  GLOVE_DISCONNECTED: '手套断开',
  CALIBRATION_COMPLETED: '标定完成',
  SHIFT_HANDOVER: '交接中',
  USER_LOGOUT: '已退出',
  HEARTBEAT: '心跳',
  BREAK_STARTED: '休息',
  BREAK_ENDED: '休息结束',
  PRESSURE_WARNING: '压力异常',
}

function detail(r) {
  const m = modal(
    r.name + ' · 开放时段分析',
    `<div class="stack">
    <p>开放 ${hours(r.opening)} h　维护 ${hours(r.maintenance)} h　排班 ${hours(r.scheduled)} h　到场 ${hours(r.attended)} h</p>
    <h3>时间构成</h3>
    ${Object.entries(r.loss)
      .sort((a, b) => b[1] - a[1])
      .map(([l, s]) => chart(l, Math.round(s / 60), r.opening / 60, labels[l]))
      .join('')}
    <p class="muted">单位为分钟。重叠部分优先计录制，只扣除明确阻塞的故障与上传。</p>
    <h3>小时录制占比</h3>
    <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(70px,1fr));gap:6px">${Object.entries(
      r.hourly,
    )
      .map(
        ([h, v]) =>
          `<div style="padding:8px;border:1px solid var(--line);border-radius:6px"><small>${esc(h)}</small><br><b>${v}%</b><div class="bar"><i style="width:${v}%"></i></div></div>`,
      )
      .join('')}</div>
    <h3>交接前后 15 分钟录制占比</h3>
    ${r.handovers.map(([t, a, b]) => `<p>${seconds(t)}　${a}% → ${b}%</p>`).join('') || '暂无交接记录'}
    <h3>异常与效率</h3>
    <p>故障 ${r.faults} 次　${Math.round(r.fault_elapsed / 60)} 分钟　阻塞损失 ${Math.round(r.fault_seconds / 60)} 分钟<br>平均间隔 ${hours(r.mtbf)} h　平均修复 ${hours(r.mttr)} h<br>已审严格率 ${pct(r.strict_rate)}　忽略触觉通过率差 ${pct(r.touch_gap)}<br>心跳覆盖率 ${pct(r.online_rate)}</p>
    <p>未完整配对　${esc(r.incomplete.join('、') || '无')}</p>
    <p>异常排行　${esc(
      Object.entries(r.errors)
        .sort((a, b) => b[1] - a[1])
        .map(([k, v]) => k + ' × ' + v)
        .join('、') || '无',
    )}</p>
    <p class="muted">日志相关性无法直接证明质检失败原因。未配对区间不估算时长。</p><div id="segments"></div></div>`,
  )
  table(
    m.querySelector('#segments'),
    r.timeline.map(([a, b, label]) => ({ start: seconds(a), end: seconds(b), label, duration: b - a })),
    { start: '起始', end: '结束', label: '类别', duration: '秒数' },
  )
}

async function production(el, day = today()) {
  const rows = await api('/production?day=' + day)
  el.innerHTML =
    `<section class="panel stack">
  ${heading('设备时间轴', `<input aria-label="生产日期" type="date" value="${esc(day)}">${btn('refresh', '刷新')}`)}
  <div class="toolbar">${Object.entries(labels)
    .map(
      ([label, color]) =>
        `<small><span style="display:inline-block;background:${color};border-radius:3px;width:10px;height:10px"></span> ${label}</small>`,
    )
    .join('')}</div>
  ${
    rows
      .map(
        (
          r,
          i,
        ) => `<div style="display:grid;grid-template-columns:minmax(68px,13%) 1fr;gap:12px;align-items:center">
    <strong>${esc(r.name)}<br><small class="muted">${r.online ? '在线' : r.status === '备用' ? '备用' : '无近期心跳'}</small></strong>
    <div><button data-idx="${i}" aria-label="${esc(r.name)} 时间明细" style="display:flex;gap:0;width:100%;padding:0;height:22px;overflow:hidden;min-height:22px">
    ${r.timeline.map(([a, b, k]) => `<span style="background:${labels[k]};width:${((b - a) / r.opening) * 100}%;height:100%" title="${seconds(a)}–${seconds(b)} ${k}"></span>`).join('')}</button>
    <header class="muted"><small>${hm(r.timeline[0][0] / 60)}</small><small>录制 ${hours(r.recorded)} h</small><small>${hm(r.timeline.at(-1)[1] / 60)}</small></header></div></div>`,
      )
      .join('') || '<p>当天无开放设备</p>'
  }
    <small class="muted">选择色带查看分时明细。在线依据最近 90 秒心跳，已离线主机仅展示所选日期最后状态。</small></section>` +
    panel('采集事件监控', 'monitor')
  const input = el.querySelector('input')
  input.onchange = () => production(el, input.value || today())
  on(el, 'refresh', input.onchange)
  for (const b of el.querySelectorAll('button[data-idx]')) b.onclick = () => detail(rows[b.dataset.idx])
  table(
    el.querySelector('#monitor'),
    rows.map((r) => ({
      ...r,
      state: eventLabels[r.state] || '暂无事件',
      recorded: hours(r.recorded),
      uploaded: hours(r.uploaded),
      unpaired: r.incomplete.length,
    })),
    {
      name: '主机',
      status: '设备',
      state: '最后事件',
      task_id: '任务 ID',
      ...(can('people') || can('plan') ? { user_id: '人员 ID' } : {}),
      recorded: '录制 h',
      uploaded: '上传 h',
      pending_bytes: '待传 B',
      failures: '上传失败',
      faults: '设备异常',
      unpaired: '未配对',
      heartbeat: '最后心跳',
    },
    () => btn('events', '追溯'),
    async (_, r) => {
      const events = await api(`/events?device_id=${r.device_id}&day=${day}`)
      const m = modal(r.name + ' · 事件日志', '')
      table(
        m,
        events.map((e) => ({ ...e, label: eventLabels[e.event_type] })),
        {
          timestamp: '时间',
          label: '事件',
          error_code: '错误',
          component_id: '组件',
          task_id: '任务 ID',
          metadata: '业务参数',
          session_id: '会话',
          event_id: '事件 ID',
        },
      )
    },
  )
}

export async function render(page, el) {
  return { assets, devices, inventory, tasks, production }[page](el)
}
