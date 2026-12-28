import { projectIntro } from './project-intro.js'
import { api, esc, refresh, modal, user } from './ui.js'
import { backup, openLesson } from './lesson.js'

const stages = ['项目报名', '学习规范', '理论考核', '入群与实操']
const stamp = (v) => esc(v?.slice(0, 16).replace('T', ' '))
const header = (title, label, body) =>
  `<section class="rec-hero stack"><small>${esc(label)}</small><h2>${esc(title)}</h2><p>${esc(body)}</p></section>`
const alertBox = '<div class="rec-warning" role="alert" hidden></div>'

async function run(btn, action) {
  if (btn.disabled) return
  btn.disabled = true
  const note = (btn.closest('form') || btn.closest('.recruit')).querySelector('[role="alert"]')
  note.hidden = true
  try {
    await action()
  } catch (e) {
    note.textContent = e.message + (e.status === 409 && user.id ? ' 请刷新查看当前进度。' : '')
    note.hidden = false
    note.scrollIntoView({ block: 'center' })
  } finally {
    btn.disabled = false
  }
}

export function enrollment(el, info, site, progress, call, rule) {
  function paint(html) {
    el.innerHTML = `<div class="recruit stack">${progress(0, stages)}${html}</div>`
    window.scrollTo(0, 0)
  }
  function intro() {
    projectIntro(el, info, site, rule)
    const register = el.querySelector('[data-register]')
    if (register) register.onclick = form
  }
  function form() {
    paint(`<form class="stack panel">
      <header><h2>报名信息</h2><a href="#login">已有账号，去登录</a></header>
      <small>报名后会自动登录。请记好账号和密码，方便回来继续学习。</small>
      ${user.demo ? '<div class="rec-warning">仅供演示，请填写虚构资料，使用独立测试密码。</div>' : ''}
      <label>姓名<input name="name" required maxlength="40" autocomplete="name"></label>
      <label>联系方式<input name="contact" required maxlength="80" placeholder="用于领班联络，请勿重复报名"></label>
      <label>登录账号<input name="username" required minlength="2" maxlength="50" autocomplete="username" autocapitalize="none" spellcheck="false" placeholder="自定 2 至 50 位账号">
        <small>可用汉字、字母、数字、点、下划线或短横线。</small></label>
      <label>登录密码<input type="password" name="password" required minlength="8" maxlength="128" autocomplete="new-password" placeholder="至少 8 位"></label>
      <div class="grid"><label>学校（选填）<input name="school" maxlength="80"></label><label>可参与时间（选填）<input name="availability" maxlength="160"></label></div>
      <small>资料用于报名和联络。请勿填写银行卡号、身份证号或短信验证码。有问题请联系发布报名信息的负责人。</small>
      ${alertBox}
      <button class="primary" data-apply-submit>注册并提交报名</button>
      <button type="button" data-back>返回项目介绍</button>
    </form>`)
    el.querySelector('[data-back]').onclick = intro
    const form = el.querySelector('form')
    form.onsubmit = (e) => {
      e.preventDefault()
      run(form.querySelector('[data-apply-submit]'), async () => {
        const data = Object.fromEntries(new FormData(form))
        if (!/^[A-Za-z0-9\u4e00-\u9fff._-]{2,50}$/.test(data.username.trim()))
          throw Error('请使用 2 至 50 位汉字、字母、数字、点、下划线或短横线作为账号。')
        if (![data.name, data.contact, data.password].every((s) => s.trim()))
          throw Error('请填写姓名、联系方式和密码。')
        const { token } = await call('/register', data)
        if (!form.isConnected) return
        localStorage.token = token
        refresh()
      })
    }
  }
  intro()
}

// Exam snapshots store the displayed number separately from the stable video ID.
const displayNumber = (q) => esc(String(q.chapter).padStart(2, '0'))

function report(attempt) {
  const coreMissed = attempt.critical_required && attempt.wrong.some((q) => q.critical)
  return `<div class="rec-score"><b>${esc(attempt.score)} 分</b>
    <span>${attempt.passed ? '已通过' : '未通过'}</span><small>${stamp(attempt.stamp)} · ${esc(attempt.version)}</small></div>
    ${coreMissed ? '<p class="rec-warning">本卷有核心题答错，即使达到分数线也需重考。</p>' : ''}
    ${attempt.wrong
      .map(
        (q, i) => `<div class="rowitem">
      <small>错题 ${i + 1}　·　${q.clip_id ? '视频 ' + displayNumber(q) : '手册第 ' + esc(q.chapter) + ' 章'}　${esc(q.category)}${q.critical ? ' · 核心题' : ''}</small>
      <h3>${esc(q.title)}</h3>
      <small>你的选择　${esc(q.selected.join('、'))}</small>
      <p class="rec-answer">正确答案　${esc(q.answer.join('、'))}</p>
      <p>${esc(q.analysis)}</p>
      ${q.clip_id ? `<button type="button" class="clip-revisit" data-revisit="${esc(q.clip_id)}">回看视频 ${displayNumber(q)} →</button>` : ''}
    </div>`,
      )
      .join('')}`
}

