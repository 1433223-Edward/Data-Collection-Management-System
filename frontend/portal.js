import { api, esc, can, today, user } from './ui.js'
import { dossier } from './roster.js'
import { myTasks } from './workbench.js'
import { changePassword } from './people.js'
import { slotMode, slotResources } from './timetable.js'

const hours = (n) => (n == null ? '—' : Number(n).toFixed(2) + ' h')
const amount = (n) => (n == null ? '—' : '¥' + Number(n).toFixed(2))
const pct = (n) => (n == null ? '—' : (100 * n).toFixed(1) + '%')
const metric = (label, value) => `<div><small>${label}</small><strong>${value}</strong></div>`
const link = (href, label, sub) =>
  `<a class="desk-link" href="#${href}"><span><b>${label}</b><small>${sub}</small></span><i>→</i></a>`
const stats = (...items) => `<div class="desk-stats">${items.join('')}</div>`
const note =
  '<div class="review-note">有效数据还未审核完。待筛内容通过后，试算薪资可能上浮，最终以核对结果为准。</div>'
const profile = (query = '') => api('/field/profile/' + user.id + query)
const unbound = '<p class="field-note">请联系管理员核对并绑定你的现场采集账号。</p>'

async function duty(el) {
  const [board, tasks] = await Promise.all([api('/field/day?day=' + today()), api('/work/tasks')])
  const people = board.people.filter((p) => p.group === 'active')
  const arranged = (p) => p.slots.some((s) => s.action !== '排除')
  const pending = people.filter((p) => p.intents.length && !arranged(p))
  const available = tasks.groups.filter((t) => !t.capped && !t.missing)
  const working = people.filter(arranged)
  const planner = can('plan')
  el.innerHTML = `<div class="stack desk"><section class="desk-hero">
 <header><span>${esc(user.fieldSite)}　/　${esc(user.name)}</span><a href="#schedules">查看排班 →</a></header>
 <h2>${board.stopped ? '今日停产' : pending.length ? '今天有 ' + pending.length + ' 人待安排' : '今日班次概况'}</h2>
 ${stats(metric('在岗名单', people.length + ' 人'), metric('已排班', working.length + ' 人'), metric('可采任务', available.length + ' 类'))}
 </section>
 <div class="desk-links">
 ${link('schedules', planner ? '安排班次' : '排班与申请', planner ? '选择人员、设备和任务' : '查看当日人员与设备')}
 ${link('tasks', '任务进度', tasks.groups.filter((t) => t.capped).length + ' 类已满 10 小时')}
 ${link('users', '人员档案', '到场次数与录制效率')}
 ${link('recruit', '报名与培训', '新人名单、考试与入群码')}
 ${link('xdata', '同步云端数据', '最近采集日 ' + esc(tasks.last))}
 </div>
 <section class="panel stack"><header><h2>今日申请</h2><a href="#schedules">${planner ? '前往排班' : '查看全部'} →</a></header>
 ${pending.map((p) => link('schedules?name=' + encodeURIComponent(p.account), esc(p.name), p.intents.map((s) => hm(s.start) + '–' + hm(s.end)).join('　'))).join('') || '<small>当前没有待安排的申请。</small>'}
 </section>
 <div class="desk-links">${link('devices', '设备管理', '逐日时长与人员明细')}${link('devices?life', '更换与寿命', '更换记录与累计录制')}${link('assets', '资产履历', '登记、流转与追溯')}${link('inventory', '物料盘点', '库存与盘点任务')}</div></div>`
}
const hm = (m) => String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0')

