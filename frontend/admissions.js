import { api, can, esc, modal, refresh, toast, user } from './ui.js'
import { manageLesson } from './lesson.js'

const when = (v) => esc(v?.slice(0, 16).replace('T', ' ') || '—')
const updated = (at, name) => (at ? `${when(at)} · ${esc(name)} 更新` : '尚未更新')
const tag = (text) => `<span class="badge">${esc(text)}</span>`
const stages = ['已报名', '学习中', '待考试', '未通过', '已通过', '待实操', '正式采集']
const filters = {
  ...Object.fromEntries(stages.map((s) => [s, (r) => r.status === s])),
  已访问资料: (r) => r.visited,
  未参加考试: (r) => !r.exam_count,
  线上已通过: (r) => r.passed,
  需重新培训: (r) => r.needs_retraining,
  入群待核实: (r) => r.passed && !r.joined,
  已确认入群: (r) => r.joined,
}
const progressFilters = {
  已开始观看: (r) => r.progress?.started,
  视频达标: (r) => r.progress?.completed,
  已读规范: (r) => r.progress?.read,
}

function validity(s) {
  const time = s.remaining_seconds
  const remaining =
    time > 0
      ? time > 86400
        ? `剩余 ${Math.floor(time / 86400)} 天 ${Math.floor(time / 3600) % 24} 小时`
        : `剩余 ${Math.floor(time / 3600)} 小时 ${Math.floor(time / 60) % 60} 分钟`
      : '请更新群码或核对备用联系方式'
  return `<div class="${s.qr_status === '正常' ? 'field-note' : 'rec-warning'}">
    <b>微信群码${esc(s.qr_status)}</b>　${remaining}
    ${s.expires ? `<br>${esc(s.expires)} 00:00（北京时间）失效` : ''}
  </div>`
}

function verify(row, action, checks, saved) {
  const practical = action === '实操通过'
  const help = practical
    ? '请根据现场实操逐项核验。提交后此账号将开通为正式采集员，班次另行安排。'
    : action === '确认入群'
      ? '请先在真实项目群内核实本人。此操作只登记入群状态。'
      : '将此人标为待实操，请另行联系本人确认时间与地点。系统不会发送通知或自动排班。'
  const box = modal(
    action,
    `<form class="stack recruit">
    <b>${esc(row.name)} · ${esc(row.username)}</b>
    <p>${help}</p>
    ${practical ? checks.map((item) => `<label class="rec-check"><input type="checkbox" name="checks" value="${esc(item)}" required>${esc(item)}</label>`).join('') : ''}
    <div role="alert" class="rec-warning" hidden></div>
    <button class="primary" data-confirm>${practical ? '实操通过并开通账号' : action}</button>
  </form>`,
  )
  const form = box.querySelector('form')
  form.onsubmit = async (e) => {
    e.preventDefault()
    const btn = form.querySelector('button')
    if (btn.disabled) return
    btn.disabled = true
    try {
      const data = { action }
      if (practical) data.checks = new FormData(form).getAll('checks')
      await api('/recruit/roster/' + row.id, data)
      box.close()
      toast('已保存 · ' + action)
      await saved()
    } catch (err) {
      const note = form.querySelector('[role=alert]')
      note.hidden = false
      note.textContent = err.message
    } finally {
      btn.disabled = false
    }
  }
}

function actions(r) {
  if (user.readOnly || !r.passed || r.needs_retraining) return ''
  const btn = (action) => `<button data-action="${action}">${action}</button>`
  return `<div class="toolbar">
    ${!r.joined ? btn('确认入群') : ''}
    ${r.status === '已通过' ? btn('安排实操') : ''}
    ${r.status === '待实操' ? (can('manage') ? btn('实操通过') : '<small>请最高管理员核验现场实操并开通账号。</small>') : ''}
  </div>`
}

function candidate(r, i) {
  const p = r.progress
  return `<div class="rec-candidate" data-candidate="${i}">
    <div><b>${esc(r.name)}</b><small>${esc(r.username)}</small>
      ${p ? `<small class="lesson-line">${r.feishu ? (p.started ? `原站已看 ${esc(p.coverage)}%` : '飞书观看') : p.started ? `已看 ${esc(p.coverage)}%${p.completed ? ' · 达标' : ''}` : '视频未开始'}<br>要点${p.read ? '已读' : '未确认'}</small>` : ''}</div>
    <div>${tag(r.status)}${r.needs_retraining ? tag('需重训') : ''}<small>${r.joined ? '已确认入群' : r.passed ? '入群待核实' : '暂无入群资格'}</small></div>
    <div><b>${r.score == null ? '尚未交卷' : esc(r.score) + ' 分'}</b>　${esc(r.version)}
      <small>${r.stamp ? when(r.stamp) : '报名于 ' + when(r.created)}</small></div>
    <details>
      <summary>报名详情</summary>
      <p>联系方式　${esc(r.contact)}<br>学校　${esc(r.school || '未填')}<br>可参与时间　${esc(r.availability || '未填')}</p>
      <small>报名　${when(r.created)}<br>访问资料　${when(r.visited)}<br>提交试卷　${r.exam_count} 次</small>
      ${r.feishu && p ? `<small>确认阅读　${when(p.read_at)}</small>` : p ? `<small>上次观看　${when(p.last_watched_at)}<br>视频达标　${when(p.completed_at)}<br>确认阅读　${when(p.read_at)}</small>` : ''}
    </details>
    ${actions(r)}
  </div>`
}

