import {
  user,
  api,
  can,
  esc,
  refresh,
  modal,
  form,
  toast,
  table,
  request,
  options,
  today,
} from './ui.js'
import { learning, asset, upload } from './training.js'
const site = () =>
  user.site_id || Number(new URLSearchParams(location.hash.split('?')[1]).get('site')) || 1
const map = (s) => Object.fromEntries(s.split(' ').map((x) => [x, x]))
const btn = (k, l) => `<button data-act="${k}">${l}</button>`
import { roles, accountTools } from './accounts.js'
function share(ref = '') {
  let link =
    location.href.split('#')[0] +
    '#apply?site=' +
    site() +
    (ref ? '&ref=' + encodeURIComponent(ref) : '')
  return `<div class="toolbar"><img width="114" alt="报名二维码" src="/api/v1/qr?text=${encodeURIComponent(link)}"><a style="overflow-wrap:anywhere;flex:1" href="${esc(link)}">${esc(link)}</a></div>`
}
async function profile(uid, legacy = false) {
  if (
    !legacy &&
    user.fieldSite &&
    ((user.role === 'student' && uid === user.id) || (can('people') && can('xdata')))
  ) {
    const details = await api('/field/profile/' + uid)
    if (details.members.length) {
      const { dossier } = await import('./roster.js')
      return dossier(details.members[0], details, () => profile(uid, true))
    }
  }
  let r = await api('/users/' + uid)
  let sum = (k, f) => r[k].reduce((s, x) => s + (+f(x) || 0), 0),
    h = sum('attendance', (x) => x.end - x.start) / 60,
    e = sum('quality', (x) => x.strict),
    u = sum('quality', (x) => x.uploaded)
  let pct = (a, b) => (b ? ((100 * a) / b).toFixed(1) + '%' : '—')
  let b = modal(
    '个人档案 · ' + uid,
    `<div class="stack"><p>参与 ${r.attendance.length} 次，最近到场 ${
      r.attendance
        .map((x) => x.day)
        .sort()
        .pop() || '—'
    }，合计 ${h.toFixed(2)} h<br>严格有效率 ${pct(e, u)} · 上传占比 ${pct(u, h)} · 综合效率 ${pct(e, h)}</p></div>`,
  )
  for (let [k, title] of Object.entries({
    history: '状态历史',
    shifts: '历史排班',
    attendance: '到场记录',
    quality: '成绩及异常',
    progress: '学习记录',
    exams: '考试记录',
    practical: '实操验收',
    rewards: '推荐奖励',
    payroll: '工资记录',
    feedback: '历史反馈',
  })) {
    if (!r[k]) continue
    let detail = document.createElement('details')
    detail.innerHTML = `<summary>${title} · ${r[k].length}</summary><div></div>`
    b.firstChild.append(detail)
    let keys = {
      day: '日期',
      stamp: '时间',
      status: '状态',
      reason: '原因',
      kind: '班型',
      start: '起始分钟',
      end: '结束分钟',
      finished: '完成',
      course_id: '章节',
      uploaded: '上传',
      strict: '严格通过',
      pending: '待审',
      total: '工资',
      score: '成绩',
      passed: '通过',
      stage: '阶段',
      amount: '金额',
      body: '内容',
      result: '回复',
      note: '备注',
    }
    if (r[k].length)
      table(
        detail.lastChild,
        r[k],
        Object.fromEntries(Object.entries(keys).filter(([field]) => field in r[k][0])),
      )
  }
}
async function users(el) {
  let managers = []
  let data = await api('/users')

  el.innerHTML = '<div class="panel"></div>'
  if (user.role === 'admin') {
    const panel = document.createElement('div')
    el.append(panel)
    el.firstChild.style.order = '1'
    managers = await accountTools(panel, data)
  }
  const upd = (r, d) => api('/users/' + r.id, d)
  table(
    el.firstChild,
    data,
    {
      id: '编号',
      name: '姓名',
      username: '账号',
      status: '参与状态',
      role: ['身份', (x) => (x.role === 'admin' && managers.includes(x.id) ? '最高管理员' : x.role === 'applicant' && x.onboarding ? '报名新人' : roles[x.role] || '历史账号')],
      major: '专业',
      grade: '年级',
      contact: '联系方式',
      mentor: '带教',
      referrer: '推荐人',
    },
    (r) =>
      r.role === 'applicant' && r.onboarding
        ? '<a href="#recruit">前往报名与培训</a>'
        : btn('profile', '档案') +
          (can('manage') && r.id !== user.id
            ? managers.includes(r.id) ? btn('msg', '私信') : btn('edit', '修改') + btn('msg', '私信') + btn('role', '身份')
            : ''),
    async (a, r) => {
      if (a === 'profile') return profile(r.id)
      if (a === 'edit')
        return form(
          r.name +
            ' · ' +
            [r.school, r.availability, r.period, r.note, r.extra].filter(Boolean).join(' '),
          {
            status: [
              '状态',
              map(r.role === 'student' ? '正式采集 机动人员 暂停参与 退出' : '在职 暂停参与 退出'),
            ],

            skills: '资格（逗号分隔）?',
            reason: '审核说明?',
          },
          (d) => upd(r, d),
          { ...r, mentor: r.mentor || '', status: r.status === '待审核' ? '待培训' : r.status },
        )
      if (a === 'role') return form('角色授权', { role: ['选择角色', roles] }, (d) => upd(r, d), r)
      if (a === 'msg')
        return form('发给 ' + r.name, { text: ['内容', 'textarea'] }, (d) =>
          api('/notifications', { ...d, user_id: r.id }),
        )
    },
  )
}
async function referrals(el) {
  let [data, us] = await Promise.all([api('/referrals'), api('/users')])
  let learners = us.filter((x) => x.mentor === user.id && x.status === '待实操')
  el.innerHTML = `<section class="panel stack"><h2>我的推荐码　${esc(user.code)}</h2>${user.qualified ? share(user.code) : '取得资格后可邀请新人'}<div id="mentors"></div></section><section class="panel stack"><h2>推荐关系</h2><div id="refs"></div><h2>奖励明细</h2><div id="rewards"></div></section>`
  if (learners.length && !user.readOnly)
    table(
      el.querySelector('#mentors'),
      learners,
      { name: '新人', status: '状态' },
      () => btn('go', '验收'),
      async (a, r) => practical(r, (await api('/training')).checks),
    )
  table(el.querySelector('#refs'), data.referrals, {
    name: '新人',
    referrer: '推荐人编号',
    created: '绑定时间',
  })
  table(
    el.querySelector('#rewards'),
    data.rewards,
    { day: '日期', newcomer: '新人', user_id: '受益人', stage: '阶段', amount: '金额', status: '状态' },
    (row) =>
      can('manage') && row.status === '待审核' ? btn('已确认', '确认') + btn('已撤销', '撤销') : '',
    async (status, row) => {
      await api('/referrals/' + row.id, { status })
      refresh()
    },
  )
}
export function practical(r, checks) {
  form(
    '实操验收 · ' + r.name,
    { ...Object.fromEntries(checks.map((k) => [k, [k, 'checkbox']])), note: '验收备注?' },
    async (d) => {
      let x = await api('/training/practical', { ...d, user_id: r.id })
      toast(x.passed ? '实操通过' : '未通过，需再验收')
    },
  )
}
async function feedback(el) {
  let data = await api('/feedback')
  el.innerHTML =
    '<div class="panel stack"><header><h2>问题记录</h2><button class="primary">提交反馈</button></header><small>提交设备故障、排班调整或薪资复核等问题，在这里查看处理进度和回复。</small><div></div></div>'
  el.querySelector('button').hidden = !!user.readOnly
  el.querySelector('button').onclick = () => {
    let b = form(
      '反馈 · 匿名仅隐藏处理列表中的姓名，系统仍保留关联及审计。请勿在正文和附件中透露身份。',
      {
        category: ['类型', map('设备问题 薪资异议 排班调整 工作体验 手套不适 培训问题 其他建议')],
        body: ['内容', 'textarea'],
        anonymous: ['匿名', 'checkbox'],
        attachment: '附件地址?',
      },
      (d) => api('/feedback', d),
    )
    upload(b, 'attachment', 'private')
  }
  table(
    el.firstChild.lastChild,
    data,
    {
      stamp: '提交时间',
      category: '类别',
      body: '内容',
      status: '状态',
      owner: '负责人',
      result: '处理结果',
    },
    (x) =>
      btn('view', '详情') + (can('manage') && x.status !== '已归档' ? btn('handle', '推进处理') : ''),
    async (a, r) => {
      if (a === 'handle')
        return form(r.status + ' → 下一状态', { result: '处理结果' }, (d) =>
          api('/feedback', { ...d, id: r.id }),
        )
      let b = modal(
        r.category,
        esc(r.body) +
          r.history.map((x) => `<p>${esc(x.stamp)} · ${esc(x.status)} · ${esc(x.result)}</p>`).join(''),
      )
      await asset(b, r.attachment, '附件')
    },
  )
}
async function settings(el) {
  let s = await api('/settings')
  el.innerHTML = `<div class="panel stack"><h2>场地与权限</h2><div class="toolbar"><button>平台设置</button><button>培训与推荐规则</button><a class="btn" href="#recruit">报名设置</a></div></div><section class="panel stack"><h2>操作审计 · 最近 500 条</h2><div></div></section>`
  let [brand, rule] = el.querySelectorAll('button')
  if (user.cloudScene && can('people'))
    brand.parentElement.insertAdjacentHTML(
      'beforeend',
      '<a class="btn" href="#accounts">本地账号管理</a>',
    )
  brand.onclick = () =>
    form(
      '系统设置',
      {
        name: '平台名称?',
        logo: 'Logo HTTPS 链接?',

        auto: ['自动生成日报与周报', 'checkbox'],
      },
      (brand) => api('/settings', { brand: { ...s.brand, ...brand } }),
      s.brand,
    )
  rule.onclick = () =>
    form(
      '规则参数',
      Object.fromEntries(
        Object.entries({
          pass: '及格分',
          count: '组卷题数',
          trainingCost: '累计培训成本',
          first: '阶段一到场天数',
          later: '阶段二培训后紧缺天数',
          visits: '阶段三总天数',
          scarce: '阶段三紧缺天数',
          reward1: '阶段一奖励',
          reward2: '阶段二奖励',
          reward3: '阶段三各奖励',
        }).map(([k, v]) => [k, [v, 'number']]),
      ),
      (rules) => api('/settings', { rules }),
      {
        pass: 90,
        count: 10,
        trainingCost: 0,
        first: 1,
        later: 1,
        visits: 3,
        scarce: 2,
        reward1: 10,
        reward2: 10,
        reward3: 10,
        ...s.rules,
      },
    )
  if (user.readOnly) {
    for (const button of [brand, rule])
      button.onclick = () =>
        modal(
          button.textContent,
          '<div class="stack">' +
            Object.entries(button === brand ? s.brand : s.rules)
              .map(([k, v]) => '<p>' + esc(k) + '　' + esc(v) + '</p>')
              .join('') +
            '</div>' || '使用默认配置',
        )
  }
  table(el.querySelector('section div'), s.audit, {
    stamp: '时间',
    user_id: '操作人',
    action: '操作',
    object: '对象',
  })
}
export function changePassword() {
  form('修改密码', { old: ['原密码', 'password'], new: ['新密码', 'password'] }, (d) =>
    api('/auth/password', d),
  )
}
export async function render(page, el) {
  if (page === 'apply' || page === 'recruit') {
    const { publicApply, adminRecruit } = await import('./recruit.js')
    return page === 'apply' ? publicApply(el) : adminRecruit(el)
  }
  if (page === 'mine' && user.fieldSite && user.role !== 'student') {
    el.innerHTML = `<section class="panel stack"><h2>${esc(user.name)} · ${roles[user.role]}</h2>
    <small>${user.readOnly ? (can('cloud_sync') ? '可同步云端数据、查看河南现场新人记录、补录和更正新人姓名。其他业务仅可查看。' : '可查看全部管理模块，不能修改业务数据。') : can('manage') ? '最高管理员，可维护账号和业务数据。' : can('plan') ? '已授权安排班次与分派任务。' : '可查看班次和申请，排班由指定领班负责。'}</small>
    <button>修改个人密码</button><a href="#notifications">消息中心 →</a></section>`
    el.querySelector('button').onclick = changePassword
    return
  }
  if (page === 'users' && user.cloudScene && can('xdata')) {
    const { roster } = await import('./roster.js')
    const params = new URLSearchParams(location.hash.split('?')[1])
    if (params.has('account')) {
      const account = params.get('account')
      const range =
        '?' +
        new URLSearchParams({ start: params.get('start') || today(), end: params.get('end') || today() })
      return roster(el, range, 'all', '', account, params.get('day'))
    }
    return roster(el)
  }
  if (page === 'users' || page === 'accounts') return users(el)
  if (page === 'referrals') return referrals(el)
  if (page === 'settings') return settings(el)
  if (page === 'feedback') return feedback(el)
  if (['training', 'learn'].includes(page)) return learning(el)
  if (page === 'notifications') {
    let data = await api('/notifications')
    el.innerHTML =
      '<div class="panel stack"><header><h2>站内信</h2><button>全部已读</button></header><small>这里接收任务分配、排班变更、审核结果和管理人员发来的站内消息。</small><div></div></div>'
    el.querySelector('button').hidden = !!user.readOnly
    el.querySelector('button').onclick = async () => {
      await api('/notifications', {})
      refresh()
    }
    table(
      el.firstChild.lastChild,
      data,
      { seen: ['状态', (r) => (r.seen ? '已读' : '未读')], text: '消息', stamp: '时间' },
      () => btn('open', '展开'),
      (a, r) => modal('站内消息', esc(r.text)),
    )
    return
  }
  let mine = page === 'mine'
  if (!mine) {
    let [week, stats] = await Promise.all([
      api('/availability?day=' + today()),
      user.fieldSite && user.role === 'student'
        ? api('/field/wages?start=' + today() + '&end=' + today()).then(
            (r) => r.entries?.filter((i) => i.uploaded != null) || [],
          )
        : api('/quality?start=' + today() + '&end=' + today()),
    ])
    let next = week.shifts.find(
      (s) => s.day >= today() && ['已发布', '已确认'].includes(s.status) && !s.departed,
    )
    let hm = (m) => String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0')
    let sum = (k) => (stats.length ? stats.reduce((n, x) => n + x[k], 0).toFixed(2) : '—')
    el.innerHTML = `<div class="welcome"><h1>你好，${esc(user.name)}</h1><p>${esc(user.status)} · ${week.slots.length} 个本周可用时段</p><a class="btn" href="${user.qualified ? '#availability' : '#learn'}">${user.qualified ? '填写本周意愿' : '查看学习任务'}</a></div>
 <section class="panel stack"><header><h2>下一班</h2><a href="#availability">本周排班 →</a></header>${next ? `<strong>${next.day}　${hm(next.start)}–${hm(next.end)}</strong><p>${esc(next.device)} · ${esc(next.task)} · ${esc(next.status)}</p>` : '<span class="muted">本周暂无待到场班次</span>'}</section>
 <section class="panel stack"><header><h2>今日成绩</h2><a href="#payroll">我的工资 →</a></header><div class="meters"><div class="metric">上传<strong>${sum('uploaded')} <small>h</small></strong></div><div class="metric">严格有效<strong>${sum('strict')} <small>h</small></strong></div></div><small>待审核 ${stats.reduce((s, x) => s + x.pending, 0)} 条 · 无记录时显示 —</small></section>
 <div class="toolbar"><a class="btn" href="#feedback">问题反馈</a><a class="btn" href="#simulator">工资试算</a><a class="btn" href="#referrals">带教与推荐</a></div>`
    if (user.fieldSite && user.role === 'student') {
      const { myTasks } = await import('./workbench.js')
      const { personalShifts } = await import('./field.js')
      const card = el.querySelector('section')
      if (!next) card.lastElementChild.remove()
      card.insertAdjacentHTML('beforeend', personalShifts(week.fieldShifts))
      await myTasks(el)
    }
    return
  }
  el.innerHTML = `<div class="welcome"><h1>${mine ? '我的资料' : '你好，'}${mine ? ' · ' : ''}${esc(user.name)}</h1><p>${roles[user.role]}　·　${esc(user.status)}</p><a class="btn" href="${user.qualified ? '#availability' : '#learn'}">${user.qualified ? '填写本周意愿' : '查看学习任务'}</a></div><div class="panel stack">${Object.entries(
    mine
      ? {
          payroll: '我的工资',
          referrals: '带教与推荐',
          simulator: '收入试算',
          knowledge: '知识库',
          feedback: '提交反馈',
          notifications: '消息中心',
        }
      : { availability: '排班与补位', learn: '学习与考试', payroll: '成绩与工资', feedback: '问题反馈' },
  )
    .map(([k, v]) => `<a class="rowitem" href="#${k}">${v}　→</a>`)
    .join('')}<button>查看个人档案</button><button>修改密码</button></div>`
  let [view, pwd] = el.querySelectorAll('button')
  view.onclick = () => profile(user.id)
  pwd.onclick = () =>
    form('修改密码', { old: ['原密码', 'password'], new: ['新密码', 'password'] }, (d) =>
      api('/auth/password', d),
    )
}