function historyPanel(exams) {
  return exams.length
    ? `<details class="panel">
    <summary>往次成绩与解析 · ${exams.length} 次</summary>
    ${exams.map((x) => `<details class="rowitem"><summary>${stamp(x.stamp)}　${x.score} 分 · ${x.passed ? '已通过' : '未通过'}</summary>${report(x)}</details>`).join('')}
  </details>`
    : ''
}

function rule(state) {
  return `共 ${state.count} 题，满分 100 分，${state.threshold} 分及以上${state.critical_required ? '且核心题全对' : ''}通过。未通过可复习后再考。`
}

function examForm(exam, state) {
  return `<form class="stack" data-exam-form>
    <section class="rec-counter panel">
      <header><b>理论考核</b><span role="status"></span></header>
      <div class="bar"><i></i></div>
    </section>
    <small>试卷版本 ${esc(exam.version)} · ${rule(state)} 多选题需选全正确选项。</small>
    ${exam.questions
      .map(
        (q, i) => `<fieldset class="rec-question" data-qid="${esc(q.id)}">
      <legend>${i + 1} / ${exam.questions.length}　${esc(q.type)}${q.critical && state.critical_required ? ' · 核心题' : ''}</legend>
      <h3>${esc(q.title)}</h3>
      ${q.options.map((v) => `<label><input type="${q.type === '多选' ? 'checkbox' : 'radio'}" name="${esc(q.id)}" value="${esc(v)}">${esc(v)}</label>`).join('')}
    </fieldset>`,
      )
      .join('')}
    ${alertBox}
    <button class="primary" data-submit>提交试卷</button>
    <button type="button" data-review>返回资料复习</button>
  </form>`
}

function wireExam(form, exam, onResult) {
  const key = 'onboarding-' + user.id + '-' + exam.id
  const fields = [...form.querySelectorAll('fieldset')]
  const inputs = [...form.querySelectorAll('input')]
  function update() {
    const done = fields.filter((f) => f.querySelector(':checked')).length
    form.querySelector('[role="status"]').textContent = `已答 ${done} / ${fields.length} 题`
    form.querySelector('.bar i').style.width = (done / fields.length) * 100 + '%'
  }
  // Session-only draft stores option positions. The server owns the paper and result.
  let selected = []
  try {
    selected = JSON.parse(sessionStorage.getItem(key) || '[]')
  } catch {
    sessionStorage.removeItem(key)
  }
  if (Array.isArray(selected)) inputs.forEach((input, i) => (input.checked = !!selected[i]))
  update()
  form.onchange = () => {
    update()
    sessionStorage.setItem(key, JSON.stringify(inputs.map((input) => input.checked)))
  }
  form.onsubmit = (e) => {
    e.preventDefault()
    const blank = fields.find((f) => !f.querySelector(':checked'))
    if (blank) {
      blank.scrollIntoView({ block: 'center' })
      blank.querySelector('input').focus({ preventScroll: true })
      const note = form.querySelector('[role="status"]')
      note.textContent = `第 ${fields.indexOf(blank) + 1} 题还没答`
      return
    }
    const data = new FormData(form)
    const answers = Object.fromEntries(exam.questions.map((q) => [q.id, data.getAll(String(q.id))]))
    run(form.querySelector('[data-submit]'), async () => {
      form.inert = true
      try {
        const result = await api('/recruit/exams/' + exam.id, answers)
        sessionStorage.removeItem(key)
        if (form.isConnected) onResult(result)
      } finally {
        form.inert = false
      }
    })
  }
}

function materials(s) {
  const link = (url, key, text) =>
    `<a class="btn" href="${esc(url)}" data-${key} target="_blank" rel="noopener noreferrer">${text} ↗</a>`
  return `<section class="stack panel">
    <header><h2>培训资料</h2><span class="badge">${esc(s.version)}</span></header>
    <p>先阅读操作规范，再对照视频练习。重点看静态标定、定位码和镜头里双手的间距。</p>
    ${s.document ? link(s.document, 'doc', '打开飞书培训文档') : ''}
    ${s.video ? link(s.video, 'video', '打开培训视频') : ''}
    ${!(s.document && s.video) ? '<div class="rec-warning">资料暂不齐全，请联系报名负责人补充链接。</div>' : ''}
    <small>从外部页面返回这里答题。打开资料只记录访问，学习完成由你确认。打不开请联系发布报名信息的负责人。</small>
  </section>`
}

