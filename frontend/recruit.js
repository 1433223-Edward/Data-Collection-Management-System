import { api, esc, toast, user, today } from './ui.js'

const steps = ['了解项目', '观看培训', '入组小测', '联系领班']
const progress = (active) =>
  `<ol class="rec-progress">${steps
    .map(
      (name, i) =>
        `<li ${active === i ? 'aria-current="step"' : ''} class="${i < active ? 'done' : ''}"><b>${i < active ? '✓' : i + 1}</b>${name}</li>`,
    )
    .join('')}</ol>`

function example(rows, selected) {
  const row = rows[selected]
  return `<header><h2>一班能拿多少？</h2>
    <div class="rec-switch">${['工作日', '周末及节假日'].map((label, i) => `<button data-example="${i}" aria-pressed="${i === selected}">${label}</button>`).join('')}</div></header>
    <small>以中班到场 5 小时、上传 3 小时、严格有效率 70% 为例，触觉补偿差额为零。</small>
    <div class="rec-numbers">
      <div><small>预计平均时薪</small><strong>¥${(Number(row.total) / 5).toFixed(2)}</strong><small> 元 / 小时</small></div>
      <div><small>本班试算</small><strong>¥${esc(row.total)}</strong></div>
    </div>
    <div class="rec-parts">${[
      ['整班津贴', row.base],
      ['上传奖励', row.bonus],
      ['有效绩效', row.performance],
    ]
      .map(([label, value]) => `<div>${label}<b>¥${esc(value)}</b></div>`)
      .join('')}</div>
    <small>平均时薪按试算总额除以到场时长计算。纯临时班按计薪有效时长计算，最终金额以实际班型和审核结果为准。</small>`
}

async function copy(value, field) {
  try {
    await navigator.clipboard.writeText(value)
    toast('已复制')
  } catch {
    field.focus()
    field.select()
    toast('请长按已选中的文字复制')
  }
}

export async function publicApply(el) {
  const site = Number(new URLSearchParams(location.hash.split('?')[1]).get('site')) || 1
  const call = (path, data) => api('/recruit' + path + '?site_id=' + site, data)
  const info = await call('')
  const key = 'recruit-video-' + site
  const q = (s) => el.querySelector(s)
  function show(index, html) {
    el.innerHTML = `<div class="stack recruit">${progress(index)}${html}
      ${index ? '<button class="rec-back" data-back>返回项目介绍</button>' : ''}</div>`
    if (index)
      q('[data-back]').onclick = () => {
        sessionStorage.removeItem(key)
        intro()
      }
    window.scrollTo(0, 0)
  }
  async function submit(button, path, data, render) {
    button.disabled = true
    try {
      const result = await call(path, data)
      if (button.isConnected) render(result)
    } catch (e) {
      if (e.status === 409) sessionStorage.removeItem(key)
      toast(e.message)
    } finally {
      button.disabled = false
    }
  }
  function intro() {
    show(
      0,
      `<section class="rec-hero stack"><small>现场采集 · 自主选班</small><h2>触觉数据采集员招募</h2><p>${esc(info.intro)}</p></section>
      <section class="panel stack"><div class="stack" data-estimate></div>
        <a class="btn" href="#simulator?site=${site}">换个班次，试算我的收入 →</a>
      </section>
      <div class="panel stack"><h2>怎么加入？</h2>
        <p>看完培训视频，完成简单小测，再联系现场领班。管理员确认后为你开通账号。</p>
        ${info.available ? '<button class="primary" data-start>确认报名，查看培训视频 →</button>' : '<div class="field-note">报名暂未开放，培训链接或联络方式待管理员确认。</div>'}
        <small>已有账号？<a href="#login">直接登录</a></small></div>`,
    )
    const pane = q('[data-estimate]')
    pane.innerHTML = example(info.examples, 0)
    pane.onclick = (e) => {
      const button = e.target.closest('[data-example]')
      if (button) pane.innerHTML = example(info.examples, Number(button.dataset.example))
    }
    if (info.available)
      q('[data-start]').onclick = (e) =>
        submit(e.currentTarget, '/start', {}, (r) => {
          sessionStorage.setItem(key, JSON.stringify({ token: r.token, expires: Date.now() + 7200000 }))
          training(r)
        })
  }
  function training(r) {
    show(
      1,
      `<section class="panel stack"><h2>先看培训视频</h2>
      <p>视频会在新页面打开。看完后请回到这里，确认学习并完成小测。</p>
      <a class="btn primary" data-video href="${esc(r.video)}" target="_blank" rel="noopener noreferrer">▶　打开培训视频</a>
      <small>请留意选班、计薪和现场操作要求。页面以你的观看确认为准。</small>
      <form class="stack"><label><input type="checkbox" required>我已完整观看视频，了解现场要求</label>
        <button>进入入组小测 →</button></form></section>`,
    )
    q('form').onsubmit = (e) => {
      e.preventDefault()
      submit(
        e.currentTarget.querySelector('button'),
        '/questions',
        { token: r.token, watched: q('input').checked },
        quiz,
      )
    }
  }
  function quiz(r) {
    show(
      2,
      `<form class="panel stack"><header><h2>入组小测</h2><small>共 ${r.questions.length} 题 · 全部答对即可</small></header>
      ${r.questions
        .map(
          (item, i) => `<fieldset><legend>${i + 1}. ${esc(item.prompt)}</legend>
       ${item.choices.map((value, j) => `<label><input type="radio" name="choice-${i}" value="${j}" required>${esc(value)}</label>`).join('')}</fieldset>`,
        )
        .join('')}
       <div role="status" hidden class="field-note"></div><button class="primary" data-submit>提交答案</button>
       <button type="button" data-review>返回培训视频</button></form>`,
    )
    q('[data-review]').onclick = (e) => submit(e.currentTarget, '/start', {}, training)
    q('form').onsubmit = (e) => {
      e.preventDefault()
      const data = new FormData(e.currentTarget)
      const answers = r.questions.map((_, i) => Number(data.get('choice-' + i)))
      submit(q('[data-submit]'), '/quiz', { token: r.token, answers }, (result) => {
        if (result.passed) {
          sessionStorage.removeItem(key)
          contact(result)
        } else {
          const note = q('[role=status]')
          note.hidden = false
          note.textContent = '还有题目答错了，请再核对一次。也可以返回视频复习后重试。'
          note.scrollIntoView({ block: 'center' })
        }
      })
    }
  }
  function contact(r) {
    show(
      3,
      `<section class="rec-hero stack"><small>✓　入组小测已通过</small><h2>联系现场领班</h2>
      <p>请通过下方方式联系现场，说明已完成培训。待管理员确认并开通账号后，即可登录选班。</p></section>
      <section class="panel stack">
      ${r.qr ? `<img class="rec-qr" src="${esc(r.qr)}" alt="入群或联系领班二维码"><small>请扫码或保存图片后识别${r.expires ? '，有效至 ' + esc(r.expires) : ''}。</small>` : ''}
      ${r.contact ? `<label>现场联系方式<textarea readonly>${esc(r.contact)}</textarea></label><button data-copy>复制联系方式</button>` : ''}
      <a class="btn primary" href="#login">已有账号，去登录</a></section>`,
    )
    if (r.contact) q('[data-copy]').onclick = () => copy(r.contact, q('textarea'))
  }
  // A mobile browser may discard this tab while the external training page is open.
  // Store neither answers nor contact information on the device.
  let cached
  try {
    cached = JSON.parse(sessionStorage.getItem(key))
  } catch {
    sessionStorage.removeItem(key)
  }
  if (info.available && cached?.expires > Date.now() && cached.token) {
    const r = await call('/start', {})
    training(r)
  } else intro()
}

