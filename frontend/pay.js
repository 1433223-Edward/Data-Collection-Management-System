import {
  api,
  user,
  can,
  esc,
  table,
  modal,
  toast,
  today,
  refresh,
  form,
  options,
  download,
} from './ui.js'
import { payPublic } from './pay-public.js'

const $ = (el, sel) => el.querySelector(sel)
const pretty = (x) =>
  `<pre style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(JSON.stringify(x, null, 2))}</pre>`
const header = { day: '日期', name: '姓名', username: '账号' }
const times = { uploaded: '上传 h', strict: '严格 h', ignored: '忽略触觉 h', pending: '待审条数' }
const values = {
  status: '状态',
  total: '应付 ¥',
  plan_a: 'A 工资',
  plan_b: 'B 工资',
  base: '津贴',
  bonus: '上传奖',
  performance: '绩效',
  extra: '奖励及调整',
  version: '制度',
}
const ranges = `<div class="toolbar"><label>起始日<input type="date" name="start"></label><label>截止日<input type="date" name="end"></label></div>`
const dates = (el) => ({ start: $(el, '[name=start]').value, end: $(el, '[name=end]').value })
const stat = (l, v) => `<div><small class="muted">${esc(l)}</small><h3>${esc(v ?? '—')}</h3></div>`

async function quality(el) {
  el.innerHTML = `<section class="panel stack"><header><h2>导入成绩与历史班表</h2>${can('xdata') ? '<a class="btn" href="#xdata">从 XData 同步</a>' : ''}</header>
    <div class="muted">支持平台人员及设备日报、手动排班和工资暂算表。更新请提供完整人日，同一天多段请填写段号。</div>
    <form class="stack"><input name="file" type="file" accept=".csv,.xlsx" required>
      <details><summary>自定义表头映射</summary><p>填写 JSON，例如 {"uploaded":"上传小时","strict":"审核通过"}。可用键 username、name、day、device、task、segment、recorded、uploaded、strict、ignored、pending、reason。</p>
      <textarea name="mapping">{}</textarea></details>
      <div class="toolbar"><button class="primary">预览文件</button><button type="button" data-history>批次与撤销</button><button type="button" data-device>设备日报</button></div></form></section>
    <section class="panel"><h2>质检明细</h2><div data-list></div></section>`
  if (user.readOnly) {
    const tools = $(el, 'section')
    const actions = $(tools, 'form .toolbar')
    $(actions, '.primary').remove()
    $(actions, '[data-history]').textContent = '查看导入历史'
    tools.replaceChildren(actions)
  } else
    $(el, 'form').onsubmit = async (e) => {
      e.preventDefault()
      const payload = new FormData(e.target)
      const preview = await api('/imports', payload)
      if (preview.duplicate) return toast('已导入此文件，批次 #' + preview.id)
      const box = modal(
        '核对导入 · ' + preview.people_days + ' 个人日',
        `<p>按账号和日期覆盖同类型整日明细，历史排班优先用于计薪，原始文件将留档。</p><div></div><button class="primary">确认导入</button>`,
      )
      table($(box, 'div'), preview.rows, {
        line: '来源行',
        source: '类型',
        ...header,
        match: '排班匹配',
        kind: '班型',
        ...times,
        device: '主机',
        task: '任务',
      })
      box.lastElementChild.onclick = async (e) => {
        const btn = e.currentTarget
        btn.disabled = true
        try {
          payload.set('commit', 'true')
          const r = await api('/imports', payload)
          box.close()
          toast(r.duplicate ? '已导入' : '批次 #' + r.id + ' 已导入，待核 ' + r.issues + ' 个人日')
          refresh()
        } finally {
          btn.disabled = false
        }
      }
    }
  $(el, '[data-history]').onclick = async () => {
    const data = await api('/imports')
    const box = modal('导入历史', '')
    table(
      box,
      data,
      {
        id: '批次',
        filename: '文件',
        source: '来源',
        items: '行数',
        created: '导入时间',
        actor: '操作人 ID',
        revoked: '撤销时间',
      },
      user.readOnly ? undefined : (r) => (r.revoked ? '' : '<button data-act="revoke">撤销</button>'),
      async (_, r) => {
        if (confirm('撤销该批次并恢复前一版数据？')) {
          await api('/imports/' + r.id + '/revoke', {})
          box.close()
          refresh()
        }
      },
    )
  }
  $(el, '[data-device]').onclick = async () => {
    const data = await api('/imports/devices')
    table(modal('设备日报 · 独立统计，不计入工资', ''), data, {
      day: '日期',
      device: '主机',
      ...times,
      batch_id: '批次',
    })
  }
  table($(el, '[data-list]'), await api('/quality'), {
    ...header,
    status: '计薪状态',
    ...times,
    recorded: '录制 h',
    reason: '来源 / 失败原因',
    device_id: '主机',
    task_id: '任务',
    batch_id: '批次',
    line: '来源行',
  })
}