function contact(s) {
  const done = s.status === '正式采集'
  const next = done
    ? '现场实操已通过，具体班次请等领班确认。'
    : s.status === '待实操'
      ? '已进入现场实操审核，请等领班确认到场时间与地点。'
      : '请加入项目群，等领班安排现场实操。实际排班由领班根据项目需要确定。'
  return `<section data-contact class="panel stack">
    <header><h2>项目微信群</h2><span class="badge">${s.joined ? '领班已确认入群' : '入群待核实'}</span></header>
    <p>${next}</p>
    ${
      s.qr
        ? `<img class="rec-qr" alt="项目微信群入群二维码" src="${esc(s.qr)}">
      <div class="rec-center${s.qr_status === '即将到期' ? ' rec-warning' : ''}">${esc(s.qr_status)} · ${esc(s.expires)} 00:00（北京时间）失效</div>
      <div class="rec-actions"><button data-enlarge>查看大图</button><a class="btn" href="${esc(s.qr)}" download="项目微信群.${s.qr.startsWith('data:image/jpeg') ? 'jpg' : 'png'}">保存二维码</a></div>
      <small>在微信里长按图片识别，或先保存，再用微信「扫一扫」从相册打开。实际入群后请联系领班核实，查看或保存图片不会改变入群状态。</small>`
        : `<div class="rec-warning">${s.qr_status === '已过期' ? '群码已过期' : '暂无可用群码'}。请通过下方方式联系领班索取最新群码。</div>`
    }
    ${
      s.contact
        ? `<label>备用联络方式<textarea rows="2" readonly>${esc(s.contact)}</textarea></label>
      <button data-copy>复制联系方式</button>`
        : '<small>扫码失败或未看到图片，请联系报名负责人。</small>'
    }
    <button data-update>刷新入群信息</button>
    ${done ? '<a class="btn primary" href="#home">回到采集员首页</a>' : ''}
  </section>`
}

function wireContact(el, s, copy) {
  const box = el.querySelector('[data-contact]')
  if (!box) return
  box.querySelector('[data-update]').onclick = refresh
  if (s.contact)
    box.querySelector('[data-copy]').onclick = () => copy(s.contact, box.querySelector('textarea'))
  if (!s.qr) return
  box.querySelector('[data-enlarge]').onclick = () =>
    modal('项目微信群', `<img class="rec-full" alt="项目微信群入群二维码大图" src="${esc(s.qr)}">`)
  // Revalidate on return from another app and remove the image at expiry, even offline.
  const expires = performance.now() + s.remaining_seconds * 1000
  const cleanup = new AbortController()
  const { signal } = cleanup
  let timer
  function stop() {
    clearTimeout(timer)
    cleanup.abort()
  }
  function expire() {
    if (!box.isConnected) return stop()
    const wait = expires - performance.now()
    if (wait > 0) timer = setTimeout(expire, Math.min(wait, 2147483647))
    else {
      stop()
      document.querySelector('.rec-full')?.closest('dialog').close()
      box.outerHTML = contact({ ...s, qr: '', qr_status: '已过期' })
      wireContact(el, { ...s, qr: '' }, copy)
    }
  }
  function recheck() {
    if (document.hidden) return
    stop()
    if (box.isConnected) refresh()
  }
  for (const event of ['hashchange', 'reloadpage']) window.addEventListener(event, stop, { signal })
  el.querySelector('[data-review]').addEventListener('click', stop, { signal })
  document.addEventListener('visibilitychange', recheck, { signal })
  expire()
}