function questionBox(item) {
  const box = document.createElement('fieldset')
  box.innerHTML = `<legend>单选题</legend><div class="stack">
    <label>题目<input maxlength="160" value="${esc(item.prompt)}" required></label>
    <small>每行一个选项，勾选正确答案。第三、第四项可留空。</small>
    ${[0, 1, 2, 3].map((i) => `<div class="rec-option"><input type="radio" aria-label="将选项 ${i + 1} 设为正确答案" ${item.answer === i ? 'checked' : ''}><input type="text" aria-label="选项 ${i + 1}" placeholder="选项 ${i + 1}" maxlength="160" ${i < 2 ? 'required' : ''} value="${esc(item.choices[i] || '')}"></div>`).join('')}
    <button type="button">删除本题</button></div>`
  const radios = box.querySelectorAll('input[type=radio]')
  radios.forEach(
    (input) => (input.onchange = () => radios.forEach((other) => (other.checked = other === input))),
  )
  box.querySelector('button').onclick = () => box.remove()
  return box
}

function readQuestion(box) {
  const choices = []
  let answer = -1
  for (const row of box.querySelectorAll('.rec-option')) {
    const value = row.querySelector('[type=text]').value.trim()
    if (!value) continue
    if (row.querySelector('[type=radio]').checked) answer = choices.length
    choices.push(value)
  }
  if (answer < 0 || new Set(choices).size !== choices.length)
    throw Error('请为每道题指定有效的正确答案，并检查是否有重复选项。')
  return { prompt: box.querySelector('label input').value.trim(), choices, answer }
}

async function imageData(file) {
  if (!file) return ''
  if (file.size > 1000000 || !['image/png', 'image/jpeg'].includes(file.type))
    throw Error('请上传 1 MB 以内的 JPG 或 PNG 二维码图片。')
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(reader.result)
    reader.onerror = () => reject(Error('二维码读取失败'))
    reader.readAsDataURL(file)
  })
}