const labels = {
  base: '整班津贴时薪',
  upload1: '上传前 2 h',
  upload2: '超 2 h 上传',
  tier1: '有效第 1 h',
  tier2: '有效第 2 h',
  tier3: '有效超 2 h',
  temp: '临时班',
  legacyBase: 'V1 津贴',
  legacyBonus: 'V1 上传奖',
  legacyStep: 'V1 单价增幅',
  floor: 'V1 最低单价',
  cap: 'V1 最高单价',
  threshold: 'V1 上传门槛',
  comp: '补偿比例 0–1',
  holidays: '节假日',
  workdays: '调休工作日',
}
async function ruleEditor() {
  const list = await api('/payroll/rules')
  if (user.readOnly) {
    const box = modal('工资制度 · 只读', '<div class="stack"></div>')
    for (const entry of list) {
      const block = document.createElement('details')
      block.innerHTML = `<summary>${esc(entry.version)} · ${esc(entry.since)}</summary>
        <p>${esc(entry.rule.model)} · 方案 ${esc(entry.rule.basis)} · 费率按工作日、周末排列</p>
        ${Object.entries(labels)
          .map(([key, label]) => `<div class="rowitem">${label}　${esc(entry.rule[key]) || '—'}</div>`)
          .join('')}`
      box.firstElementChild.append(block)
    }
    return
  }
  const active = await api('/payroll/public?site_id=' + user.site_id)
  const box = modal(
    '制度版本与历史回放',
    `<section class="stack">
  <label>复制制度<select name="template">${options(Object.fromEntries(list.map((r) => [r.version, r.version + ' · ' + r.since])), active.version)}</select></label>
  <div class="toolbar"><label>新版本名<input name="version" placeholder="例 V2.1"></label><label>生效日<input type="date" name="since" value="${today()}"></label></div>
  <div data-editor></div>
  <p class="muted">回放只含已审核、班型可比的人日。原班不映射到三班制，时薪中位数仅含到场已知的人日。</p>
  ${ranges}
  <div class="toolbar"><button data-run>按条件回放</button><button class="primary" data-save>保存新版本</button></div>
  <div data-result></div></section>`,
  )
  const input = (k) => $(box, '[name="' + k + '"]')
  const choose = () => {
    const { rule } = list.find((r) => r.version === input('template').value)
    $(box, '[data-editor]').innerHTML = `<div class="toolbar">
      <label>模型<select name="model">${options({ V1: 'V1 整段', V2: 'V2 累进' }, rule.model)}</select></label>
      <label>应付口径<select name="basis">${options({ A: 'A 严格通过', B: 'B 触觉补偿' }, rule.basis)}</select></label>
    </div><p>费率按工作日、周末顺序用英文逗号隔开。特殊日期以 YYYY-MM-DD 填写，多日逗号分隔。</p>
    <div class="grid">${Object.entries(labels)
      .map(([k, l]) => `<label>${l}<input name="${k}" value="${esc(rule[k])}"></label>`)
      .join('')}</div>`
  }
  input('template').onchange = choose
  choose()
  const rule = () => {
    const data = { model: input('model').value, basis: input('basis').value }
    for (const k of Object.keys(labels)) {
      const v = input(k).value.trim()
      data[k] = Array.isArray(list[0].rule[k]) ? (v ? v.split(/[,，]/).map((x) => x.trim()) : []) : v
    }
    return data
  }
  $(box, '[data-run]').onclick = async () => {
    const res = await api('/payroll/replay', { rule: rule(), ...dates(box) })
    const out = $(box, '[data-result]')
    out.innerHTML = `<div class="grid">${stat('收入变化人数', res.people)}${stat('总额变化', res.before + ' → ' + res.after)}${stat('增减 ¥', res.delta)}${stat('时薪中位数', (res.median_before ?? '—') + ' → ' + (res.median_after ?? '—'))}</div><section></section>`
    table($(out, 'section'), res.rows, {
      day: '日期',
      name: '姓名',
      before: '原工资',
      after: '模拟工资',
      change: '变化',
    })
  }
  $(box, '[data-save]').onclick = async () => {
    if (!confirm('将保存为新版本。未结算记录需重新核算后应用，已结算记录锁定。')) return
    await api('/payroll/rules', {
      version: input('version').value,
      since: input('since').value,
      rule: rule(),
    })
    box.close()
    toast('已保存制度')
    refresh()
  }
}

