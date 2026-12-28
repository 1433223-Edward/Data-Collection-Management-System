import { api, can, esc, toast, user } from './ui.js'

const path = '/recruit/lesson'
const pad = (n) => String(n).padStart(2, '0')
const moment = (s) => pad(Math.floor(s / 60)) + ':' + pad(Math.floor(s % 60))
const size = (bytes) => (bytes / 1048576).toFixed(1) + ' MB'
const query = (el) => (selector) => el.querySelector(selector)

function backupAddress(raw) {
  if (typeof raw !== 'string' || !/^https:\/\/[^/@]+\//i.test(raw) || /[\s\\]/.test(raw)) return ''
  try {
    const url = new URL(raw)
    if (
      url.protocol !== 'https:' ||
      !/^(?:[a-z0-9-]+\.)+(?:feishu\.cn|larksuite\.com)$/.test(url.hostname) ||
      !/^\/(?:drive\/folder|docx|wiki)\/[a-zA-Z0-9_-]+\/?$/.test(url.pathname) ||
      url.port ||
      url.username ||
      url.password
    )
      return ''
    return url.href
  } catch {
    return ''
  }
}

export function backup(lesson, label) {
  const url = backupAddress(lesson?.backup_url)
  return url
    ? `<a data-backup href="${esc(url)}" target="_blank" rel="noopener noreferrer">${label} ↗</a>`
    : ''
}

function movie(lesson) {
  return `<div class="lesson-movie">
    <video controls playsinline webkit-playsinline x5-playsinline="true" preload="metadata" controlslist="nodownload" aria-label="新人培训视频"></video>
    <header>
      <small role="status" data-player-info>正在加载视频…</small>
      <label>播放速度<select data-speed>
        ${[0.75, 1, 1.25, 1.5, 2].map((x) => `<option value="${x}" ${x === 1 ? 'selected' : ''}>${x}×</option>`).join('')}
      </select></label>
    </header>
    <div data-video-error class="rec-warning" hidden>
      <span></span> <button data-retry type="button">重新加载视频</button>
      ${backup(lesson, '去飞书看备用视频')}
    </div>
  </div>`
}

// Signed locations live on the player only. A renewal must not count a seek as viewing.
function player(el, lesson, saveRanges = () => {}, clip = null) {
  const q = query(el)
  const video = q('video')
  const speed = q('[data-speed]')
  const info = q('[data-player-info]')
  const error = q('[data-video-error]')
  const advice = () =>
    video.videoHeight > video.videoWidth ? '可全屏查看动作细节' : '建议横屏全屏看动作细节'
  let target = lesson.progress?.position || 0
  if (target >= lesson.duration - 0.5) target = 0
  let expires = 0,
    loading = false,
    retry = true,
    playing = false,
    closed = false
  const position = () => (video.readyState ? video.currentTime : target)
  function fail(message) {
    loading = false
    error.hidden = false
    const hint =
      clip && error.querySelector('[data-backup]')
        ? ` 在飞书找到视频 ${pad(clip.number)}，可从 ${moment(position())} 继续看。`
        : ''
    error.querySelector('span').textContent = message + hint
    info.textContent = '视频暂时不可用'
  }
  async function load() {
    if (loading || closed || !el.isConnected) return
    loading = true
    error.hidden = true
    info.textContent = expires ? '正在重新连接…' : '正在加载视频…'
    if (video.readyState) target = video.currentTime
    saveRanges()
    video.pause()
    try {
      const media = await api(path + '/play', clip ? { clip: clip.id } : {})
      if (closed || !el.isConnected) return
      if (media.resource_id !== lesson.resource_id || (media.clip && media.clip !== clip?.id))
        return fail('培训视频已更新，请刷新页面。')
      expires = Date.now() + media.expires_in * 1000
      video.replaceChildren()
      if (media.poster) video.poster = media.poster
      // The current video already has burned-in captions. The text track is optional.
      if (media.subtitles && retry) {
        video.crossOrigin = 'anonymous'
        const track = document.createElement('track')
        Object.assign(track, {
          kind: 'subtitles',
          label: '中文',
          srclang: 'zh',
          src: media.subtitles,
          default: false,
        })
        video.append(track)
      } else video.removeAttribute('crossorigin')
      video.src = media.url
      video.load()
    } catch (err) {
      fail(err.message)
    }
  }
  const expired = () => expires && Date.now() >= expires
  video.onloadedmetadata = async () => {
    if (closed) return
    loading = false
    video.classList.toggle('lesson-portrait', video.videoHeight > video.videoWidth)
    video.playbackRate = Number(speed.value)
    if (target > 0) video.currentTime = Math.min(video.duration, target)
    info.textContent = target ? `从 ${moment(target)} 继续学习` : advice()
    if (playing) {
      try {
        await video.play()
      } catch {
        if (error.hidden && !loading) info.textContent = '已连接，请点播放继续'
      }
    }
  }
  video.onplay = () => {
    playing = true
    if (expired()) load()
  }
  video.onplaying = () => {
    info.textContent = advice()
  }
  video.onwaiting = () => {
    if (!loading && error.hidden) info.textContent = '正在缓冲，请稍候…'
  }
  video.onpause = () => {
    if (!loading && !video.error) playing = false
  }
  video.onseeking = () => {
    if (expired()) load()
  }
  video.ontimeupdate = () => {
    if (loading || !video.readyState || video.error) return
    if (!video.paused && Math.abs(video.currentTime - target) > 3) retry = true
    if (!video.paused && expired()) load()
  }
  video.onerror = () => {
    if (closed) return
    loading = false
    if (retry && navigator.onLine) {
      retry = false
      load()
    } else fail('播放中断，请检查网络。仍无法播放时，请联系领班。')
  }
  q('[data-retry]').onclick = () => {
    retry = true
    load()
  }
  speed.onchange = () => (video.playbackRate = Number(speed.value))
  video.onratechange = () => {
    if (!loading && [...speed.options].some((o) => Number(o.value) === video.playbackRate))
      speed.value = String(video.playbackRate)
  }
  load()
  return {
    position,
    jump(seconds) {
      target = seconds
      if (video.readyState && !loading) video.currentTime = seconds
      if (expired() || !error.hidden) load()
      video.scrollIntoView({ block: 'center' })
    },
    close() {
      closed = true
      video.pause()
      video.replaceChildren()
      video.removeAttribute('src')
      video.removeAttribute('poster')
      video.load()
    },
  }
}

function materials(lesson) {
  if (lesson.clips?.length) return library(lesson)
  const reading = lesson.sections.reduce((chars, section) => chars + section.body.length, 0)
  const minutes = Math.ceil(lesson.duration / 60 + reading / 300)
  return `<section class="lesson-main panel stack">
    <header><small>视频 ${moment(lesson.duration)}　·　看完并读完约 ${minutes} 分钟</small><span class="badge">${esc(lesson.version)}</span></header>
    <h2>${esc(lesson.title)}</h2>
    ${lesson.description ? `<p>${esc(lesson.description)}</p>` : ''}
    ${movie(lesson)}
    <div class="lesson-meter">
      <header><b data-coverage></b><small data-sync role="status"></small></header>
      <div class="lesson-ranges" role="progressbar" aria-label="实际观看比例" aria-valuemin="0" aria-valuemax="100"></div>
      <small>看满 ${lesson.threshold}% 记为视频达标。跳过的部分不计入，重复观看只算一次。</small>
      <button data-gap hidden></button>
    </div>
    <div>
      <h3>视频章节</h3>
      <div class="lesson-chapters">${lesson.chapters
        .map(
          (item) =>
            `<button data-chapter="${item.seconds}"><time>${moment(item.seconds)}</time><span>${esc(item.title)}</span></button>`,
        )
        .join('')}</div>
    </div>
  </section>
  <section class="panel stack lesson-text">
    <header><h2>操作规范</h2><small>共 ${lesson.sections.length} 节</small></header>
    <div>${lesson.sections
      .map(
        (item, i) =>
          `<details ${i === 0 ? 'open' : ''}><summary><span>${pad(i + 1)}</span>${esc(item.title)}</summary><p>${esc(item.body)}</p></details>`,
      )
      .join('')}</div>
    <button data-read>我已读完操作规范</button>
    <small data-condition>${lesson.required ? `考试前需看满 ${lesson.threshold}% 的视频并读完操作规范。` : '建议先看完视频，再参加考核。观看比例仅供参考。'}</small>
  </section>`
}

function library(lesson) {
  const { clips } = lesson
  const groups = new Map()
  for (const clip of clips) {
    if (!groups.has(clip.group)) groups.set(clip.group, [])
    groups.get(clip.group).push(clip)
  }
  const link = backup(lesson, '飞书备用视频')
  const directory = [...groups]
    .map(
      ([group, items]) =>
        `<section><h3>${esc(group)}</h3>
     ${items
       .map(
         (clip) => `<button type="button" data-clip="${esc(clip.id)}">
       <span class="clip-number">${esc(pad(clip.number))}</span>
       <span class="clip-label"><b>${esc(clip.title)}</b>
         <span><time>${moment(clip.duration)}</time><span data-clip-state></span></span>
       </span>
       <span class="clip-glyph" aria-hidden="true"></span>
       <span class="clip-track" aria-hidden="true"><i></i></span>
     </button>`,
       )
       .join('')}
     </section>`,
    )
    .join('')
  return `<div class="lesson-library">
    <header class="panel library-head">
      <div class="library-title">
        <small>共 ${clips.length} 段　·　${Math.floor(Math.round(lesson.duration) / 60)} 分 ${pad(Math.round(lesson.duration) % 60)} 秒</small>
        <h2>${esc(lesson.title)}</h2>
      </div>
      ${
        link
          ? `<div class="library-backup"><small>播放不畅？</small>${link}</div>
      <small>在飞书找到相同编号的视频，手动拖到上次观看的位置。飞书进度不会自动同步到这里。</small>`
          : ''
      }
      ${
        lesson.learner === false
          ? ''
          : `<section class="library-meter">
        <header><b data-coverage></b><small data-sync role="status"></small></header>
        <div class="lesson-ranges" role="progressbar" aria-label="实际观看比例" aria-valuemin="0" aria-valuemax="100"></div>
        <button type="button" data-gap hidden></button>
      </section>`
      }
    </header>
    <section class="panel library-stage">
      <header data-clip-heading>
        <div>
          <small data-clip-group></small>
          <h2 tabindex="-1" data-clip-title></h2>
        </div>
        <button type="button" data-show-index>选集 ↓</button>
      </header>
      <div data-clip-screen></div>
      <div class="library-nav">
        <button type="button" data-clip-previous>← 上一段</button>
        <span data-clip-page></span>
        <button class="primary" type="button" data-clip-next>下一段 →</button>
      </div>
      <div class="clip-notes">
        <h3>本段要点</h3>
        <p data-clip-notes></p>
      </div>
    </section>
    <section class="panel library-index">
      <h2 tabindex="-1">视频目录</h2>
      ${directory}
    </section>
    ${
      lesson.learner === false
        ? ''
        : `<div class="panel library-actions">
      <small data-condition>${lesson.required ? `考试前需看满 ${lesson.threshold}% 的视频并读完要点。` : '每段可分开看，下次打开会从上次的位置继续。'}</small>
      <button type="button" data-read>我已读完视频要点</button>
    </div>`
    }
  </div>`
}

function localIntervals(clip, ranges) {
  const inside = []
  for (const [start, end] of ranges) {
    const from = Math.max(0, start - clip.offset)
    const to = Math.min(clip.duration, end - clip.offset)
    if (to > from) inside.push([from, to])
  }
  return inside
}

function resumeAt(clip, progress) {
  if (progress.position >= clip.offset && progress.position < clip.offset + clip.duration)
    return progress.position - clip.offset
  const intervals = localIntervals(clip, progress.intervals)
  return intervals.length ? intervals[intervals.length - 1][1] : 0
}

// The browser's played ranges exclude seeks and include content watched at different speeds.
// Preserve those ranges when the source is replaced, without persisting any signed URLs.
function combine(ranges) {
  const merged = []
  for (const [start, end] of [...ranges].sort((a, b) => a[0] - b[0])) {
    if (end <= start) continue
    const last = merged[merged.length - 1]
    if (last && start <= last[1]) last[1] = Math.max(last[1], end)
    else merged.push([start, end])
  }
  return merged
}

function feishuLesson(el, lesson, requested) {
  const url = backupAddress(lesson.backup_url)
  if (!url) throw Error('课程地址暂不可用，请联系领班。')
  const { clips, progress } = lesson
  const focus = clips.find((c) => c.id === requested)
  const resume = progress?.started && !progress.completed
    ? clips.find((c) => progress.position >= c.offset && progress.position < c.offset + c.duration)
    : null
  const active = focus || resume || clips[0]
  const link = (clip, title) => {
    const href = clip.anchor ? url + '#' + encodeURIComponent(clip.anchor) : url
    return `<a href="${esc(href)}" target="_blank" rel="noopener noreferrer" data-feishu="${esc(clip.id)}">${esc(title)} ↗</a>`
  }
  const groups = [...new Set(clips.map((c) => c.group))]
  el.innerHTML = `<section class="panel library-head stack fs-intro">
    <div class="library-title">
      <small>飞书视频课　·　共 ${clips.length} 段　·　${moment(lesson.duration)}</small>
      <h2>${esc(lesson.title)}</h2>
    </div>
    <p>${lesson.learner ? '在飞书按顺序看完视频，回到本页下方参加考核。' : '学员在飞书观看视频，返回本站完成考核。'}飞书不会同步观看进度。</p>
    <div class="library-backup">
      ${link(active, active.anchor ? (focus ? '回看' : '从') + '第 ' + pad(active.number) + ' 段' + (focus ? '' : ' 开始') : '打开飞书课程')}
      <button type="button" data-copy-course>复制课程链接</button>
    </div>
    <input aria-label="飞书课程链接" readonly hidden value="${esc(url)}">
    ${resume && !focus ? `<small>上次在站内看到第 ${pad(resume.number)} 段 ${moment(progress.position - resume.offset)}，可在飞书手动定位。</small>` : ''}
  </section>
  <section class="panel fs-index">
    <h2>课程目录</h2>
    ${groups.map((group) => `<section><h3>${esc(group)}</h3>${clips.filter(c => c.group === group).map(c =>
      `<div class="fs-row" ${c === focus ? 'data-focus' : ''}>
        <details ${c === focus ? 'open' : ''}>
          <summary><span class="clip-number">${pad(c.number)}</span>
            <span>${esc(c.title)}<small>${moment(c.duration)}　·　<span>查看要点</span></small></span>
          </summary>
          <p>${esc(c.body)}</p>
        </details>
        ${link(c, c.anchor ? '观看' : '去目录')}
      </div>`).join('')}</section>`).join('')}
  </section>`
  const q = query(el)
  q('[data-copy-course]').onclick = async () => {
    try {
      await navigator.clipboard.writeText(url)
      toast('已复制课程链接')
    } catch {
      const input = q('input')
      input.hidden = false
      input.select()
      toast('请长按或手动复制链接')
    }
  }
  return {
    close() {},
    async beforeExam(confirmed) {
      if (!confirmed || progress?.read) return
      const { version, round, resource_id } = lesson
      await api(path + '/progress', {
        version, round, resource_id, position: progress.position, intervals: [], read: true,
      })
      progress.read = true
    },
  }
}

export async function openLesson(el, requestedClip) {
  const lesson = await api(path)
  if (!el.isConnected) return
  if (lesson.feishu) return feishuLesson(el, lesson, requestedClip)
  el.innerHTML = materials(lesson)
  const q = query(el)
  const clips = lesson.clips || []
  const clipButtons = [...el.querySelectorAll('[data-clip]')]
  const selectedClip = (seconds) =>
    clips.reduce((chosen, clip) => (clip.offset <= seconds ? clip : chosen), clips[0])
  const preview = lesson.learner === false
  let video,
    media,
    activeClip,
    clipEvents,
    switching = false
  const meter = q('.lesson-ranges')
  const read = q('[data-read]')
  const status = q('[data-sync]')
  const gap = q('[data-gap]')
  const chapters = [...el.querySelectorAll('[data-chapter]')]
  const { duration, version, resource_id, round } = lesson
  const controller = new AbortController()
  const { signal } = controller
  const token = localStorage.token
  let progress = lesson.progress || { position: 0, intervals: [], coverage: 0, read: false },
    watched = [],
    marked = progress.read
  let current = null,
    lastDrawn,
    lastSent,
    posting,
    timer,
    leavingKey
  function capture() {
    if (preview || !video) return
    const played = video.played
    const ranges = []
    // Translate only actually played local intervals to the shared course timeline.
    const toCourse = (t) =>
      +((activeClip?.offset || 0) + Math.min(t, activeClip?.duration ?? duration)).toFixed(3)
    for (let i = 0; i < played.length; i++) ranges.push([toCourse(played.start(i)), toCourse(played.end(i))])
    watched = combine([...watched, ...ranges])
  }
  const position = () =>
    (activeClip?.offset || 0) + Math.min(activeClip?.duration ?? duration, media.position())
  function showVideo(clip, seconds, speed = '1') {
    const slot = clip ? q('[data-clip-screen]') : el
    activeClip = clip
    if (clip) {
      const index = clips.indexOf(clip)
      slot.innerHTML = movie(lesson)
      q('[data-clip-title]').textContent = clip.title
      q('[data-clip-group]').textContent = `视频 ${pad(clip.number)}　·　${clip.group}`
      q('[data-clip-notes]').textContent = clip.body
      q('[data-clip-page]').textContent = `${index + 1} / ${clips.length}`
      q('[data-clip-next]').disabled = index === clips.length - 1
      q('[data-clip-previous]').disabled = !index
      for (const btn of clipButtons) {
        if (btn.dataset.clip === clip.id) btn.setAttribute('aria-current', 'true')
        else btn.removeAttribute('aria-current')
      }
      q('[data-speed]').value = speed
    }
    video = q('video')
    if (clip) {
      video.setAttribute('aria-label', clip.title)
      video.classList.toggle('lesson-portrait', clip.id === 'n06')
    }
    const source = clip
      ? {
          ...lesson,
          duration: clip.duration,
          progress: { position: seconds ?? resumeAt(clip, progress) },
        }
      : lesson
    media = player(slot, source, capture, clip)
    clipEvents = new AbortController()
    const events = { signal: clipEvents.signal }
    video.addEventListener('timeupdate', paint, events)
    video.addEventListener(
      'playing',
      () => {
        if (!preview) timer ??= setInterval(save, 20000)
      },
      events,
    )
    video.addEventListener(
      'pause',
      () => {
        clearInterval(timer)
        timer = null
        save()
      },
      events,
    )
    video.addEventListener('ended', save, events)
  }
  async function selectClip(clip, seconds) {
    if (!clip || switching || signal.aborted) return
    if (clip !== activeClip) {
      switching = true
      const speed = q('[data-speed]').value
      clipEvents.abort()
      clearInterval(timer)
      timer = null
      video.pause()
      await save()
      if (signal.aborted || !el.isConnected) return
      media.close()
      showVideo(clip, seconds, speed)
      switching = false
      paint()
    } else if (seconds != null) media.jump(seconds)
    q('[data-clip-title]').focus({ preventScroll: true })
    q('.library-stage').scrollIntoView({ block: 'start' })
  }
  function paint() {
    if (signal.aborted || preview) return
    const at = media.position()
    const active = chapters.filter((c) => Number(c.dataset.chapter) <= at).pop()
    if (active !== current) {
      current?.removeAttribute('aria-current')
      active?.setAttribute('aria-current', 'true')
      current = active
    }
    capture()
    const all = combine([...progress.intervals, ...watched])
    const key = JSON.stringify([all, progress.completed, progress.read, progress.coverage])
    if (key === lastDrawn) return
    lastDrawn = key
    const percent = (s) => Math.min(100, (s / duration) * 100)
    const coverage = Math.floor(percent(all.reduce((seconds, [a, b]) => seconds + b - a, 0)) * 10) / 10
    for (const button of clipButtons) {
      const clip = clips.find((c) => c.id === button.dataset.clip)
      const played = localIntervals(clip, all).reduce((seconds, [a, b]) => seconds + b - a, 0)
      const ratio = Math.min(100, Math.floor(((played + 0.00001) * 100) / clip.duration))
      const viewed = ratio === 100
      button.classList.toggle('clip-finished', viewed)
      button.querySelector('[data-clip-state]').textContent = viewed
        ? '已看完'
        : ratio
          ? `已看 ${ratio}%`
          : played
            ? '已开始'
            : '未看'
      button.querySelector('.clip-track i').style.width = ratio + '%'
    }
    q('[data-coverage]').textContent =
      `${clips.length ? '总进度' : '已看'} ${Math.max(coverage, progress.coverage)}%${progress.completed && (!clips.length || lesson.required) ? ' · 视频达标' : ''}`
    meter.setAttribute('aria-valuenow', String(coverage))
    meter.innerHTML = all
      .map(([a, b]) => `<i style="left:${percent(a)}%;width:${percent(b - a)}%"></i>`)
      .join('')
    let missing = 0
    for (const [a, b] of all) {
      if (a > missing + 0.5) break
      missing = b
    }
    gap.hidden = all.length < 1 || missing >= all[all.length - 1][1]
    const missed = selectedClip(missing)
    if (missed) {
      gap.textContent = `补看视频 ${pad(missed.number)} · ${moment(missing - missed.offset)} →`
      gap.onclick = () => selectClip(missed, missing - missed.offset)
    } else {
      gap.textContent = '补看漏掉的部分 · ' + moment(missing)
      gap.onclick = () => media.jump(missing)
    }
    read.textContent = (progress.read ? '✓ 已读完' : '我已读完') + (clips.length ? '视频要点' : '操作规范')
    read.disabled = progress.read
  }
  function packet() {
    capture()
    return {
      round,
      version,
      resource_id,
      position: Math.min(duration, +position().toFixed(3)),
      intervals: watched.slice(-256),
      ...(marked ? { read: true } : {}),
    }
  }
  async function sync(leaving = false) {
    if (preview) return
    while (posting && !leaving) await posting
    if (signal.aborted || localStorage.token !== token) return
    const body = packet()
    const key = JSON.stringify(body)
    if (key === lastSent || (leaving && key === leavingKey)) return
    if (leaving) leavingKey = key
    const send = async () => {
      if (!leaving) return api(path + '/progress', body)
      const result = await fetch('/api/v1' + path + '/progress', {
        method: 'POST',
        keepalive: true,
        body: key,
        headers: {
          ...(token ? { Authorization: 'Bearer ' + token } : {}),
          'Content-Type': 'application/json',
        },
      })
      if (!result.ok) throw Error('进度未保存，请重试。')
      return result.json()
    }
    const pending = send()
    posting = pending
    try {
      const updated = await pending
      if (posting !== pending) return
      progress = updated
      lastSent = key
      status.textContent = '已同步'
      paint()
    } catch (err) {
      status.textContent = err.status === 409 ? '资料有更新，请刷新重试' : '进度未保存，请检查网络后重试'
      throw err
    } finally {
      if (posting === pending) posting = null
      if (leavingKey === key) leavingKey = null
    }
  }
  const save = () => sync().catch(() => {})
  el.addEventListener(
    'click',
    (event) => {
      if (event.target.closest('[data-backup]')) {
        video.pause()
        save()
      }
    },
    { signal },
  )
  function leave() {
    sync(true).catch(() => {})
  }
  function close() {
    if (signal.aborted) return
    leave()
    controller.abort()
    clipEvents.abort()
    clearInterval(timer)
    media.close()
  }
  if (read)
    read.onclick = async () => {
      marked = true
      read.disabled = true
      try {
        await sync()
      } catch (err) {
        toast(err.message)
      } finally {
        read.disabled = progress.read
      }
    }
  chapters.forEach((c) => (c.onclick = () => media.jump(Number(c.dataset.chapter))))
  const requested = clips.find((c) => c.id === requestedClip)
  showVideo(requested || selectedClip(progress.position), requested ? 0 : undefined)
  lastSent = JSON.stringify(packet())
  if (clips.length) {
    for (const button of clipButtons)
      button.onclick = () => selectClip(clips.find((c) => c.id === button.dataset.clip))
    q('[data-clip-next]').onclick = () => selectClip(clips[clips.indexOf(activeClip) + 1])
    q('[data-clip-previous]').onclick = () => selectClip(clips[clips.indexOf(activeClip) - 1])
    q('[data-show-index]').onclick = () => {
      q('.library-index h2').focus({ preventScroll: true })
      q('.library-index').scrollIntoView({ block: 'start' })
    }
  }
  document.addEventListener(
    'visibilitychange',
    () => {
      if (document.hidden) leave()
    },
    { signal },
  )
  window.addEventListener('online', save, { signal })
  window.addEventListener('pagehide', leave, { signal })
  window.addEventListener(
    'storage',
    (e) => {
      if (e.key === 'token') close()
    },
    { signal },
  )
  document.querySelector('#out')?.addEventListener('click', leave, { capture: true, signal })
  for (const event of ['hashchange', 'reloadpage']) window.addEventListener(event, close, { signal })
  paint()
  return {
    close,
    async beforeExam(confirmRead) {
      video.pause()
      marked ||= confirmRead
      await sync()
      if (lesson.required && (!progress.read || !progress.completed))
        throw Error(
          `请先看满 ${lesson.threshold}% 的视频并确认读完操作规范。目前已看 ${progress.coverage}%。`,
        )
    },
  }
}

function chapterRow({ seconds, title } = {}) {
  const fraction = (seconds % 1).toFixed(3).slice(1).replace(/0+$/, '').replace(/^\.$/, '')
  const start = seconds == null ? '' : moment(seconds) + fraction
  return `<div data-chapter-row>
    <input aria-label="起始时间" required placeholder="分:秒" maxlength="9" value="${start}">
    <input aria-label="章节名称" required placeholder="章节名称" maxlength="80" value="${esc(title)}">
    <button data-remove type="button" aria-label="移除章节">移除</button>
  </div>`
}

function sectionRow({ title, body } = {}) {
  return `<div data-section-row>
    <input required aria-label="小节标题" placeholder="小节标题" maxlength="80" value="${esc(title)}">
    <button data-remove type="button" aria-label="移除小节">移除</button>
    <textarea required aria-label="小节内容" placeholder="小节内容" maxlength="2000" rows="5">${esc(body)}</textarea>
  </div>`
}

function editor(lesson) {
  const locked = can('manage') ? '' : 'disabled'
  return `<form class="panel stack lesson-edit">
    ${
      lesson.clips?.length
        ? ''
        : `<h2>课程内容</h2>
    <label>培训标题<input name="title" required maxlength="80" value="${esc(lesson.title)}"></label>
    <label>课程介绍<textarea name="description" required maxlength="500">${esc(lesson.description)}</textarea></label>
    <details>
      <summary>视频章节 · ${lesson.chapters.length} 章</summary>
      <div class="stack" data-editor>
        <small>按时间先后填写。01:30.5 表示第 1 分 30 秒半。请确保起始时间早于视频结尾。</small>
        <div class="stack" data-editor data-chapters>${lesson.chapters.map(chapterRow).join('')}</div>
        <button type="button" data-add="chapters">添加章节</button>
      </div>
    </details>
    <details>
      <summary>操作规范 · ${lesson.sections.length} 节</summary>
      <div class="stack" data-editor>
        <small>请核对考题解析中的章节编号。请勿填写私人联系方式、链接或内部经营信息。</small>
        <div data-sections>${lesson.sections.map(sectionRow).join('')}</div>
        <button type="button" data-add="sections">添加小节</button>
      </div>
    </details>`
    }
    ${
      lesson.clips?.length && !locked && !user.readOnly
        ? `<fieldset class="stack">
      <legend>${lesson.feishu ? '飞书培训课程' : '飞书备用课程'}</legend>
      <label>课程地址${lesson.feishu ? '' : '（选填）'}<input type="url" ${lesson.feishu ? 'required' : ''} name="backup_url" maxlength="2048" value="${esc(lesson.backup_url)}" placeholder="粘贴飞书文件夹、文档或知识库页面链接" autocomplete="off"></label>
      <small>${lesson.feishu ? '请用未登录的窗口验证新链接。更换文档后，各段观看按钮会打开新文档的目录。' : '请先确认学员有权限打开。清空地址并保存即可隐藏备用入口。'}</small>
    </fieldset>`
        : ''
    }
    ${lesson.feishu ? '<small>飞书不回传观看比例。学员确认已看完视频并读完要点后即可参加考核。</small>' : `<fieldset class="stack">
      <legend>考前学习要求</legend>
      <label>视频达标比例（%）<input type="number" required min="1" max="100" name="threshold" value="${lesson.threshold}" ${locked}></label>
      <label class="rec-check"><input type="checkbox" name="required" ${lesson.required ? 'checked' : ''} ${locked}>视频达标且确认已读后，才能领卷和交卷</label>
      <small>${locked ? '仅最高管理员可更改考前要求。' : ''}未勾选时，观看比例仅供参考。修改达标比例会重新判断当前版本的观看记录，已通过的考试成绩保留。</small>
    </fieldset>`}
    <p role="alert" hidden class="rec-warning"></p>
    ${user.readOnly || (lesson.clips?.length && locked) ? '' : `<button data-save-lesson class="primary">${lesson.clips?.length ? '保存课程设置' : '保存课程内容与要求'}</button>`}
  </form>`
}

function editValues(form, lesson) {
  const fields = form.elements
  if (lesson.clips?.length) {
    const { title, description, chapters, sections, revision } = lesson
    if (!can('manage') || user.readOnly) throw Error('仅最高管理员可更改课程设置。')
    const address = fields.backup_url.value.trim()
    if (address && !backupAddress(address))
      throw Error('请填写以 https:// 开头的飞书或 Lark 文件夹、文档或知识库页面地址。')
    return {
      title,
      description,
      chapters,
      sections,
      revision,
      backup_url: address,
      threshold: lesson.feishu ? lesson.threshold : Number(fields.threshold.value),
      required: lesson.feishu ? false : fields.required.checked,
    }
  }
  let previous = -1
  const chapters = [...form.querySelectorAll('[data-chapter-row]')].map((row, index) => {
    const [stamp, title] = row.querySelectorAll('input')
    const match = /^(\d{1,2})[:：]([0-5]\d(?:\.\d{1,3})?)$/.exec(stamp.value.trim())
    const seconds = match ? +(Number(match[1]) * 60 + Number(match[2])).toFixed(3) : -1
    if (seconds <= previous || seconds >= lesson.duration)
      throw Error(`请检查第 ${index + 1} 章的起始时间。请按 01:30 的格式填，时间依次增加，并早于视频结尾。`)
    previous = seconds
    return { seconds, title: title.value.trim() }
  })
  const sections = [...form.querySelectorAll('[data-section-row]')].map((row) => ({
    title: row.querySelector('input').value.trim(),
    body: row.querySelector('textarea').value.trim(),
  }))
  const title = fields.title.value.trim()
  const description = fields.description.value.trim()
  if (!title || !description || chapters.some((x) => !x.title) || sections.some((x) => !x.body || !x.title))
    throw Error('请填完整标题、介绍、章节及规范内容。')
  return {
    revision: lesson.revision,
    title,
    description,
    chapters,
    sections,
    threshold: Number(fields.threshold.value),
    required: fields.required.checked,
  }
}

function versions(lesson) {
  if (lesson.clips?.length || !can('manage') || user.readOnly) return ''
  return `<section class="panel stack">
    <h2>视频版本</h2>
    ${
      lesson.upload_enabled
        ? `<form class="stack" data-replace-video>
      <label>选择新版培训视频<input required name="file" type="file" accept="video/mp4,.mp4"></label>
      <small>请选择含配音和字幕的 MP4，最大 200 MB，时长不超过一小时。发布后先用「完整示范」作为首章，记得重新填写章节时间。新版单独记录学习进度，考试成绩保留。</small>
      <progress max="100" value="0" aria-label="上传进度" hidden></progress>
      <small role="status"></small>
      <button data-upload>上传并发布新视频</button>
    </form>`
        : '<small>当前存储未开放直传，已有视频可以继续使用。</small>'
    }
    ${
      lesson.history.length
        ? `<h3>可恢复的视频</h3><small>恢复时会一并还原该版的课程标题、介绍、章节和操作规范。当前视频会留在历史记录里。</small>
      ${lesson.history
        .map(
          (item) => `<header>
        <div><b>${esc(item.name)}</b><br><small>${moment(item.duration)} · ${size(item.size)} · ${esc(item.archived_at.slice(0, 16).replace('T', ' '))} 存档</small></div>
        <button data-restore="${esc(item.resource_id)}">恢复此版</button>
      </header>`,
        )
        .join('')}`
        : ''
    }
    <p role="alert" class="rec-warning" hidden></p>
  </section>`
}

function measure(file) {
  return new Promise((resolve, reject) => {
    const video = document.createElement('video')
    const url = URL.createObjectURL(file)
    const timeout = setTimeout(done, 15000)
    function done() {
      clearTimeout(timeout)
      video.onerror = video.onloadedmetadata = null
      URL.revokeObjectURL(url)
      const seconds = video.duration
      if (!video.videoWidth || !Number.isFinite(seconds) || seconds < 1 || seconds > 3600)
        reject(Error('请检查视频能否播放，并确认时长为 1 秒至 1 小时。'))
      else resolve(+seconds.toFixed(3))
    }
    video.preload = 'metadata'
    video.onerror = video.onloadedmetadata = done
    video.src = url
  })
}

// Send the File directly to the signed storage endpoint. Never use the app token here.
function transfer(upload, file, bar) {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest()
    const failed = () => reject(Error('视频未上传成功，请检查网络与直传设置后重试。'))
    request.open('PUT', upload.url)
    for (const [key, value] of Object.entries(upload.headers)) request.setRequestHeader(key, value)
    request.upload.onprogress = (e) => (bar.value = (100 * e.loaded) / file.size)
    request.timeout = 15 * 60 * 1000
    request.onerror = request.onabort = request.ontimeout = failed
    request.onload = () => (request.status >= 200 && request.status < 300 ? resolve() : failed())
    request.send(file)
  })
}

