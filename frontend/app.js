import { api, modal, can, user, esc, refresh, today, toast } from './ui.js'
import { roles } from './accounts.js'
import { render as people } from './people.js'
import { render as insights, operating } from './insights.js'
import { render as ops } from './ops.js'
import { render as plan } from './plan.js'
import { render as pay } from './pay.js'
import { render as xdata } from './xdata.js'
const paths = {
  cloud: 'M5 18h13a4 4 0 0 0 0-8 6 6 0 0 0-12-1 4.5 4.5 0 0 0-1 9M9 13l3-3 3 3M12 10v11',
  home: 'M3 10l9-7 9 7v10H4V10M9 20v-7h6v7',
  bars: 'M3 20h18M5 16v-4m7 4V5m7 11V9',
  pulse: 'M2 12h5l3-8 4 16 3-8h5',
  people: 'M3 20v-2q0-5 6-5t6 5v2M16 13q5 0 5 6M14 4q6 3 1 7M12 7a3 3 0 1 1-6 0 3 3 0 0 1 6 0',
  book: 'M12 6Q7 3 3 5v14q5-2 9 0 4-2 9 0V5q-4-2-9 1v13',
  calendar: 'M3 5h18v16H3zM8 3v5m8-5v5M3 11h18M7 15h2m4 0h3',
  task: 'M7 4H4v17h16V4h-3M8 3h8v4H8zM8 14l3 3 5-6',
  screen: 'M3 4h18v13H3zM12 17v4m-5 0h10M6 13h5',
  box: 'M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5m-9 5v10M8 4l9 5',
  pay: 'M3 6h18v14H3zM3 10h18m-6 6h3M5 6V3h12v3',
  report: 'M5 3h10l4 4v14H5zM9 12h6m-6 4h6M14 3v5h5',
  mail: 'M3 5h18v14H3zM4 6l8 7 8-7',
  settings: 'M4 6h4m4 0h8M4 17h9m4 0h3M8 3h4v6H8zM13 14h4v6h-4z',
  moon: 'M20 15A9 9 0 0 1 9 3a9 9 0 1 0 11 12Z',
  logout: 'M11 4H4v16h7M9 12h12m-5-5 5 5-5 5',
  menu: 'M3 5h18M3 12h18M3 19h18',
}
export const icon = (k) =>
  `<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.7"><path d="${paths[k] || paths.task}"/></svg>`
const brand = () =>
  `<div class="brand">${user.brand?.logo?.startsWith('https://') ? `<img src="${esc(user.brand.logo)}">` : `<svg viewBox="0 0 40 40"><rect width="40" height="40" fill="#0ca58e" rx="11"/><path stroke="white" stroke-width="3" stroke-linecap="round" d="M9 18v5m6-11v16m6-21v26m6-21v16m6-10v5"/></svg>`}<div>${esc(user.brand?.name || 'DCMS')}<small>触觉采集运营平台</small></div></div>`
const portal = async (page, el) => (await import('./portal.js')).render(page, el)
const pages = {
  overview: ['运营总览', 'home', insights, 'analytics'],
  production: ['今日生产', 'pulse', ops, 'ops'],
  schedules: ['排班中心', 'calendar', plan, 'plan_read'],
  tasks: ['任务管理', 'task', ops, 'ops'],
  users: ['人员管理', 'people', people, 'roster'],
  training: ['内部培训', 'book', people, 'teach'],
  referrals: ['带教与推荐', 'people', people],
  devices: ['设备管理', 'screen', ops, 'assets'],
  assets: ['资产履历', 'box', ops, 'assets'],
  inventory: ['物料盘点', 'box', ops, 'assets'],
  quality: ['成绩与质检', 'task', pay, 'pay'],
  xdata: ['云端数据', 'cloud', xdata, 'xdata'],
  payroll: ['薪资管理', 'pay', pay],
  analytics: ['数据分析', 'bars', insights, 'analytics'],
  reports: ['自动报告', 'report', insights, 'reports'],
  knowledge: ['知识库', 'book', insights],
  feedback: ['问题反馈', 'mail', people],
  notifications: ['消息中心', 'mail', people],
  settings: ['系统设置', 'settings', people, 'settings'],
  home: ['首页', 'home', people],
  availability: ['排班', 'calendar', plan],
  learn: ['学习', 'book', people],
  duty: ['领班工作台', 'home', portal, 'roster'],
  instructions: ['任务清单', 'task', portal],
  records: ['我的录制', 'bars', portal],
  recruit: ['报名与培训', 'book', people, 'roster'],
  mine: ['我的', 'people', people],
  simulator: ['工资计算器', 'pay', pay],
  apply: ['项目报名', 'people', people],
  accounts: ['账号管理', 'settings', people, 'people'],
  localTasks: ['本地任务配置', 'task', (_, el) => ops('tasks', el), 'ops'],
  localDevices: ['本地主机配置', 'screen', (_, el) => ops('devices', el), 'assets'],
  ledger: ['本地工资台账', 'pay', pay, 'pay'],
}
const app = document.querySelector('#app')
history.scrollRestoration = 'manual'
function saveRail() {
  const rail = app.querySelector('.rail')
  if (rail?.clientHeight && rail.dataset.scrollKey)
    sessionStorage.setItem(rail.dataset.scrollKey, String(rail.scrollTop))
}
window.addEventListener('pagehide', saveRail)
let demo = false,
  seq = 0