async function detail(r) {
  const s = JSON.parse(r.snapshot)
  const h = await api('/payroll/history/' + r.id)
  const box = modal(
    r.name + ' · ' + r.day,
    `<div class="stack">
    <h2>${esc(r.status)} · ${r.total ? '¥' + esc(r.total) : '—'}</h2>
    <p>${esc(r.version)} · 方案 ${esc(s.rule.basis)} · ${esc(s.kind || '待核班型或仅奖励')} · ${s.holiday ? '周末及节假日' : '工作日'}</p>
    <div class="grid">${stat('上传 h', s.uploaded)}${stat('严格通过 h', s.strict)}${stat('补偿后 h', s.values.effective)}${stat('到场分钟', s.minutes)}</div>
    <div>津贴 ${r.base ?? '—'} + 上传奖 ${r.bonus ?? '—'} + 绩效 ${r.performance ?? '—'} + 奖励及调整 ${r.extra ?? '—'}</div>
    <small class="muted">人日合计后舍入至分，分项展示可能有尾差。已结算后的单独补差在下方列出。</small>
    <div data-delta></div>
    <details><summary>制度与依据快照</summary>${pretty(s)}</details>
    ${h.settlement ? `<p>结算时间 ${esc(h.settlement.created)}</p>` : ''}
    ${h.history.map((x) => `<details><summary>变更前 · ${esc(x.created)}</summary>${pretty(JSON.parse(x.snapshot))}</details>`).join('')}
  </div>`,
  )
  if (h.adjustments.length)
    table(
      $(box, '[data-delta]'),
      h.adjustments,
      { delta: '金额', reason: '调整原因', settled: '结算时间' },
      (x) =>
        can('pay') && !user.readOnly && r.status === '已结算' && !x.settled
          ? '<button data-act="settle">结算补差</button>'
          : '',
      async (_, x) => {
        if (confirm('确认单独结算该差额？')) {
          await api('/payroll/difference/' + x.id, {})
          box.close()
          refresh()
        }
      },
    )
}

async function payroll(el) {
  const admin = can('pay'),
    editable = admin && !user.readOnly
  el.innerHTML = `<section class="panel stack"><div class="toolbar"><h2>${admin ? '人日工资核算' : '我的工资'}</h2><a href="#simulator" class="btn">工资试算</a>
    ${admin ? `<button data-rule>${editable ? '制度与回放' : '查看制度'}</button>` : ''}${editable ? '<button data-recalc>重新核算</button>' : ''}<button data-xlsx>导出所选日期 XLSX</button></div>
    ${ranges}
    <div class="muted">暂算待审金额会随质检变化。金额为空表示缺少依据或排除。</div><div data-list></div></section>`
  if (user.cloudScene && admin && !user.fieldSite) {
    const message = document.createElement('section')
    message.className = 'panel stack'
    message.innerHTML =
      '<h2>工资核算条件</h2><p>云端采集成绩已进入运营统计。云端报表没有本地账号对应关系、出勤和已确认班次，不能据此直接生成工资。缺少依据时不计作零元。</p><a href="#quality">查看采集日成绩 →</a>'
    el.prepend(message)
  }
  const query = () => '?' + new URLSearchParams(dates(el))
  $(el, '[data-xlsx]').onclick = async () => {
    const { content } = await api('/payroll/export' + query())
    download(
      '工资核算-' + today() + '.xlsx',
      new Blob([Uint8Array.from(atob(content), (s) => s.charCodeAt(0))]),
    )
  }
  if (admin) $(el, '[data-rule]').onclick = ruleEditor
  if (editable) {
    $(el, '[data-recalc]').onclick = async () => {
      const result = await api('/payroll/recalculate', dates(el))
      toast('已核算 ' + result.count + ' 个人日')
      await load()
    }
  }
  async function action(action, selected) {
    if (
      action === 'settle' &&
      !confirm('正式结算后工资将锁定，确认结算所选 ' + selected.length + ' 个人日？')
    )
      return
    await api('/payroll/action', { action, ids: selected.map((x) => x.id) })
    toast('已处理 ' + selected.length + ' 个人日')
    await load()
  }
  async function load() {
    const records = await api('/payroll' + query())
    table(
      $(el, '[data-list]'),
      records,
      { ...header, ...values },
      (r) =>
        `<button data-act="detail">明细</button>${
          user.readOnly
            ? ''
            : admin
              ? (r.total ? '<button data-act="adj">调整</button>' : '') +
                (r.status === '已计入'
                  ? '<button data-act="confirm">确认</button>'
                  : r.status === '已确认'
                    ? '<button data-act="settle">结算</button>'
                    : '')
              : '<button data-act="review">申请复核</button>'
        }`,
      (act, r) => {
        if (act === 'detail') return detail(r)
        if (act === 'review')
          return form('申请工资复核', { reason: ['说明', 'textarea'] }, (d) =>
            api('/feedback', { category: '薪资异议', body: r.day + ' 工资 #' + r.id + ' ' + d.reason }),
          )
        if (act === 'adj') {
          const stamp = Date.now() + '-' + Math.random()
          return form(
            r.status === '已结算' ? '单独登记差额，原工资保持锁定' : '人工调整',
            { delta: '调整金额（可为负数）', reason: '调整原因' },
            (d) => api('/payroll/adjust/' + r.id, { ...d, stamp }),
          )
        }
        return action(act, [r])
      },
      editable
        ? { 批量确认: (xs) => action('confirm', xs), 正式结算: (xs) => action('settle', xs) }
        : undefined,
    )
  }
  el.querySelectorAll('input[type=date]').forEach((i) => (i.onchange = load))
  await load()
}