async function roster(el, s) {
  const choices = s.feishu ? { ...filters, 已确认阅读: progressFilters.已读规范 } : s.internal_lesson ? { ...filters, ...progressFilters } : filters
  let rows = await api('/recruit/roster')
  el.innerHTML = `<section class="panel stack">
    <header><h2>新人进度</h2><button data-reload>刷新名单</button></header>
    <div class="rec-counts"></div>
    <div class="rec-filters">
      <input type="search" data-search placeholder="姓名、账号、联系方式或学校" aria-label="搜索报名人员">
      <select data-filter aria-label="筛选培训状态"><option value="">全部状态</option>
        ${Object.keys(choices)
          .map((name) => `<option>${name}</option>`)
          .join('')}
      </select>
    </div>
    <small role="status"></small>
    <div data-roster></div>
    ${s.feishu ? '<small>飞书不回传观看比例。原站进度仅供参考，阅读由学员确认。</small>' : s.internal_lesson ? '<small>仅显示当前版本的学习进度。观看比例按实际播放过的片段计算，仅供参考。确认已读由学员自行勾选。</small>' : ''}
    <small>学习中表示已访问资料。待考试表示已领取试卷，成绩按最近一次交卷显示。入群需人工核实，实操通过后由最高管理员开通正式资格。</small>
  </section>`
  const list = el.querySelector('[data-roster]')
  const input = el.querySelector('[data-search]')
  const filter = el.querySelector('[data-filter]')
  const counts = el.querySelector('.rec-counts')
  function render() {
    const q = input.value.trim().toLowerCase()
    const hits = rows.filter(
      (r) =>
        (!filter.value || choices[filter.value](r)) &&
        [r.name, r.username, r.contact, r.school].join(' ').toLowerCase().includes(q),
    )
    counts.innerHTML = ['已报名', '未通过', '线上已通过', '待实操']
      .map(
        (key) =>
          `<button data-status="${key}" aria-pressed="${filter.value === key}">
        ${key === '已报名' ? '未学习' : key}<strong>${rows.filter(filters[key]).length}</strong></button>`,
      )
      .join('')
    el.querySelector('[role=status]').textContent =
      `显示 ${hits.length} 人 · 报名共 ${rows.length} 人`
    list.innerHTML =
      hits.map(candidate).join('') || '<p class="field-note">当前没有匹配的新人。</p>'
    list.onclick = (event) => {
      const btn = event.target.closest('[data-action]')
      if (!btn) return
      const row = hits[btn.closest('[data-candidate]').dataset.candidate]
      verify(row, btn.dataset.action, s.checks, reload)
    }
  }
  async function reload() {
    rows = await api('/recruit/roster')
    render()
  }
  el.querySelector('[data-reload]').onclick = reload
  input.oninput = filter.onchange = render
  counts.onclick = (event) => {
    const btn = event.target.closest('[data-status]')
    if (!btn) return
    filter.value = btn.dataset.status === filter.value ? '' : btn.dataset.status
    render()
  }
  render()
}

