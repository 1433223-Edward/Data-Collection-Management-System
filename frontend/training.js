import { api, user, can, esc, table, modal, toast, refresh, form, request } from './ui.js'
import { practical } from './people.js'
export function upload(b, key, scope = 'training') {
  let input = b.querySelector('[name="' + key + '"]')
  let file = document.createElement('input')
  file.type = 'file'
  input.after(file)
  file.onchange = async () => {
    let data = new FormData()
    data.append('file', file.files[0])
    let submit = b.querySelector('button')
    submit.disabled = true
    try {
      input.value = (await api('/files?scope=' + scope, data)).url
      toast('上传完成')
    } finally {
      submit.disabled = false
    }
  }
}
async function source(url, b) {
  if (url.startsWith('/api/v1/files/')) {
    let value = URL.createObjectURL(await (await request(url.slice(7))).blob())
    b.closest('dialog')?.addEventListener('close', () => URL.revokeObjectURL(value))
    return value
  }
  if (!/^(https?:\/\/|\/frame\.svg$)/.test(url)) throw Error('链接格式不支持')
  return url
}
export async function asset(b, url, name) {
  if (!url) return
  let src = await source(url, b)
  if (/\.(png|jpe?g|svg)(\?|$)/i.test(url)) {
    let img = document.createElement('img')
    img.src = src
    b.append(img)
    return
  }
  let a = document.createElement('a')
  a.href = src
  a.textContent = name
  a.target = '_blank'
  a.rel = 'noopener'
  b.append(a)
}
function course(r = {}) {
  let b = form(
    '章节与素材',
    {
      position: ['顺序', 'number'],
      title: '章节名',
      body: ['课程说明', 'textarea'],
      media: '视频 URL 或上传?',
      subtitle: '字幕 VTT?',
      attachment: '图片或附件?',
      public: ['公开课程说明', 'checkbox'],
    },
    (d) => api('/training', { ...d, id: r.id }),
    r,
  )
  for (let k of ['media', 'subtitle', 'attachment']) upload(b, k)
}
function question(r = {}) {
  let b = form(
    '维护题库',
    {
      category: '分类',
      type: ['题型', Object.fromEntries(['单选', '多选', '判断', '情景', '图片'].map((v) => [v, v]))],
      title: '题目',
      options: '选项（用 | 分隔）',
      answer: '正确选项原文（多选用 | 分隔）',
      analysis: '解析',
      critical: ['关键题', 'checkbox'],
      image: '配图?',
    },
    (d) => api('/exams/questions', { ...d, id: r.id }),
    r,
  )
  upload(b, 'image')
}
async function openCourse(t) {
  let b = modal(
    t.title,
    `<div class="stack"><p class="prose">${esc(t.body)}</p><div id="video"></div><div id="attachment"></div>${user.readOnly ? '<small>只读预览，不记录学习进度。</small>' : '<button class="primary">完成学习</button>'}</div>`,
  )
  let v = document.createElement('video')
  let save = (done) =>
    !user.readOnly &&
    api('/training/' + t.id + '/progress', {
      version: t.version,
      seconds: v.currentTime || t.seconds || 0,
      done,
    })
  if (!user.readOnly)
    b.querySelector('button').onclick = async () => {
      await save(true)
      b.close()
      refresh()
    }
  if (t.media) {
    let w = b.querySelector('#video')
    v.preload = 'metadata'
    v.controls = true
    v.playsInline = true
    v.onloadedmetadata = () => {
      v.currentTime = t.seconds || 0
    }
    v.onerror = () => {
      w.querySelector('button').textContent = '加载失败，点击重试'
    }
    w.innerHTML =
      '<button>重新加载</button> <select><option>1</option><option>1.25</option><option>1.5</option><option>2</option></select> 倍速'
    w.querySelector('button').onclick = () => v.load()
    w.querySelector('select').onchange = (e) => (v.playbackRate = Number(e.target.value))
    w.prepend(v)
    v.src = await source(t.media, b)
    if (t.subtitle) {
      let track = document.createElement('track')
      track.kind = 'subtitles'
      track.srclang = 'zh'
      track.default = true
      track.src = await source(t.subtitle, b)
      v.append(track)
    }
    let last = 0
    v.ontimeupdate = () => {
      if (Math.abs(v.currentTime - last) > 10) {
        last = v.currentTime
        save(false)
      }
    }
    b.closest('dialog').addEventListener('close', () => {
      v.pause()
      if (v.currentTime) save(false)
    })
  }
  await asset(b.querySelector('#attachment'), t.attachment, '查看附件')
}
function score(x) {
  modal(
    x.passed ? '考试通过' : '复习后可再考',
    `<div class="stack"><h1>${x.score} 分</h1>${x.wrong.map((q) => `<div class="panel">${esc(q.title)}<p>正确答案 · ${esc(q.answer)}</p>${esc(q.analysis)}</div>`).join('')}</div>`,
  )
}
async function exam() {
  let r = await api('/exams', {}),
    b = modal(
      '在线考试',
      `<form class="stack">${r.questions
        .map(
          (q, i) =>
            `<div class="panel stack"><h3>${i + 1}. ${esc(q.title)}（${esc(q.type)}）</h3><div id="img${q.id}"></div>${q.options
              .split('|')
              .map(
                (v) =>
                  `<label><input name="${q.id}" type="${q.type === '多选' ? 'checkbox' : 'radio'}" value="${esc(v)}">${esc(v)}</label>`,
              )
              .join('')}</div>`,
        )
        .join('')}<button class="primary">提交试卷</button></form>`,
    )
  for (let q of r.questions) await asset(b.querySelector('#img' + q.id), q.image, '配图')
  b.querySelector('form').onsubmit = async (e) => {
    e.preventDefault()
    let data = new FormData(e.target)
    e.submitter.disabled = true
    try {
      let x = await api(
        '/exams/' + r.id,
        Object.fromEntries(r.questions.map((q) => [q.id, data.getAll(String(q.id))])),
      )
      b.close()
      refresh()
      score(x)
    } finally {
      e.submitter.disabled = false
    }
  }
}
export async function learning(el) {
  let r = await api('/training'),
    admin = can('teach'),
    editable = admin && !user.readOnly
  let count = r.courses.filter((x) => x.finished).length
  el.innerHTML = `<section class="panel stack"><header><h2>入门课程 · ${count} / ${r.courses.length}</h2>${admin ? '<a href="#apply">查看招募页</a>' : ''}${editable ? '<button id="new">新增章节</button>' : ''}</header><div class="bar"><i style="width:${(100 * count) / (r.courses.length || 1)}%"></i></div>
 <div>${r.courses.map((t, i) => `<header class="rowitem"><span>${esc(t.title)} <small>v${t.version}</small></span><div class="toolbar"><button data-open="${i}">${user.readOnly ? '查看' : t.finished ? '复习' : t.seconds ? '继续' : '学习'}</button>${editable ? `<button data-edit="${i}">编辑</button><button data-del="${i}">下架</button>` : ''}</div></header>`).join('')}</div></section>
 <section class="panel stack"><header><h2>在线考试</h2>${user.readOnly ? '' : '<button class="primary" id="take">进入考试</button>'}</header><small>通过线 ${esc(r.threshold)} 分，关键题必须答对。</small><div id="attempts"></div></section>
 ${admin ? `<section class="panel stack"><h2>待实操验收</h2><div id="practical"></div><header><h2>培训题库</h2>${editable ? '<button id="add">添加试题</button>' : ''}</header><div id="bank"></div><h2>章节历史</h2><div id="versions"></div></section>` : ''}`
  el.querySelectorAll('[data-open]').forEach(
    (n) => (n.onclick = () => openCourse(r.courses[n.dataset.open])),
  )
  if (admin)
    el.insertAdjacentHTML('afterbegin', '<a class="btn" href="#recruit">新人入项 · 报名、线上成绩与实操审核 →</a>')
  if (!user.readOnly) el.querySelector('#take').onclick = exam
  if (r.exams.length)
    table(
      el.querySelector('#attempts'),
      r.exams,
      {
        stamp: '考试时间',
        score: '得分',
        passed: ['结果', (x) => (x.score === null ? '未交卷' : x.passed ? '通过' : '未通过')],
      },
      (x) => (x.score !== null ? '<button data-act="score">错题</button>' : ''),
      async (a, x) => score(await api('/exams/' + x.id)),
    )
  if (!admin) return
  if (editable) {
    el.querySelector('#new').onclick = () => course()
    el.querySelector('#add').onclick = () => question()
  }
  el.querySelectorAll('[data-edit]').forEach(
    (n) => (n.onclick = () => course(r.courses[n.dataset.edit])),
  )
  el.querySelectorAll('[data-del]').forEach(
    (n) =>
      (n.onclick = async () => {
        if (confirm('下架该课程？')) {
          await api('/training', { ...r.courses[n.dataset.del], active: 0 })
          refresh()
        }
      }),
  )
  table(
    el.querySelector('#bank'),
    r.questions,
    { category: '分类', title: '题目', type: '类型', answer: '答案' },
    editable
      ? () => '<button data-act="edit">编辑</button><button data-act="del">移除</button>'
      : undefined,
    async (a, q) => {
      if (a === 'edit') return question(q)
      if (confirm('移除试题？')) {
        await api('/exams/questions', { id: q.id, remove: true })
        refresh()
      }
    },
  )
  table(
    el.querySelector('#versions'),
    r.versions,
    { target: '课程编号', stamp: '更新时间', actor: '操作员' },
    () => '<button data-act="open">查看版本</button>',
    (a, v) => (editable ? course : openCourse)(JSON.parse(v.snapshot)),
  )
  table(
    el.querySelector('#practical'),
    (await api('/users')).filter((x) => x.status === '待实操'),
    { name: '姓名', mentor: '带教' },
    editable ? () => '<button data-act="assess">验收</button>' : undefined,
    (a, x) => practical(x, r.checks),
  )
}