async function home(el) {
  const [r, week] = await Promise.all([profile(), api('/availability?day=' + today())])
  const p = r.members[0]
  const recent = p?.daily.findLast((d) => d.uploadedCount > 0)
  const shifts = (week.fieldShifts || [])
    .filter((d) => d.day >= today())
    .flatMap((d) => d.slots.filter((s) => s.action !== '排除').map((s) => ({ ...s, day: d.day })))
  const next = shifts[0]
  el.innerHTML = `<div class="stack desk">
 <section class="welcome desk-hero">
 <header><span>${esc(user.fieldSite)}　/　采集员</span><a href="#instructions">任务清单 ↗</a></header>
 <h2>你好，${esc(user.name)}</h2>
 <div class="desk-next"><small>${next ? '下一班 · ' + next.day : '未来七天'}</small>
 <strong>${next ? esc([slotMode(next), next.shift, next.planned || next.period].filter(Boolean).join('　')) : '暂未安排班次'}</strong>
 ${next ? `<span>${esc(slotResources(next))}</span>` : ''}</div>
 <a class="btn" href="#availability">${next ? '查看安排与申请' : '申请班次'} →</a></section>
 ${
   !p
     ? unbound
     : `<section class="panel stack"><header><h2>最近录制</h2><a href="#records">按天查看 →</a></header>
 ${recent ? `<small>${recent.day} · 已成功上传的记录</small>${stats(metric('录制时长', hours(recent.uploaded)), metric('严格有效', hours(recent.strict)), metric('待筛', (recent.pending ?? '—') + ' 条'))}` : '<small>当前统计周期内暂无录制记录。</small>'}
 </section>
 <section class="panel stack"><header><h2>我的工资</h2><a href="#payroll">每日明细 →</a></header><small>${r.start} 至 ${r.end} · 计薪 ${p.salary.paidDays} 天</small>
 ${stats(metric('试算合计', amount(p.salary.total)), metric('平均时薪', amount(p.salary.hourly)), metric('到场', p.attendanceDays + ' 天'))}
 ${p.salary.pendingDays ? note : '<small>工资为试算金额，最终以核对结果为准。</small>'}</section>`
 }
 </div>`
  if (p) await myTasks(el)
}
async function records(el, query = '') {
  const r = await profile(query),
    p = r.members[0]
  if (!p) {
    el.innerHTML = unbound
    return
  }
  const days = p.daily.filter((d) => d.uploadedCount || p.plan[d.day]).reverse()
  el.innerHTML = `<div class="desk stack"><section class="panel stack">
 <form class="toolbar"><input required type="date" name="start" value="${r.start}" aria-label="开始日期">至<input required type="date" name="end" value="${r.end}" aria-label="结束日期"><button>查询</button></form>
 ${stats(metric('累计录制', hours(p.uploaded)), metric('严格有效', hours(p.strict)), metric('有效率', pct(p.rate)))}
 <small>已同步 ${r.daysCovered} 天。录制时长按上传成功的内容统计。</small></section>
 ${
   days
     .map(
       (
         d,
       ) => `<button class="panel stack day-row" data-record="${d.day}"><header><b>${d.day}</b><span class="badge">${esc(d.salary?.status || '待核实')}</span></header>
 <div class="bar"><i style="width:${Math.min(100, (d.rate || 0) * 100)}%"></i></div>
 <span>录制 ${hours(d.uploaded)}　有效 ${hours(d.strict)}</span>
 <header><small>待筛 ${d.pending ?? '—'} 条</small><b>当日试算 ${amount(d.salary?.total)} →</b></header>${d.pending ? note : ''}</button>`,
     )
     .join('') || '<section class="panel">当前范围内暂无排班或录制记录。</section>'
 }</div>`
  el.querySelector('form').onsubmit = (e) => {
    e.preventDefault()
    records(el, '?' + new URLSearchParams(new FormData(e.target)))
  }
  for (const b of el.querySelectorAll('[data-record]'))
    b.onclick = () => dossier(p, r, null, b.dataset.record)
}
async function instructions(el) {
  const r = await api('/work/instructions')
  const valid = /^https:\/\//i.test(r.url)
  el.innerHTML = `<section class="stack desk"><div class="panel stack"><header><h2>采集任务 · ${r.items.length} 项</h2>${valid ? `<a class="btn primary" href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">飞书任务清单 ↗</a>` : ''}</header>
 <small>${esc(r.guidance || '请按已安排的任务和设备录制。')}</small><input aria-label="搜索任务" type="search" placeholder="搜索任务编号、名称、场景"></div><div class="stack" data-cards></div></section>`
  const input = el.querySelector('input')
  input.oninput = () => {
    const q = input.value
      .trim()
      .toLowerCase()
      .replace(/^hnt(?=\d)/, 't')
    el.querySelector('[data-cards]').innerHTML =
      r.items
        .filter((t) => [t.code, t.scenario, t.title].join(' ').toLowerCase().includes(q))
        .map(
          (t) =>
            `<details class="panel"><summary><b>${esc(t.code)} · ${esc(t.title)}</b><br><small>${esc(t.scenario)}</small></summary><p>${esc(t.action)}</p><p>物料　${esc(t.materials)}</p>${valid ? `<a href="${esc(r.url + '#' + t.anchor)}" target="_blank" rel="noopener noreferrer">查看示范 ↗</a>` : ''}</details>`,
        )
        .join('') || '<p class="field-note">暂无匹配任务，请向领班核对。</p>'
  }
  input.oninput()
}
async function mine(el) {
  el.innerHTML = `<div class="desk stack"><section class="desk-hero"><span>采集员　/　${esc(user.fieldSite)}</span><h2>${esc(user.name)}</h2><button class="btn" data-profile>查看个人档案</button></section>
 <div class="desk-links">${link('instructions', '任务清单', '动作、物料与示范')}${link('records', '我的录制', '每天的录制与有效时长')}${link('payroll', '我的工资', '每日试算与薪资汇总')}${link('notifications', '消息中心', '班次安排与提醒')}${link('feedback', '问题反馈', '提交问题或查看处理进度')}</div>
 <button data-password>修改密码</button></div>`
  el.querySelector('[data-password]').onclick = changePassword
  el.querySelector('[data-profile]').onclick = async () => {
    const r = await profile()
    if (r.members.length) dossier(r.members[0], r)
    else el.querySelector('[data-profile]').outerHTML = unbound
  }
}
export function render(page, el) {
  return { duty, home, mine, records, instructions }[page](el)
}
