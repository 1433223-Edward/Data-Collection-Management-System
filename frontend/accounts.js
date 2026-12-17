import { api, esc, form, modal, options, refresh, today, user } from './ui.js'

export const roles = {
  lead: '领班',
  manager: '现场管理员',
  tech: '设备维护',
  finance: '财务',
  owner: '负责人',
  admin: '系统管理员',
  trainer: '带教',
  student: '采集员',
  trainee: '待培训',
  applicant: '报名人员',
  collector: '采集服务',
}
export const labels = {
  pay: '工资',
  ops: '生产',
  events: '设备上报',
  plan: '排班',
  teach: '培训',
  people: '人员',
  settings: '设置',
  analytics: '分析',
  xdata: 'XData 云端报表',
  reports: '报告',
  assets: '资产',
}
const guidance = {
  lead: '负责日常排班、到场和生产跟进。',
  manager: '负责现场运营、人员审核和培训。',
  tech: '维护设备，跟进生产异常。',
  finance: '核对工资、成绩和成本。',
  owner: '统筹项目，可按授权管理制度和设置。',
  admin: '可授权、直接建号、绑定人员及同步排班表。仅给系统管理人员。',
  trainer: '给指定学员带教和实操验收。',
  student: '线下验收后开通。绑定现场名单后可选班、查看本人班次和工资。',
  trainee: '已通过报名审核，参加学习和考核。',
  applicant: '凭邀请码注册，等待管理员审核。',
  collector: '供设备程序上报数据，人员不使用此身份。',
}
function permissions(settings, role) {
  const names = settings.roles[role].map((k) => labels[k] || k)
  return names.length ? '已授权模块 · ' + names.join('、') : '个人端 · 无管理模块'
}

function inviteForm(settings) {
  const box = form(
    '新采集员注册',
    {
      invite: ['设置报名邀请码（留空并提交即关闭注册）?', 'password'],
    },
    (data) => api('/settings', { invite: data.invite.trim() }),
  )
  const input = box.querySelector('input')
  input.autocomplete = 'new-password'
  input.placeholder = settings.invite ? '输入新邀请码可替换原码' : '输入邀请码即可开启'
  box
    .querySelector('form')
    .insertAdjacentHTML(
      'afterbegin',
      '<p>只有持码新人可报名，注册后身份为报名人员。更换邀请码不影响已有账号。</p>',
    )
}

function create(settings, person) {
  const selected = person
    ? {
        '': '请选择岗位',
        ...Object.fromEntries(
          ['lead', 'manager', 'tech', 'finance', 'owner', 'admin', 'trainer'].map((k) => [k, roles[k]]),
        ),
      }
    : { '': '请选择身份', ...roles }
  const box = form(
    '提前开通本地账号',
    {
      role: ['身份', selected],
      username: '登录账号',
      name: '姓名或设备名称',
      password: ['独立初始密码（8–128 位）', 'password'],
      reason: '开通依据',
      major: '专业?',
      grade: '年级?',
    },
    (data) => api('/users', data),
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
    note.textContent = k
      ? guidance[k] + ' ' + permissions(settings, k)
      : '请按实际岗位选身份。管理岗位由系统管理员授权。'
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
  const pending = users.filter((u) => u.status === '待审核').length
  el.innerHTML = `<section class="panel stack">
    <header><h2>账号开通</h2><button class="primary" data-create>新建账号</button></header>
    <div class="grid account-options">
    ${
      board
        ? `<div><b>在岗采集员 · ${active.length} 人</b><small>已绑定 ${active.filter((p) => p.link).length} 人。核对本人后开通选班和个人工资条。</small><button data-group="active">从名单开通</button></div>
    <div><b>管理名单 · ${managers.length} 人</b><small>按职责指定岗位。名单中的身份不会自动授予管理权限。</small><button data-group="management">选择管理人员</button></div>`
        : ''
    }
    <div><b>新人注册 · ${settings.invite ? '邀请码已启用' : '暂未开放'}</b><small>待审核 ${pending} 人。注册后在下方账号列表审核。</small><div class="toolbar"><button data-invite>${settings.invite ? '管理邀请码' : '设置邀请码'}</button><a href="#apply">报名页 →</a></div></div></div>
    <details class="account-roles"><summary>查看全部身份和权限 · 10 种人员身份，1 种设备服务</summary>
    ${Object.entries(roles)
      .map(
        ([key, title]) =>
          `<div class="rowitem"><b>${title}</b>　${guidance[key]}<br><small>${esc(permissions(settings, key))}</small></div>`,
      )
      .join('')}</details>
  </section>`
  el.querySelector('[data-create]').onclick = () => create(settings)
  el.querySelector('[data-invite]').onclick = () => inviteForm(settings)
  for (const btn of el.querySelectorAll('[data-group]'))
    btn.onclick = () => chooseMember(board, btn.dataset.group, settings, users)
}