function settings(s) {
  const locked = !can('manage') ? 'disabled' : ''
  const check = (field) => (s[field] ? 'checked' : '')
  const url = (field, title) =>
    `<label>${title}<input type="url" name="${field}" maxlength="2048" placeholder="https://" value="${esc(s[field])}"></label>`
  return `<form class="stack">
    <section class="panel stack">
      <header><h2>报名和培训资料</h2>${tag(s.enabled ? '开放报名' : '暂停新报名')}</header>
      <label class="rec-check"><input type="checkbox" name="enabled" ${check('enabled')} ${locked}>开放新报名</label>
      <small>暂停报名后，已有账号仍可登录学习。报名开关及考核规则由最高管理员维护。</small>
      <label>项目介绍（报名前可见）<textarea name="intro" maxlength="800" required>${esc(s.intro)}</textarea></label>
      <small>任何人打开报名页都能看到这段文字。请勿填写学校或企业全名、个人姓名、联系方式、群码和内部链接。</small>
      <div class="grid">
        <label>第一期开始日<input type="date" name="phase1_start" required value="${esc(s.phase1_start)}"></label>
        <label>第一期截止日<input type="date" name="phase1_end" required value="${esc(s.phase1_end)}"></label>
        <label>第二期截止日<input type="date" name="phase2_end" required value="${esc(s.phase2_end)}"></label>
      </div>
      <small>项目日期只在报名页展示。到期后如需暂停报名，请由最高管理员关闭「开放新报名」。</small>
      <label>培训版本<input name="version" required maxlength="40" value="${esc(s.version)}"></label>
      ${s.internal_lesson
        ? s.feishu ? '<small>在「站内课程」可更换飞书链接。更改培训版本号会重新记录阅读进度，已通过成绩保留。</small>' : '<small>更换培训版本号后，学员会从头记录新版本的观看和阅读进度。原有考核通过记录保留。视频和操作规范可在「站内课程」中修改。</small>'
        : `${url('document', '飞书培训文档链接')}
          ${url('video', '培训视频链接')}
          <small>请使用 HTTPS 链接，勿在链接中包含密码。开放报名前请核对新人能否访问。</small>`}
      <small>${updated(s.updated_at, s.updated_by)}</small>
    </section>
    <section class="panel stack">
      <h2>微信群二维码</h2>
      ${validity(s)}
      <div class="rec-upload">
        <div class="stack">
          <label>上传或替换群码<input type="file" name="image" accept="image/png,image/jpeg"></label>
          <small>PNG 或 JPG，最大 1 MB，边长 120 至 4096 像素。换图后请对照原图重新填写日期。</small>
          <label>失效日期（当日零点起隐藏）<input type="date" name="expires" value="${esc(s.expires)}"></label>
          <small>按北京时间。请按图片标注或群管理人确认的日期填写，切勿按上传时间推算。</small>
          <label class="rec-check"><input type="checkbox" name="remove">移除群码，仅保留备用联系方式</label>
        </div>
        <img class="rec-qr" alt="群码预览" ${s.qr ? `src="${esc(s.qr)}"` : 'hidden'}>
      </div>
      <small>${updated(s.qr_updated_at, s.qr_updated_by)}</small>
      <label>备用联系方式<textarea name="contact" maxlength="300" placeholder="请填写领班的工作联系方式">${esc(s.contact)}</textarea></label>
      <small>仅向获得入群资格的新人展示。群码失效前 24 小时会在这里提醒，失效后新人端只保留备用联系方式。</small>
    </section>
    <section class="panel stack">
      <header><h2>理论考核</h2>${tag('题库 ' + s.bank_size + ' 题')}</header>
      <div class="grid">
        <label>每次抽题数<input type="number" min="8" max="${s.bank_size}" name="count" required value="${s.count}" ${locked}></label>
        <label>通过分数<input type="number" min="1" max="100" name="threshold" required value="${s.threshold}" ${locked}></label>
      </div>
      <label class="rec-check"><input type="checkbox" name="critical_required" ${check('critical_required')} ${locked}>要求核心题全部答对</label>
      <small>每次覆盖上岗流程、静态及动态标定、定位码、交集、指腹与用力、任务规范和设备异常。一般文案更新会保留通过记录。</small>
      ${can('manage') && s.onboarding ? '<label class="rec-check"><input type="checkbox" name="retrain">重大规则有变更，要求重新培训（须同时修改版本号）</label>' : ''}
      ${!s.onboarding ? '<div class="rec-warning">首次保存会切换到账号报名。旧访客小测将停用，无法在此页切回。</div>' : ''}
      <div class="rec-warning" role="alert" hidden></div>
      ${user.readOnly ? '<small>当前账号只读。</small>' : '<button type="submit" class="primary" data-save>保存培训设置</button>'}
    </section>
  </form>`
}