export async function manageLesson(el) {
  const q = query(el)
  el.textContent = '正在读取课程…'
  try {
    render(await api(path + '/settings'))
  } catch (err) {
    el.innerHTML = `<div class="rec-warning stack">${esc(err.message)}<button>重新加载课程</button></div>`
    q('button').onclick = () => manageLesson(el)
  }
  function render(lesson) {
    if (!el.isConnected) return
    const multi = !!lesson.clips?.length
    el.innerHTML = `<section class="panel stack">
      <header><h2>${lesson.feishu ? '飞书培训' : '当前视频'}</h2><span class="badge">课程 ${esc(lesson.version)} · 修订 ${lesson.revision}</span></header>
      <header><div><b>${esc(multi ? lesson.title : lesson.name)}</b><br><small>${moment(lesson.duration)} · ${lesson.feishu ? '' : size(lesson.size) + ' · '}${multi ? `共 ${lesson.clips.length} 段` : `视频 ${esc(lesson.resource_id.slice(0, 8))}`}</small></div>
        <button data-preview>${lesson.feishu ? '预览课程' : '预览视频'}</button></header>
      <div data-screen hidden></div>
    </section>
    ${editor(lesson)}
    ${versions(lesson)}`
    let media,
      dirty = false
    const screen = q('[data-screen]')
    const preview = q('[data-preview]')
    preview.onclick = async () => {
      screen.hidden = !screen.hidden
      if (!screen.hidden && !media) {
        if (multi) {
          preview.disabled = true
          try {
            media = await openLesson(screen)
          } catch (err) {
            screen.hidden = true
            toast(err.message)
          } finally {
            preview.disabled = false
          }
        } else {
          screen.innerHTML = movie(lesson)
          media = player(screen, lesson)
        }
      }
      if (screen.hidden) screen.querySelector('video')?.pause()
      preview.textContent = (screen.hidden ? '预览' : '收起') + (lesson.feishu ? '课程' : '视频')
    }
    const form = q('.lesson-edit')
    if (user.readOnly) {
      for (const field of form.elements) field.disabled = true
      return
    }
    async function apply(container, action, message) {
      if (el.inert) return
      const note = container.querySelector('[role=alert]')
      note.hidden = true
      el.inert = true
      try {
        const updated = await action()
        media?.close()
        toast(message)
        render(updated)
        if (el.isConnected && !el.hidden) el.scrollIntoView({ block: 'start' })
      } catch (err) {
        note.hidden = false
        note.textContent = err.message
        note.scrollIntoView({ block: 'center' })
      } finally {
        el.inert = false
      }
    }
    form.oninput = () => (dirty = true)
    form.onclick = (event) => {
      const add = event.target.closest('[data-add]')
      const remove = event.target.closest('[data-remove]')
      if (add) {
        const list = q('[data-' + add.dataset.add + ']')
        if (list.childElementCount >= 32) return toast('最多添加 32 条')
        list.insertAdjacentHTML('beforeend', add.dataset.add === 'chapters' ? chapterRow() : sectionRow())
        list.lastElementChild.querySelector('input').focus()
      } else if (remove) {
        const row = remove.parentElement
        if (row.parentElement.childElementCount <= 1) return toast('请至少保留一条')
        row.remove()
      } else return
      dirty = true
    }
    form.onsubmit = (event) => {
      event.preventDefault()
      apply(form, () => api(path + '/settings', editValues(form, lesson)), '课程已保存')
    }
    for (const btn of el.querySelectorAll('[data-restore]'))
      btn.onclick = () => {
        if (dirty) return toast('请先保存更改的课程内容。')
        if (!confirm('确定恢复此版视频及对应课程内容？当前版本会保留在历史记录里。')) return
        apply(
          btn.closest('section'),
          () => api(path + '/restore', { revision: lesson.revision, resource_id: btn.dataset.restore }),
          '已恢复课程',
        )
      }
    const replace = q('[data-replace-video]')
    if (!replace) return
    replace.onsubmit = async (event) => {
      event.preventDefault()
      if (dirty) return toast('请先保存更改的课程内容。')
      const file = replace.elements.file.files[0]
      if (
        !file ||
        !/^.+\.mp4$/i.test(file.name) ||
        file.name.length > 120 ||
        file.size < 32 ||
        file.size > 200 * 1048576
      )
        return toast('请选择 200 MB 以内的 MP4 文件，文件名最多 120 字。')
      if (!confirm(`确认发布「${file.name}」？发布后新人将看到新视频，章节需重新设置。`)) return
      const bar = replace.querySelector('progress')
      const status = replace.querySelector('[role=status]')
      const session = localStorage.token
      await apply(
        replace.closest('section'),
        async () => {
          status.textContent = '正在检查文件…'
          const duration = await measure(file)
          const upload = await api(path + '/upload', { name: file.name, size: file.size, duration })
          bar.value = 0
          bar.hidden = false
          status.textContent = '正在上传，请保持页面打开…'
          await transfer(upload, file, bar)
          if (!el.isConnected || localStorage.token !== session) throw Error('登录状态已变更，请重新上传。')
          status.textContent = '正在核对并发布视频…'
          return api(path + '/publish', { upload_id: upload.upload_id })
        },
        '已更新视频，请检查预览并设置章节',
      )
      status.textContent = ''
      bar.hidden = true
    }
  }
}