export async function adminRecruit(el) {
  const current = await api('/recruit/config')
  const link = location.href.split('#')[0] + '#apply?site=' + user.site_id
  const expired = current.expires && current.expires < today()
  const active = current.enabled && (current.contact || (current.qr && !expired))
  const local = ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)
  el.innerHTML = `<div class="stack recruit">
    <section class="panel stack"><header><h2>访客报名</h2><span class="badge">${active ? '已开放' : '暂未开放'}</span></header>
      <div class="rec-share"><img alt="报名页面二维码" width="118" src="/api/v1/qr?text=${encodeURIComponent(link)}">
      <div class="stack"><label>分享入口<input readonly value="${esc(link)}"></label>
      <div class="toolbar"><button data-share>复制报名链接</button><a class="btn" href="${esc(link)}" target="_blank" rel="noopener">预览页面 ↗</a></div></div></div>
      ${local ? '<small>当前地址仅本机可用。请通过手机可访问的站点打开本页后再复制链接或分享二维码。</small>' : ''}
      <small>访客通过小测后才能看到联系方式。确认人员信息后，由管理员在<a href="#accounts">账号管理</a>开通账号。</small>
      ${expired && current.qr ? '<div class="field-note">二维码已过期，访客端已隐藏。请更换图片并更新日期。</div>' : ''}
      ${user.readOnly ? '<small>当前账号只读，主管理账号可以修改报名设置。</small>' : ''}
    </section>
    <form class="stack"><section class="panel stack"><h2>项目与培训</h2>
      <label>公开介绍<textarea name="intro" required maxlength="800">${esc(current.intro)}</textarea></label>
      <label>培训视频链接<input type="url" name="video" placeholder="https://" value="${esc(current.video)}" maxlength="2048"></label>
      <small>填写允许对外分享且访客能直接观看的 HTTPS 链接。外部视频由访客自行确认看完。</small>
    </section>
    <section class="panel stack"><h2>答对后显示的联系方式</h2>
      <label>领班联系方式<textarea name="contact" maxlength="300" placeholder="填写可公开的工作微信号，或项目联络方式">${esc(current.contact)}</textarea></label>
      <label>上传二维码（选填，PNG 或 JPG，1 MB 以内）<input type="file" name="image" accept="image/jpeg,image/png"></label>
      <img alt="已配置二维码" class="rec-qr" ${current.qr ? `src="${esc(current.qr)}"` : 'hidden'}>
      <label><input name="remove" type="checkbox">移除已保存的二维码</label>
      <label>图片有效至（选填，过期自动隐藏）<input name="expires" type="date" value="${esc(current.expires || '')}"></label>
      <small>建议保留工作微信号作为备用。请只填写允许通过培训的访客查看的联络信息。</small>
    </section>
    <section class="panel stack"><h2>入组小测</h2><div class="stack" data-questions></div>
      <button type="button" data-add>＋ 添加单选题</button>
      <label><input type="checkbox" name="enabled" ${current.enabled ? 'checked' : ''}>开放报名</label>
      <small>关闭后，访客仍可了解项目和试算工资。保存后，正在进行的小测需重新开始。</small>
      <button type="submit" class="primary">保存报名设置</button>
    </section></form></div>`
  const form = el.querySelector('form')
  const fields = form.elements
  el.querySelector('[data-share]').onclick = () => copy(link, el.querySelector('input[readonly]'))
  const list = form.querySelector('[data-questions]')
  for (const item of current.questions) list.append(questionBox(item))
  if (user.readOnly) {
    form.querySelectorAll('button,input[type=file]').forEach((n) => n.remove())
    form.querySelectorAll('input,textarea').forEach((n) => (n.disabled = true))
    return
  }
  form.querySelector('[data-add]').onclick = () => {
    if (list.children.length >= 8) return toast('最多可设置 8 道题')
    list.append(questionBox({ prompt: '', choices: ['正确', '错误'], answer: 0 }))
    list.lastElementChild.querySelector('input').focus()
  }
  fields.image.onchange = async () => {
    const img = form.querySelector('img')
    try {
      const value = await imageData(fields.image.files[0])
      fields.remove.checked = false
      img.hidden = !(value || current.qr)
      if (!img.hidden) img.src = value || current.qr
    } catch (e) {
      fields.image.value = ''
      toast(e.message)
    }
  }
  form.onsubmit = async (e) => {
    e.preventDefault()
    const button = form.querySelector('[type=submit]')
    button.disabled = true
    try {
      if (!list.children.length) throw Error('至少需要 1 道题')
      const qr = fields.remove.checked ? '' : (await imageData(fields.image.files[0])) || current.qr
      const data = {
        enabled: fields.enabled.checked,
        intro: fields.intro.value,
        video: fields.video.value,
        contact: fields.contact.value,
        qr,
        expires: qr ? fields.expires.value || null : null,
        questions: [...list.children].map(readQuestion),
      }
      await api('/recruit/config', data)
      await adminRecruit(el)
      toast('报名设置已保存')
    } catch (e) {
      toast(e.message)
    } finally {
      button.disabled = false
    }
  }
}
