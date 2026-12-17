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
import { roles, labels, accountTools } from './accounts.js'
function share(ref = '') {
  let link =
    location.href.split('#')[0] +
    '#apply?site=' +
    site() +
    (ref ? '&ref=' + encodeURIComponent(ref) : '')
  return `<div class="toolbar"><img width="114" alt="报名二维码" src="/api/v1/qr?text=${encodeURIComponent(link)}"><a style="overflow-wrap:anywhere;flex:1" href="${esc(link)}">${esc(link)}</a></div>`
}
async function apply(el) {
  let r = await api('/applications/public?site_id=' + site())
  el.innerHTML = `<section class="welcome"><h1>触觉数据采集员招募</h1><p>在校内授权场景佩戴触觉手套，完成指定的日常操作。通过培训和实操后，自主提交可用时段。</p><a class="btn" href="#simulator">先试算工资</a></section><div class="panel stack"><h2>工作安排</h2>早班 08:30–12:30 · 中班 12:30–17:30 · 晚班 17:30–22:30<p>整班津贴 + 上传奖励 + 有效绩效。临时班按有效时长计酬，最终以审核明细为准。</p>${r.courses.map((x) => `<details><summary>${esc(x.title)}</summary>${esc(x.body)}</details>`).join('')}<details><summary>没有经验可以参加吗？</summary>可以。请按顺序完成学习和考试，遵守保密要求。提交意愿后需等待排班确认。</details><button class="primary">填写报名表</button>${r.demo ? '演示邀请码 LY2026' : ''}${share()}</div>`
  const signup = el.querySelector('button')
  signup.textContent = user.id ? '当前已登录，请退出后注册新账号' : '注册采集员账号'
  signup.disabled = !!user.id
  signup.insertAdjacentHTML(
    'beforebegin',
    '<div class="field-note">新人凭报名邀请码注册，提交后可登录查看审核进度。已在岗的采集员和管理人员请联系管理员开通。</div>',
  )
  signup.onclick = () => {
    let draft = JSON.parse(sessionStorage.join || '{}')
    let b = form(
      '新采集员注册',
      {
        username: '用户名（字母、数字或汉字）',
        password: ['密码（至少 8 位）', 'password'],
        confirmPassword: ['再次输入密码', 'password'],
        invite: '报名邀请码',
        name: '姓名',
        contact: '联系方式',
        school: '学校',
        major: '专业',
        grade: '年级',
        period: '预计参与周期',
        availability: '每周可用时间',
        flex: ['愿意临时补位', 'checkbox'],
        ref: '推荐码?',
        note: '备注?',
        ...(r.brand.extra ? { extra: r.brand.extra + '?' } : {}),
      },
      async (data) => {
        if (data.password !== data.confirmPassword) throw Error('两次输入的密码不一致')
        delete data.confirmPassword
        await api('/applications?site_id=' + site(), {
          ...data,
          extra: { [r.brand.extra || '补充']: data.extra },
        })
        delete sessionStorage.join
        location.hash = 'login'
        toast('报名成功，请登录查看审核状态')
      },
      { ...draft, ref: new URLSearchParams(location.hash.split('?')[1]).get('ref') || draft.ref },
    )
    for (const input of b.querySelectorAll('input[type=password]')) {
      input.autocomplete = 'new-password'
      input.minLength = 8
      input.maxLength = 128
    }
    b.oninput = () => {
      let d = Object.fromEntries(new FormData(b.querySelector('form')))
      delete d.confirmPassword
      delete d.password
      delete d.invite
      sessionStorage.join = JSON.stringify(d)
    }
  }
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
  let data = await api('/users')
  let mentors = Object.fromEntries(data.filter((x) => x.qualified).map((x) => [x.id, x.name]))
  el.innerHTML = '<div class="panel"></div>'
  if (user.role === 'admin') {
    const panel = document.createElement('div')
    el.append(panel)
    el.firstChild.style.order = '1'
    await accountTools(panel, data)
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
      role: ['角色', (x) => roles[x.role]],
      major: '专业',
      grade: '年级',
      contact: '联系方式',
      mentor: '带教',
      referrer: '推荐人',
    },
    (r) =>
      btn('profile', '档案') +
      btn('edit', '审核 / 修改') +
      btn('msg', '私信') +
      btn('ref', '推荐人') +
      (user.role === 'admin' && r.id !== user.id ? btn('role', '角色') : ''),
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
              map('已报名 待审核 待培训 学习中 待考试 待实操 试采集 正式采集 机动人员 暂停参与 退出'),
            ],
            mentor: ['带教?', { '': '未分配', ...mentors }],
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
      return form('变更推荐人', { referrer: ['推荐人', mentors], reason: '原因' }, (d) => upd(r, d), r)
    },
    {
      批量通过报名: async (list) => {
        for (let r of list) if (r.status === '待审核') await upd(r, { status: '待培训' })
      },
    },
  )
}
async function referrals(el) {
  let [data, us] = await Promise.all([api('/referrals'), api('/users')])
  let learners = us.filter((x) => x.mentor === user.id && x.status === '待实操')
  el.innerHTML = `<section class="panel stack"><h2>我的推荐码　${esc(user.code)}</h2>${user.qualified ? share(user.code) : '取得资格后可邀请新人'}<div id="mentors"></div></section><section class="panel stack"><h2>推荐关系</h2><div id="refs"></div><h2>奖励明细</h2><div id="rewards"></div></section>`
  if (learners.length)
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
      (can('people') || can('pay')) && row.status === '待审核'
        ? btn('已确认', '确认') + btn('已撤销', '撤销')
        : '',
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
      btn('view', '详情') + (can('people') && x.status !== '已归档' ? btn('handle', '推进处理') : ''),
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
  el.innerHTML = `<div class="panel stack"><h2>场地与权限</h2><div class="toolbar"><button>品牌与招募</button><button>培训与推荐规则</button>${user.role === 'admin' ? '<select>' + options(roles, 'lead') + '</select><button>角色权限</button>' : ''}</div></div><section class="panel stack"><h2>操作审计 · 最近 500 条</h2><div></div></section>`
  let [brand, rule, role] = el.querySelectorAll('button')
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
        invite: '报名邀请码（留空关闭）?',
        extra: '自定义报名字段?',
        auto: ['自动生成日报与周报', 'checkbox'],
      },
      ({ invite, ...brand }) => api('/settings', { invite, brand }),
      { ...s.brand, invite: s.invite },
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
  if (role)
    role.onclick = () => {
      let key = el.querySelector('select').value
      if (key === 'admin') return toast('系统管理员保留全部权限')
      form(
        roles[key],
        Object.fromEntries(Object.entries(labels).map(([k, v]) => [k, [v, 'checkbox']])),
        (d) => api('/settings', { roles: { ...s.roles, [key]: Object.keys(d).filter((k) => d[k]) } }),
        Object.fromEntries(s.roles[key].map((x) => [x, true])),
      )
    }
  table(el.querySelector('section div'), s.audit, {
    stamp: '时间',
    user_id: '操作人',
    action: '操作',
    object: '对象',
  })
}
export async function render(page, el) {
  if (page === 'apply') return apply(el)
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
  if (!mine && user.role === 'applicant') {
    el.innerHTML = `<section class="welcome"><h1>${esc(user.name)}，报名已提交</h1><p>当前状态 · ${esc(user.status)}</p>
    <a class="btn" href="#notifications">查看审核消息</a></section>
    <section class="panel stack"><h2>接下来怎么做</h2><p>管理员审核后，可按安排参加培训和考核。通过验收并完成名单绑定后，即可查看个人排班和工资。</p><a href="#mine">我的资料与密码 →</a></section>`
    return
  }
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
