import { api, esc, form, modal, options, refresh, today, user } from './ui.js'

export const roles = { student: '采集员', lead: '领班', admin: '系统管理员' }
const guidance = {
  student: '查看本人录制、排班和工资，申请未来七天的班次。',
  lead: '可查出勤与效率、拉取云端数据、管理设备和物料。排班须由最高管理员 单独授权。',
  admin: '普通系统管理员默认只读，可另获现场专项授权。最高管理员可维护本站全部业务。',
}

function create(settings, person) {
  const selected = person
    ? {
        '': '请选择岗位',
        ...Object.fromEntries(['lead', 'admin'].map((k) => [k, roles[k]])),
      }
    : { '': '请选择身份', ...roles }
  const box = form(
    '确认身份并开通账号',
    {
      role: ['身份', selected],
      username: '登录账号',
      name: '真实姓名',
      ...(user.fieldSite ? { cloudAccount: '云端采集账号?' } : {}),
      password: ['独立初始密码（8–128 位）', 'password'],
      reason: '开通依据',
      major: '专业?',
      grade: '年级?',
    },
    (data) => {
      if (data.role !== 'student') delete data.cloudAccount
      return api('/users', data)
    },
    person ? { username: person.account, name: person.name, reason: '现场管理名单核对' } : {},
  )
  const { role, password, username } = box.querySelector('form').elements
  password.autocomplete = 'new-password'
  password.minLength = 8
  password.maxLength = 128
  username.autocomplete = 'off'
  const note = document.createElement('div')
  note.className = 'field-note'
  role.after(note)
  role.onchange = () => {
    const k = role.value
    const account = box.querySelector('[name=cloudAccount]')
    if (account) {
      account.parentElement.hidden = k !== 'student'
      account.disabled = k !== 'student'
      account.required = k === 'student'
    }
    note.textContent =
      (guidance[k] || '请核对岗位，所有管理账号均需人工开通。') +
      (k === 'student' && account
        ? ' 请先核实云端账号，系统将绑定同名在岗人员，或新增为在岗计薪采集员。'
        : '')
  }
  role.onchange()
}

function chooseMember(board, group, settings, users) {
  const student = group === 'active'
  const members = board.people.filter((p) => p.group === group)
  const box = modal(
    student ? '在岗采集员 · 开通与绑定' : '管理人员 · 选择岗位',
    `<div class="stack">
    <small>${student ? '核对人员后可绑定已有的合格账号，或新建账号并绑定。' : '名单没有具体岗位。请核对姓名和账号，再按职责授权。'}</small>
    <input type="search" placeholder="输入姓名或账号" aria-label="搜索现场成员">
    <div class="member-list"></div></div>`,
  )
  const list = box.querySelector('.member-list'),
    search = box.querySelector('input')
  function show() {
    const q = search.value.trim().toLowerCase()
    list.innerHTML =
      members
        .map((p, index) => {
          if (!(p.name + p.account).toLowerCase().includes(q)) return ''
          const exists = users.some((u) => u.username === p.account)
          const action = student
            ? p.link
              ? '管理绑定'
              : '开通 / 绑定'
            : exists
              ? '账号已存在'
              : '选择岗位'
          return `<div class="toolbar"><div class="grow"><b>${esc(p.name)}</b><br><small>${esc(p.account)}</small></div><button data-member-id="${index}" ${!student && exists ? 'disabled' : ''}>${action}</button></div>`
        })
        .join('') || '<small>没有匹配的成员</small>'
  }
  search.oninput = show
  show()
  list.onclick = async (e) => {
    const btn = e.target.closest('[data-member-id]')
    if (!btn) return
    const person = members[btn.dataset.memberId]
    box.close()
    if (!student) return create(settings, person)
    const { accountBox } = await import('./field.js')
    accountBox(person, board, refresh)
  }
}

export async function accountTools(el, users) {
  const settings = await api('/settings')
  const board = user.fieldSite ? await api('/field/day?day=' + today()) : null
  const active = board?.people.filter((p) => p.group === 'active') || []
  const managers = board?.people.filter((p) => p.group === 'management') || []
  const leads = users.filter((u) => u.role === 'lead' && u.status === '在职')
  const chosen = leads.find((u) => u.id === settings.scheduleLead)
  const canEdit = !user.readOnly
  el.innerHTML = `<section class="panel stack">
    <header><h2>账号与授权</h2>${canEdit ? '<button class="primary" data-create>新建账号</button>' : '<span class="badge">仅查看</span>'}</header>
    <div class="grid account-options">
    <div><b>新人入项</b><small>核对报名信息、线上培训和现场实操情况。</small><a class="btn" href="#recruit">报名与培训 →</a></div>
    <div><b>采集员 · ${active.length} 人在岗</b><small>${canEdit ? '已绑定 ' + active.filter((p) => p.link).length + ' 人。' : '按现场名单核对。'}可申请排班并查看个人成绩。</small>${board && canEdit ? '<button data-group="active">从名单开通</button>' : ''}</div>
    <div><b>领班 · ${leads.length} 人</b><small>可维护设备、资产、物料和同步云端数据。</small>${canEdit && board ? '<button data-group="management">选择管理人员</button>' : ''}</div>
    <div><b>系统管理员 · ${users.filter((u) => u.role === 'admin').length} 人</b><small>最高管理员可管理本站，其他管理员按授权操作。</small></div>
    </div>
    <div class="field-note stack"><header><h3>排班授权 · ${esc(chosen?.name || '仅最高管理员')}</h3><span class="badge">仅一位领班可写</span></header><small>其他领班可看名单、申请和已排班次。切换后原领班立即失去排班和分派任务权限。</small>
    ${canEdit ? `<form class="toolbar" data-planner><select aria-label="指定排班领班">${options({ '': '不授权领班', ...Object.fromEntries(leads.map((l) => [l.id, l.name])) }, settings.scheduleLead ?? '')}</select><button>保存排班授权</button></form>` : ''}</div>
    <details class="account-roles"><summary>查看三种登录身份</summary>
    ${Object.entries(roles)
      .map(([k, v]) => `<div class="rowitem"><b>${v}</b>　${guidance[k]}</div>`)
      .join('')}</details>
    </section>`
  if (canEdit) {
    el.querySelector('[data-create]').onclick = () => create(settings)
    el.querySelector('[data-planner]').onsubmit = async (e) => {
      e.preventDefault()
      await api('/schedule-lead', {
        previous: settings.scheduleLead,
        uid: Number(e.target.querySelector('select').value) || null,
      })
      refresh()
    }
  }
  for (const btn of el.querySelectorAll('[data-group]'))
    btn.onclick = () => chooseMember(board, btn.dataset.group, settings, users)
  return settings.managerIds || [settings.rootId]
}
