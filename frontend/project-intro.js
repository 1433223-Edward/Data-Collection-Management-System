import { esc, user } from './ui.js'
import {
  allowance,
  breakdown,
  calculationSteps,
  dayNames,
  daySwitch,
  glyph,
  nice,
  payGuide,
  shifts,
} from './student-pay.js'

function dateLabel(iso, year = true) {
  const [y, m, d] = iso.split('-').map(Number)
  return (year ? y + ' 年 ' : '') + m + ' 月 ' + d + ' 日'
}

function periods(info) {
  const {
    phase1_start: start = '2026-12-07',
    phase1_end: end = '2026-12-20',
    phase2_end: last = '2027-01-31',
  } = info
  return `<div class="pj-periods">
    <div><span>第一期</span><b>${dateLabel(start)} 至 ${dateLabel(end, start.slice(0, 4) !== end.slice(0, 4))}</b></div>
    <div><span>第二期</span><b>延长至 ${dateLabel(last)}</b></div>
  </div>`
}

function schedule(rule) {
  return `<section class="sp-sheet pj-schedule">
    <h2>哪些时间可以来？</h2>
    <p>按课表提交空闲时间，等领班确认后再到场。下表只列<b>上完整班的基础收入</b>，还可以再加上传奖励和合格时间收入。</p>
    <div class="pj-shifts">${shifts
      .slice(0, 3)
      .map(
        ([name, hours, mins, icon], i) =>
          `<div><b>${glyph(icon)}${name}<small>${mins / 60} 小时</small></b><time>${hours}</time>
       <div>工作日 <b>${nice(allowance(rule, i, 0))} 元</b></div><div>周末及节假日 <b>${nice(allowance(rule, i, 1))} 元</b></div>
       </div>`,
      )
      .join('')}</div>
    <h3>有保底吗？</h3>
    <p><b>整班有基础收入，临时班没有。</b> 按时到岗、做完整班并交接，核对完成后就有表里这笔钱，叫“整班津贴”。没有固定月薪，也不保证每小时都能拿到示例中的金额。</p>
    <p><b>只有零散时间？</b> 可以申请临时班。当天只上临时班，没有整班津贴和上传奖励。只算合格的录制时间，每合格 1 小时，工作日 ${nice(rule.temp[0])} 元，周末及节假日 ${nice(rule.temp[1])} 元。</p>
  </section>`
}

function sample(rule, examples, day, site) {
  const r = examples[day]
  return `<div class="pj-example-top"><h2>一个中班能拿多少？</h2>${daySwitch(day)}</div>
    <p>假设上满 5 小时，其中 3 小时的录制成功上传。每 10 分钟有 7 分钟合格，也就是 70% 通过，共合格 2 小时 6 分钟。</p>
    <div class="pj-numbers"><div><small>${dayNames[day]} · 中班示例</small><b>¥${Number(r.total).toFixed(2)}</b></div>
    <div><small>按在场 5 小时平均</small><b>${(Number(r.total) / 5).toFixed(2)} <small>元 / 小时</small></b></div></div>
    ${breakdown(r)}
    <details><summary>每一笔是怎么算的？</summary>${calculationSteps(rule, day, r, 300)}${payGuide(rule, day)}</details>
    <a class="pj-calc-link" href="#simulator?site=${site}&day=${day}">${glyph('calc')} 换成我的班次和时间试算 ${glyph('arrow')}</a>`
}