function wireSettings(panel, s, imageData, saved) {
  const form = panel.querySelector('form')
  if (user.readOnly) {
    for (const input of form.elements) input.disabled = true
    return
  }
  const fields = form.elements
  const img = form.querySelector('img')
  const button = form.querySelector('[data-save]')
  let image = s.qr
  function preview() {
    img.hidden = !image || fields.remove.checked
    if (!img.hidden) img.src = image
    fields.expires.required = !img.hidden
    fields.expires.disabled = img.hidden
  }
  preview()
  fields.remove.onchange = preview
  fields.image.onchange = async () => {
    button.disabled = fields.image.disabled = true
    try {
      image = (await imageData(fields.image.files[0])) || s.qr
      fields.remove.checked = false
      fields.expires.value = fields.image.files.length ? '' : s.expires || ''
      preview()
    } catch (err) {
      fields.image.value = ''
      image = s.qr
      fields.expires.value = s.expires || ''
      preview()
      toast(err.message)
    } finally {
      button.disabled = fields.image.disabled = false
    }
  }
  form.onsubmit = async (e) => {
    e.preventDefault()
    if (button.disabled) return
    const qr = fields.remove.checked ? '' : image
    const payload = {
      enabled: fields.enabled.checked,
      intro: fields.intro.value,
      phase1_start: fields.phase1_start.value,
      phase1_end: fields.phase1_end.value,
      phase2_end: fields.phase2_end.value,
      version: fields.version.value,
      video: fields.video?.value,
      document: fields.document?.value,
      contact: fields.contact.value,
      qr,
      expires: qr ? fields.expires.value : null,
      threshold: Number(fields.threshold.value),
      count: Number(fields.count.value),
      critical_required: fields.critical_required.checked,
      retrain: !!fields.retrain?.checked,
      revision: s.revision,
    }
    if (!s.onboarding && !confirm('切换后旧访客小测将停用，无法在本页切回。确认启用账号报名？'))
      return
    if (
      payload.retrain &&
      !confirm('确认要求重新培训？原有成绩和正式资格保留，入群码需重新通过考试后查看。')
    )
      return
    const note = form.querySelector('[role=alert]')
    note.hidden = true
    form.inert = button.disabled = true
    try {
      const updated = await api('/recruit/onboarding', payload)
      if (form.isConnected) {
        toast('培训设置已保存')
        await saved(updated)
      }
    } catch (err) {
      note.textContent = err.message
      note.hidden = false
    } finally {
      form.inert = button.disabled = false
    }
  }
}

export async function admissions(el, s, link, imageData, copy, config = false) {
  if (!s.onboarding && !can('manage')) {
    el.innerHTML = '<p class="panel">本站尚未切换到新版报名与培训，请联系最高管理员配置。</p>'
    return
  }
  el.innerHTML = `<div class="stack recruit rec-management">
    <section class="panel stack">
      <header><h2>新人入项 · ${esc(s.version)}</h2>${tag(s.enabled ? '开放报名' : '暂停新报名')}</header>
      ${s.onboarding ? validity(s) : '<button data-cancel>返回原报名设置</button>'}
      <details>
        <summary>报名链接与入口二维码</summary>
        <div class="rec-share">
          <img alt="报名页面二维码" width="118" src="/api/v1/qr?text=${encodeURIComponent(link)}">
          <div class="stack">
            <label>报名入口<input readonly value="${esc(link)}"></label>
            <div class="toolbar"><button data-share>复制报名链接</button><a class="btn" href="${esc(link)}" target="_blank" rel="noopener">预览 ↗</a></div>
            ${
              ['127.0.0.1', 'localhost', '[::1]'].includes(location.hostname)
                ? '<small>此地址仅供本机验收，手机无法通过扫码访问。</small>'
                : ''
            }
          </div>
        </div>
      </details>
      ${user.readOnly ? '<small>当前账号只读，所有修改操作均已停用。</small>' : ''}
    </section>
    ${s.onboarding ? `<div class="rec-switch"><button data-list>报名名单</button>
      ${s.internal_lesson ? '<button data-course>站内课程</button>' : ''}
      <button data-config>${s.internal_lesson ? '设置与群码' : '培训与群码'}</button></div>` : ''}
    <div class="stack" data-people></div>
    <div class="stack lesson-admin" data-course-panel hidden></div>
    <div class="stack" data-settings>${settings(s)}</div>
  </div>`
  const q = (selector) => el.querySelector(selector)
  q('[data-share]').onclick = () => copy(link, q('.rec-share input'))
  const training = q('[data-settings]')
  const people = q('[data-people]')
  wireSettings(training, s, imageData, (updated) =>
    admissions(el, updated, link, imageData, copy, true),
  )
  if (!s.onboarding) {
    q('[data-cancel]').onclick = refresh
    return
  }
  const course = q('[data-course-panel]')
  async function switchTab(tab) {
    training.hidden = tab !== 'config'
    people.hidden = tab !== 'list'
    course.hidden = tab !== 'course'
    if (course.hidden) course.querySelector('video')?.pause()
    for (const key of ['list','course','config'])
      q(`[data-${key}]`)?.setAttribute('aria-pressed',String(tab === key))
    if (!course.hidden && !course.childElementCount) return manageLesson(course)
    if (people.hidden || people.childElementCount) return
    try {
      await roster(people, s)
    } catch (err) {
      people.textContent = err.message + '，请重新点击报名名单。'
    }
  }
  q('[data-list]').onclick = () => switchTab('list')
  if (q('[data-course]')) q('[data-course]').onclick = () => switchTab('course')
  q('[data-config]').onclick = () => switchTab('config')
  await switchTab(config ? 'config' : 'list')
}