export async function study(el, progress, copy) {
  let state = await api('/recruit/state')
  const q = (selector) => el.querySelector(selector)
  let course
  function show(index, html) {
    course?.close()
    course = null
    el.innerHTML = `<div class="recruit stack">${progress(index, stages)}${html}${index === 2 && state.pending_exam ? '' : '<a class="rec-center" href="#simulator">了解班次与工资计算方法 →</a>'}</div>`
    for (const btn of el.querySelectorAll('[data-revisit]')) {
      if (!state.internal_lesson) btn.remove()
      else btn.onclick = () => lessons(btn.dataset.revisit)
    }
    if (el.isConnected) window.scrollTo(0, 0)
  }
  function quiz(exam) {
    state.pending_exam = exam
    show(2, examForm(exam, { ...state, ...exam, count: exam.questions.length }))
    wireExam(q('form'), exam, (result) => {
      state = result
      render()
    })
    q('[data-review]').onclick = lessons
  }
  async function lessons(clip) {
    const s = state
    const internal = s.internal_lesson
    show(
      1,
      `${internal ? '<div data-lesson class="stack"><p class="panel">正在读取培训资料…</p></div>' : materials(s)}
      <section class="panel stack" data-assessment>
        <h2>理论考核</h2>
        ${
          s.passed && !s.needs_retraining
            ? '<button data-return>返回成绩与项目群</button>'
            : s.pending_exam
              ? `${alertBox}<button class="primary" data-resume>继续作答</button>`
              : `<p>${rule(s)}</p>
          <form class="stack">
            <label class="rec-check"><input type="checkbox" name="watched" required>我已完整观看视频并读完要点</label>
            ${alertBox}
            <button class="primary" data-exam ${!internal && !(s.document && s.video) ? 'disabled' : ''}>${s.exams.length ? '重新考试' : '开始考试'}</button>
          </form>`
        }
        ${internal && !(s.passed && !s.needs_retraining) ? '<small>理论考核通过后可查看项目群码。入群后，请等领班安排现场实操与班次。</small>' : ''}
      </section>
      ${historyPanel(s.exams)}`,
    )
    if (q('[data-return]')) q('[data-return]').onclick = refresh
    if (internal) {
      const box = q('[data-lesson]')
      const button = q('[data-exam], [data-resume]')
      if (button) button.disabled = true
      try {
        const mounted = await openLesson(box, typeof clip === 'string' ? clip : undefined)
        if (!box.isConnected) return
        course = mounted
        if (button) button.disabled = false
      } catch (err) {
        box.innerHTML = `<div class="rec-warning stack">${esc(err.message)}${backup(s, '去飞书看视频')}<button data-retry-lesson>重新读取培训资料</button></div>`
        box.querySelector('button').onclick = lessons
        return
      }
    }
    if (q('[data-resume]'))
      q('[data-resume]').onclick = (e) => {
        const btn = e.currentTarget
        run(btn, async () => {
          await course?.beforeExam(false)
          if (btn.isConnected) quiz(s.pending_exam)
        })
      }
    if (q('form'))
      q('form').onsubmit = (e) => {
        e.preventDefault()
        const btn = q('[data-exam]')
        run(btn, async () => {
          const watched = q('[name=watched]').checked
          await course?.beforeExam(watched)
          if (!btn.isConnected) return
          const exam = await api('/recruit/exams', { watched })
          if (btn.isConnected) quiz(exam)
        })
      }
  }
  function render() {
    const s = state
    const latest = s.exams.find((exam) => exam.id === s.current_exam_id)
    if (s.pending_exam) return quiz(s.pending_exam)
    const passed = s.passed && !s.needs_retraining
    if (passed || (latest && !latest.passed && s.visited)) {
      show(
        passed ? 3 : 2,
        `<section class="panel stack" data-result>
        <header><h2>${passed ? '线上考核已通过' : '请复习后重考'}</h2><span class="badge">${esc(s.name)}</span></header>
        ${latest ? report(latest) : ''}
        ${passed ? '' : `<small>${rule(s)} 遇到疑问请联系领班。</small>`}
        <button class="${passed ? '' : 'primary'}" data-review>${passed ? '复习操作规范' : '复习资料并重考 →'}</button>
      </section>
      ${passed ? contact(s) : ''}
      ${historyPanel(s.exams.slice(1))}`,
      )
      q('[data-review]').onclick = lessons
      wireContact(el, s, copy)
      return
    }
    if (s.visited && !s.needs_retraining) return lessons()
    show(
      1,
      `${header(
        s.needs_retraining ? '培训规则已更新' : '报名成功，开始学习',
        s.name + '  /  ' + s.version,
        s.needs_retraining
          ? '请学习新版资料并重新参加考核。原有成绩可在下方查看。'
          : '先熟悉设备与操作，再完成理论考核。通过后可查看项目群入口，等领班安排现场实操。',
      )}
      <section class="panel stack">
        <h2>学习前请留意</h2>
        <p>留意设备穿戴、标定动作、二维码在镜头里的位置，以及接触物品时如何用指腹发力。</p>
        <small>${rule(s)}</small>
        ${alertBox}<button class="primary" data-visit>进入培训资料 →</button>
        ${s.feishu ? '<small>视频在飞书打开，看完后回到这里答题。</small>' : backup(s, '播放不畅？打开飞书备用视频')}
        <small>使用报名账号可随时回来。遇到问题，请联系发布报名信息的负责人。</small>
      </section>${historyPanel(s.exams)}`,
    )
    q('[data-visit]').onclick = (e) => {
      const btn = e.currentTarget
      run(btn, async () => {
        state = await api('/recruit/visit', {})
        if (btn.isConnected) lessons()
      })
    }
  }
  render()
}