function adminComparison(r) {
  const costs = r.curve || []
  return `<details class="sp-admin"><summary>管理核对 · 计算方案与成本曲线</summary>
    <p>只算直接通过（A） ¥${Number(r.plan_a).toFixed(2)}　含触觉补偿（B） ¥${Number(r.plan_b).toFixed(2)}</p>
    <p>本次按 ${r.basis === 'B' ? 'B' : 'A'} 计算。每小时直接通过记录的成本为 ${+r.strict ? (+r.total / r.strict).toFixed(2) : '—'} 元。</p>
    ${costs.length ? `<small>直接通过比例 10% 至 100% 时的每小时成本，不含触觉补偿。</small>
      <svg style="width:100%" viewBox="0 0 550 154"><polyline fill="none" stroke="var(--accent)" stroke-width="2" points="${costs.map((y,i) => 29 + 54*i + ',' + (118 - y / Math.max(...costs,1)*94)).join(' ')}"/>
      ${costs.map((y,i) => `<text fill="currentColor" font-size="11" text-anchor="middle" x="${29+54*i}" y="${110-y/Math.max(...costs,1)*94}">${(+y).toFixed(1)}</text><text x="${29+54*i}" y="144" font-size="11" text-anchor="middle" fill="currentColor">${(i+1)*10}%</text>`).join('')}</svg>` : ''}
  </details>`
}

export async function render(page, el) {
  if (page === 'quality') return quality(el)
  if (page === 'payroll' && user.fieldSite) {
    const { wages } = await import('./field.js')
    return wages(el)
  }
  if (page === 'payroll' || page === 'ledger') return payroll(el)
  const site = user.site_id || Number(new URLSearchParams(location.hash.split('?')[1]).get('site')) || 1
  const suffix = '?site_id=' + site
  const { rule } = await api('/payroll/public' + suffix + '&student=true')
  const admin = can('manage') && can('pay')
  const day = new URLSearchParams(location.hash.split('?')[1]).get('day') === '1' ? 1 : 0
  payPublic(el, rule, (d) => api((admin ? '/payroll/curve' : '/payroll/simulate') + suffix, d), admin ? adminComparison : null, day)
  if (!user.id || user.role === 'applicant')
    el.insertAdjacentHTML('afterbegin', `<a class="sp-back" href="#apply?site=${site}">← 返回${user.id ? '新人培训' : '项目报名'}</a>`)
  if (admin) {
    const btn = document.createElement('button')
    btn.textContent = '对比制度与回放历史'
    btn.onclick = ruleEditor
    el.append(btn)
  }
}