export function projectIntro(el, info, site, rule, legacy = false) {
  const calculator = `#simulator?site=${site}`
  const action = user.id
    ? '<p>你已登录工作账号。请退出后再以新人身份报名。</p>'
    : !info.available
      ? '<p class="pj-closed">目前暂停新报名，开放时间请向报名联系人确认。</p>'
      : legacy
        ? '<button type="button" class="primary" data-start>确认报名，查看培训视频 →</button>'
        : `<button type="button" class="primary" data-register>填写报名信息 ${glyph('arrow')}</button>`
  const intro = esc(info.intro)
  el.innerHTML = `<div class="recruit pj-page">
    <section class="pj-hero">
      <div class="pj-art" aria-hidden="true"></div>
      <div class="pj-hero-content">
        <div class="pj-label"><i></i>校企合作项目　/　学生招募</div>
        <h2>触觉数据采集员</h2>
        <p>戴上手套，跟着示范拿积木、折棋盘。手套记录你用了多大力，摄像头记录手怎么动，帮助机器人学习拿稳、放好物品。</p>
        <div class="pj-promises"><span>${glyph('card')}学校发薪到卡</span><span>${glyph('paper')}可提供实习证明</span></div>
      </div>
    </section>
    <aside class="sp-sheet pj-join">
      <h2>项目做到什么时候？</h2>
      ${periods(info)}
      <p class="pj-note">以上是项目周期。个人哪天来、上哪个班，要看确认后的排班。</p>
      <hr>
      <h3>怎样参加？</h3>
      <ol class="pj-steps">${(legacy
        ? ['观看培训视频，完成小测', '联系领班，确认现场实操安排', '通过实操后，申请合适的班次']
        : [
            '填写报名信息，登录后开始学习',
            '看视频、读手册，完成线上考试',
            '通过后申请入群，等候实操安排',
            '现场操作通过后，再申请班次',
          ]
      )
        .map((t) => `<li>${t}</li>`)
        .join('')}</ol>
      <div class="pj-actions">${action}<a class="btn" href="${calculator}" data-quick-calc>${glyph('calc')} 先算算工资</a></div>
      ${user.id ? '' : '<a class="pj-login" href="#login">已报名？登录继续学习</a>'}
    </aside>
    <section class="sp-sheet pj-about">
      <h2>谁在组织这个项目？</h2>
      <p>这是校外企业与校内团队共同开展的学生实践项目。现场领班分配任务，指导你使用设备。每次录制会检查动作是否完整、手套的受力记录是否清楚。想先核实项目，可以向校内发布报名通知的老师或负责人确认。</p>
      <div class="pj-notes"><div>${glyph('card')}<div><h3>工资怎么发？</h3><p>核对出勤和录制结果后，学校统一将工资发到你本人的银行卡。具体到账时间以学校通知为准。</p></div></div>
      <div>${glyph('paper')}<div><h3>能开实习证明吗？</h3><p>可以。实际参加后向现场负责人申请。有学校指定的模板或盖章要求，请提前确认。</p></div></div></div>
      <details><summary>现场怎样做？报名需要哪些信息？</summary>
        <p class="pj-copy">${intro}</p>
        <p>按要求签到、领取设备，按示范完成动作并检查上传情况。现场资料请勿拍摄或转发。</p>
        <p>${legacy ? '报名入口无需银行卡信息。' : '报名只需姓名、联系方式和自己设置的登录账号与密码。学校、可参与时间选填。'}请勿在报名资料中填写身份证号、银行卡号或短信验证码。</p>
      </details>
    </section>
    ${schedule(rule)}
    <section class="sp-sheet pj-sample" data-estimate></section>
    <section class="sp-sheet pj-advice"><h2>同样一班，怎样多拿一些？</h2>
    <ul><li><b>先把动作做对。</b> 双手留些距离，让镜头看清手背上的黑白方块。它们用来识别手的位置，被挡住可能要重录。再按示范用手指接触物品、完成每一步。</li>
    <li><b>确认上传成功。</b> 录制结束后检查记录是否传上去。手套没反应或上传卡住时，先停下来找领班，避免整批重录。</li>
    <li><b>课表允许时，再比较班次。</b> 整班有基础津贴，周末和节假日部分单价更高。可以用计算器比较相同工作量下的收入。</li></ul>
    <details><summary>一天上两段，能直接把两次试算相加吗？</summary>
      <p>同一天的上传时间和合格时间要分别合起来算一次。只要有整班，津贴就按当天确认的全部工作时间算，临时那段不会再单独发一份临时班工资。请在计算器里选择当天的多段安排。</p></details>
    <details><summary>临时有课或设备故障怎么办？</summary><p>尽早联系领班确认能否调班，别自己找人代班。提前离岗、设备故障等情况需要核对出勤和现场记录，不能直接套用整班示例。</p></details>
    </section>
    <p class="pj-disclaimer">试算仅帮助你了解工资构成。实际金额以排班、出勤和审核结果为准。报名或通过培训不保证有班次。</p>
  </div>`
  const mobileSteps = document.createElement('section')
  mobileSteps.className = 'sp-sheet pj-move-steps'
  mobileSteps.innerHTML = '<h2>怎样参加？</h2>'
  mobileSteps.append(el.querySelector('.pj-steps').cloneNode(true))
  el.querySelector('.pj-disclaimer').before(mobileSteps)
  const pane = el.querySelector('[data-estimate]')
  function show(day) {
    pane.innerHTML = sample(rule, info.examples, day, site)
    el.querySelector('[data-quick-calc]').href = calculator + '&day=' + day
  }
  show(0)
  pane.onclick = (e) => {
    const button = e.target.closest('[data-day]')
    if (!button) return
    const day = +button.dataset.day
    const expanded = pane.querySelector('details').open
    show(day)
    pane.querySelector('details').open = expanded
    pane.querySelectorAll('[data-day]')[day].focus({ preventScroll: true })
  }
  window.scrollTo(0, 0)
}