function mode() {
  document.documentElement.classList.toggle('dark', localStorage.mode === 'dark')
}
function toggleMenu(open) {
  const rail = app.querySelector('.rail')
  if (!rail) return
  rail.classList.toggle('open', open)
  app.querySelector('#menu').setAttribute('aria-expanded', String(open))
  app.querySelector('.work').inert = open
}
window
  .matchMedia('(max-width: 900px), (pointer: coarse) and (max-width: 1024px)')
  .addEventListener('change', () => toggleMenu(false))
mode()
function login() {
  app.innerHTML = `<div class="sign"><div class="panel stack">${brand()}<h1>登录工作台</h1><small>已报名的新人可用报名账号继续学习、查看成绩和入群信息。</small><form class="stack"><label>账号<input required name="username" autocomplete="username" placeholder="输入 DCMS 账号"></label><label>密码<input required type="password" name="password" autocomplete="current-password" placeholder="输入密码"></label><button class="primary">登录</button></form><header><a class="btn" href="#apply">了解项目与报名</a><a href="#simulator">工资计算器</a></header><small>初次参与请从报名入口开始。实操与排班等待领班安排。</small>${user.cloudWorkspace ? '<small>请使用 DCMS 账号。XData 账号仅用于登录云平台。</small>' : ''}</div></div>`
  const form = app.querySelector('form')
  form.onsubmit = async (e) => {
    e.preventDefault()
    let btn = e.submitter
    btn.disabled = true
    try {
      let r = await api('/auth/login', Object.fromEntries(new FormData(e.target)))
      localStorage.token = r.token
      if (['#start', '#xdata', '#recruit', '#accounts', '#schedules'].includes(location.hash.split('?')[0])) refresh()
      else location.hash = 'start'
    } finally {
      btn.disabled = false
    }
  }
}
function nav(list, p) {
  return list
    .flatMap((k) => {
      if (k === 'users' && user.cloudScene && can('people')) return [k, 'accounts']
      if (k === 'users' && user.role === 'lead') return [k, 'recruit']
      if (k === 'training') return ['recruit', k]
      return [k]
    })
    .map(
      (k) =>
        `<a href="#${k}" class="${p === k ? 'active' : ''}">${icon(pages[k][1])}${pageName(k)}</a>`,
    )
    .join('')
}
function pageName(k) {
  if (k === 'payroll' && !can('pay')) return '我的工资'
  return pages[k][0]
}
async function draw() {
  const n = ++seq
  document.querySelectorAll('dialog').forEach((d) => d.close())
  let p = location.hash.slice(1).split('?')[0],
    logged = !!localStorage.token
  try {
    if (logged) {
      const account = await api('/auth/me')
      if (seq !== n) return
      Object.keys(user).forEach((key) => delete user[key])
      Object.assign(user, account)
      demo = user.demo
    } else {
      const info = ['apply', 'simulator'].includes(p)
        ? await api('/applications/public?student=true')
        : await api('/applications/public')
      if (seq !== n) return
      Object.keys(user).forEach((k) => delete user[k])
      user.demo = demo = info.demo
      user.brand = info.brand
      user.cloudWorkspace = info.cloudWorkspace
      if (!['apply', 'simulator'].includes(p)) {
        if (!app.querySelector('.sign form')) login()
        return
      }
    }
    if (seq !== n) return
    const applicant = user.role === 'applicant'
    let staff = !!user.permissions?.length && !applicant && user.role !== 'collector'
    let available = Object.keys(pages)
      .slice(0, 19)
      .filter(
        (k) => (!pages[k][3] || can(pages[k][3])) && !(user.fieldSite && k === 'payroll' && !can('pay')),
      )
    if (!pages[p] || p === 'login') p = staff ? available[0] : 'home'
    if (pages[p][3] && !can(pages[p][3])) p = 'mine'
    if (user.role === 'lead' && user.fieldSite) {
      available = available.filter((k) => !['production', 'referrals'].includes(k))
      if (!location.hash || ['start', 'login', 'home', 'production'].includes(location.hash.slice(1)))
        p = 'duty'
      if (['payroll', 'availability', 'referrals', 'localTasks'].includes(p)) p = 'duty'
    }
    if (
      user.fieldSite &&
      user.role === 'student' &&
      logged &&
      ![
        'home',
        'availability',
        'mine',
        'payroll',
        'instructions',
        'records',
        'notifications',
        'feedback',
        'knowledge',
        'simulator',
        'apply',
      ].includes(p)
    )
      p = 'home'
    if (p === 'payroll' && !can('pay') && user.role !== 'student') p = 'mine'
    if (applicant && p !== 'simulator') {
      p = 'apply'
      if (!location.hash.startsWith('#apply')) history.replaceState(null, '', '#apply')
    }
    const fieldPlan = p === 'schedules' && user.fieldSite
    const active = p
    const title =
      p === 'apply' && user.onboarding
        ? '新人培训'
        : fieldPlan && location.hash === '#schedules?devices'
          ? '按日查看现场班次'
          : pageName(active)
    const railKey = 'rail-scroll-' + user.site_id + '-' + user.id
    const identity = [user.name, roles[user.role]]
      .filter((value, i, all) => value && all.indexOf(value) === i)
      .join(' · ')
    const navigation = JSON.stringify([
      railKey,
      available,
      user.brand,
      user.fieldSite,
      user.cloudScene,
      identity,
    ])
    const current = app.querySelector('.rail')
    const reuse = staff && current?.navigationKey === navigation
    const side =
      staff && !reuse
        ? `<nav id="navigation" class="rail" aria-label="管理菜单">
          <div class="mobile rail-user"><a href="#mine" class="${active === 'mine' ? 'active' : ''}">${icon('people')}<span>${esc(identity)}<small>我的资料与密码</small></span></a>
          <button aria-label="关闭菜单" data-dismiss-menu>×</button></div>${brand()}${[
            ['现场运营', 0, 4],
            ['人员与资源', 4, 10],
            ['核算与协作', 10, 19],
          ]
            .map(([name, a, b]) => {
              let keys = Object.keys(pages)
                .slice(a, b)
                .filter((k) => available.includes(k))
              if (a === 0 && user.role === 'lead' && user.fieldSite) keys.unshift('duty')
              return keys.length ? ' <b>' + name + '</b>' + nav(keys, active) : ''
            })
            .join(
              '',
            )}<div class="foot">Asia / Shanghai · UTC+8</div></nav><button type="button" class="rail-shade" aria-label="收起管理菜单" tabindex="-1" data-dismiss-menu></button>`
        : ''
    const badge = user.readOnly
      ? can('cloud_sync') ? '云端同步 · 新人管理' : '全站只读'
      : user.role === 'lead'
        ? can('plan')
          ? '可排班'
          : '排班只读'
        : ''
    const tabs =
      user.fieldSite && user.role === 'student'
        ? ['home', 'availability', 'payroll', 'mine']
        : ['home', 'availability', 'learn', 'mine']
    const accountLinks = applicant
      ? '<button id="out">退出登录</button>'
      : logged
        ? `<a href="#notifications" aria-label="消息中心，${Number(user.unread) || 0} 条未读">${icon('mail')} ${user.unread || ''}</a><a class="desktop" href="#mine">${esc(identity)}</a><button id="out" aria-label="退出登录">${icon('logout')}</button>`
        : '<a href="#login">登录</a>'
    const publicPage = !logged && ['apply', 'simulator'].includes(p)
    const content = `<div class="${staff ? 'work' : 'student'}"><div class="topbar">${staff ? `<button class="mobile" id="menu" aria-label="管理菜单" aria-expanded="false" aria-controls="navigation">${icon('menu')}</button>` : ''}<div class="site-label"><strong>${publicPage ? '<span class="pj-brand">' + icon('box') + '学生实践</span>' : esc(user.site?.name || 'DCMS')}</strong>${demo ? '<span class="badge">演示</span>' : user.cloudScene ? '<span class="badge">XData · 预发布</span>' : ''}</div><div class="grow"></div><button title="切换明暗" aria-label="切换明暗" id="mode">${icon('moon')}</button>${accountLinks}</div>
 <main><header class="heading"><h1>${esc(title)}</h1>${badge ? `<span class="access-badge">${badge}</span>` : ''}<span class="muted">${today()}</span></header><div id="page"><div class="loading">正在读取…</div></div></main>
 ${!staff && logged && !applicant ? `<nav class="bottom">${nav(tabs, p)}</nav>` : ''}</div>`
    if (reuse) {
      // Leave the scroll container and its children mounted during every page refresh.
      app.querySelector('.work').outerHTML = content
      for (const link of current.querySelectorAll('a'))
        link.classList.toggle('active', link.hash === '#' + active)
    } else {
      saveRail()
      app.innerHTML = side + content
    }
    document.title = title + (publicPage ? ' · 学生实践' : ' · DCMS')
    app.querySelector('#mode').onclick = () => {
      localStorage.mode = localStorage.mode === 'dark' ? 'light' : 'dark'
      mode()
    }
    if (staff) {
      const rail = app.querySelector('.rail')
      if (!reuse) {
        rail.navigationKey = navigation
        rail.dataset.scrollKey = railKey
        rail.scrollTop = Number(sessionStorage.getItem(railKey)) || 0
        rail.addEventListener('scroll', saveRail, { passive: true })
      }
      toggleMenu(false)
      app.querySelector('#menu').onclick = () => toggleMenu(!rail.classList.contains('open'))
    }
    if (logged)
      app.querySelector('#out').onclick = async () => {
        await api('/auth/logout', {})
        delete localStorage.token
        if (location.hash === '#login') refresh()
        else location.hash = 'login'
      }
    let el = document.querySelector('#page')
    el.innerHTML = ''
    if (user.role === 'student' && user.fieldSite && ['home', 'mine'].includes(p)) await portal(p, el)
    else if (user.cloudScene && ['devices', 'tasks'].includes(p)) {
      const work = await import('./workbench.js')
      await work[p](el)
    } else if (
      user.cloudScene &&
      can('xdata') &&
      (can('analytics') || can('pay')) &&
      ['overview', 'analytics', 'quality', 'production'].includes(p)
    ) {
      await operating(p, el)
    } else await pages[p][2](p, el)
    if (user.onboarding && user.role === 'student' && ['home', 'mine'].includes(p))
      el.insertAdjacentHTML('afterbegin', '<a class="btn" href="#apply">新人培训 · 复习与项目群入口 →</a>')
    if (user.setupPassword && el.isConnected) {
      const notice = document.createElement('div')
      notice.className = 'toolbar'
      notice.innerHTML =
        '<small>当前浏览器仍处于登录状态。请在退出前设置本机 admin 密码。</small><button>设置本机密码</button>'
      notice.querySelector('button').onclick = () => {
        const box = modal(
          '设置本机 admin 密码',
          '<form class="stack"><label>本机新密码<input name="new" type="password" required minlength="12" maxlength="128" autocomplete="new-password"></label><label>再次输入<input name="again" type="password" required autocomplete="new-password"></label><small>至少 12 位，请与云平台密码分开。</small><button class="primary">保存密码</button></form>',
        )
        box.firstChild.onsubmit = async (e) => {
          e.preventDefault()
          const data = Object.fromEntries(new FormData(e.target))
          if (data.new !== data.again) return toast('两次密码不一致')
          await api('/auth/password', { new: data.new })
          box.close()
          toast('本机密码已保存')
          refresh()
        }
      }
      el.prepend(notice)
    }
  } catch (e) {
    if (n !== seq) return
    let target = document.querySelector('#page') || app
    target.innerHTML = `<section class="panel stack"><h2>加载未完成</h2><p>${esc(e.message)}</p><button id="retry">重新加载</button><a href="#start">返回首页</a></section>`
    target.querySelector('#retry').onclick = refresh
  }
}
document.addEventListener('click', (e) => {
  if (e.target.closest('.rail a,[data-dismiss-menu]')) toggleMenu(false)
})
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && app.querySelector('.rail.open')) {
    toggleMenu(false)
    app.querySelector('#menu').focus()
  }
})
window.addEventListener('hashchange', () => {
  window.scrollTo(0, 0)
  draw()
})
window.addEventListener('reloadpage', draw)
window.addEventListener('storage', (e) => {
  // Drop contact images and roster details if another tab ends or switches the session.
  if (e.key === 'token' && app.querySelector('.recruit')) {
    document.querySelector('#page').replaceChildren()
    draw()
  }
})
draw()
