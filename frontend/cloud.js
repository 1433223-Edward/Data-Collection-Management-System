import { api, request, esc, today, options, download, user, can } from './ui.js'
import { showNewcomers } from './newcomers.js'

const offset = (n) => new Date(Date.parse(today()) + n * 86400000).toISOString().slice(0, 10)
const label = (b) => `#${b.id}　${b.start} 至 ${b.end} · ${b.basis === 'captured' ? '采集日' : '上传日'}`
const periods = {
  今天: () => [today(), today()],
  昨天: () => [offset(-1), offset(-1)],
  '近 7 天': () => [offset(-6), today()],
  '近 14 天': () => [offset(-13), today()],
  '近 30 天': () => [offset(-29), today()],
  本月: () => [today().slice(0, 8) + '01', today()],
}
const fmt = (stamp) =>
  new Date(stamp).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false })
export async function cloudWorkspace(el, showSnapshot, names) {
  const operating = !!user.cloudScene
  const viewOnly = user.readOnly && !(operating && can('cloud_sync'))
  const destination = user.role === 'lead' ? '#tasks' : '#overview'
  const destinationTitle = user.role === 'lead' ? '任务进度' : '运营总览'
  let runId = 0
  const q = (s) => el.querySelector(s)
  function signIn(msg = '') {
    ++runId
    el.innerHTML = `<section class="panel cloud-login"><div class="stack"><span class="cloud-label">XData　/　预发布环境</span>
    <h2>登录云平台</h2><p class="muted">使用开通统计权限的 XData 账号。${viewOnly ? '当前账号只读，登录后可以查看已同步的历史批次。' : '登录后选择日期，点击「拉取并分析」才会同步新数据。'}</p>
    <form id="cloud-login" autocomplete="off" class="stack"><label>云平台账号<input required maxlength="256" name="username" autocomplete="off" placeholder="请输入预发布账号"></label>
    <label>云平台密码<input required maxlength="1024" type="password" name="password" autocomplete="off" placeholder="仅用于本次登录"></label>
    <div role="alert" class="cloud-error">${esc(msg)}</div><button class="primary">登录并获取场景</button></form>
    <small>连接 kyklos.staging.ixsparkai.com<br>DCMS 不保存云平台密码。闲置 30 分钟或退出 DCMS 后需重新登录。</small></div>
    <aside class="stack"><h2>按采集日或上传日分析</h2>
    ${
      viewOnly
        ? '<small>拉取和同步由有编辑权限的同事操作。</small><a class="btn" href="#overview">查看运营总览</a>'
        : operating
          ? `<div><b>已同步数据</b><p>查看已同步的产出无需重新登录云平台。</p><a class="btn primary" href="${destination}">查看${destinationTitle}</a></div><div><b>更新数据</b><p>按采集日拉取并对账后，最新结果自动更新总览和分析。上传日仅用于对照。</p></div>`
          : `    <div><b>拉取并分析</b><p>选择日期，核对任务、采集员、设备和筛选员数据。报表单独保存，不影响演示成绩与工资。</p></div>
    <div><b>合并 CSV</b><p>多个日期的明细放在一个文件里，保留日期列。</p></div>
    <div><b>每天一个 CSV</b><p>把每天的文件打包成 ZIP，一次下载整个区间。</p></div>`
    }</aside></section>`
    q('form').onsubmit = async (e) => {
      e.preventDefault()
      const btn = e.submitter,
        form = e.target,
        err = q('[role=alert]')
      btn.disabled = true
      btn.textContent = '正在验证权限…'
      err.textContent = ''
      const credentials = Object.fromEntries(new FormData(form))
      form.elements.password.value = ''
      try {
        const result = await api('/cloud/login', credentials)
        if (el.isConnected) await workspace(result.scenes)
      } catch (e) {
        if (err.isConnected) err.textContent = e.message
        else signIn(e.message)
      } finally {
        btn.disabled = false
        btn.textContent = '登录并获取场景'
      }
    }
  }
  async function workspace(scenes) {
    if (!scenes.length) return signIn()
    el.innerHTML = `<section class="panel stack cloud-ops">
    <header><div class="toolbar"><h2>XData</h2><span class="badge">预发布已连接</span><select aria-label="授权场景" id="scene">${options(Object.fromEntries(scenes.map((s) => [s.id, s.name + ' · #' + s.id])))}</select></div><button id="disconnect">退出云平台</button></header>
    <div class="toolbar"><b>北京时间 · 今天 ${today()}</b><small id="last-capture"></small></div>
    <form id="cloud-span" class="stack">
    <div class="toolbar" id="periods">${Object.keys(periods)
      .map((s) => `<button type="button">${s}</button>`)
      .join('')}</div>
    <div class="cloud-fields"><label>开始日期<input name="start" type="date" required value="${offset(-1)}"></label><label>结束日期<input name="end" type="date" required value="${offset(-1)}"></label>
    <label>日期口径<select name="basis"><option value="captured">采集日</option><option value="uploaded">上传日</option></select></label>
    <button class="primary" id="sync-cloud">拉取并分析</button></div>
    <small id="range-note"></small>
    ${operating && user.fieldSite ? `<small>总览和工资按${esc(user.fieldSite)}正式名单统计。${can('newcomers') || can('manage') ? '选择「采集日」可查看现场新人。' : ''}</small>` : ''}
    ${
      operating
        ? `<a href="${destination}">查看已同步的${destinationTitle} →</a>`
        : `<div class="cloud-export stack"><header><h3>下载云端原表</h3><small>可直接下载，无需先拉取</small></header>
    <div class="cloud-fields">
    <label>报表<select name="kind">${options(names, 'collectors')}</select></label>
    <label>文件格式<select name="format"><option value="csv">合并为一个 CSV</option><option value="zip">每天一个 CSV（ZIP）</option></select></label>
    <label>统计截止<select name="cut"><option value="latest">云端最新</option><option value="batch" disabled>当前批次</option></select></label>
    <button id="cloud-download">下载 CSV</button></div><small id="export-note"></small></div>`
    }</form>
    <div role="status" aria-live="polite"></div></section>
    <section class="stack" id="stored"></section>`
    const f = q('form'),
      v = f.elements,
      stored = q('#stored'),
      scene = q('#scene'),
      msg = q('[role=status]')
    let batch = null,
      working = false
    const path = () => '/cloud/' + scene.value
    function note() {
      if (viewOnly) return
      let n = 1 + (Date.parse(v.end.value) - Date.parse(v.start.value)) / 86400000
      const fits =
        batch &&
        v.start.value >= batch.start &&
        v.end.value <= batch.end &&
        v.basis.value === batch.basis
      if (!operating) {
        v.cut.options[1].disabled = !fits
        if (!fits) v.cut.value = 'latest'
        v.cut.options[1].textContent = batch ? '批次 #' + batch.id + ' 截止时间' : '当前批次'
      }
      q('#range-note').textContent =
        (n > 0 ? '共 ' + n + ' 天 · 北京时间，含首尾日期。' : '请检查日期。') +
        (operating
          ? ' 每批最多 31 天。采集日拉取后更新运营指标，上传日只做对照。'
          : ' 分析每批最多 31 天，报表单独保存，不写入成绩。')
      if (!operating) {
        const zip = v.format.value === 'zip'
        q('#cloud-download').textContent = zip ? '下载 ZIP' : '下载 CSV'
        q('#export-note').textContent =
          (v.kind.value === 'screeners' ? '筛选员按筛选和抽检事件日统计。' : '') +
          (zip ? '每日独立文件，含无数据日期。' : '按日期保留明细。') +
          (v.kind.value === 'contributions' ? '贡献表仅含明细。' : '原表含合计行，汇总时请排除。') +
          (v.cut.value === 'batch' ? ' 截至 ' + fmt(batch.cutoff) + '。' : ' 使用下载时的最新数据。')
      }
      for (const btn of q('#periods').children) {
        const [a, b] = periods[btn.textContent]()
        btn.classList.toggle('active', v.start.value === a && v.end.value === b)
      }
      return n
    }
    function message(text, bad = false) {
      msg.textContent = text
      msg.className = bad ? 'cloud-error' : 'muted'
    }
    async function busy(text, fn) {
      if (working) return
      working = true
      const id = ++runId
      message(text)
      let controls = [
        ...el.querySelectorAll('.cloud-ops button,.cloud-ops select,.cloud-ops input,#history'),
      ]
      controls.forEach((x) => (x.disabled = true))
      try {
        await fn()
        if (msg.textContent === text) message('')
      } catch (e) {
        if (e.status === 428) signIn(e.message)
        else message(e.message, true)
      } finally {
        working = false
        if (id === runId) controls.forEach((x) => (x.disabled = false))
      }
    }
    async function show(list, id, fill) {
      batch = list.find((x) => x.id === +id) || list[0] || null
      if (!batch) {
        stored.innerHTML = `<section class="panel empty">当前场景暂无本地批次。${viewOnly ? '' : '请选择日期后拉取。'}</section>`
        note()
        return
      }
      if (fill && !viewOnly) {
        v.start.value = batch.start
        v.end.value = batch.end
        v.basis.value = batch.basis
        if (!operating) {
          v.cut.options[1].disabled = false
          v.cut.value = 'batch'
        }
      }
      note()
      stored.innerHTML = `<div class="toolbar"><h2>历史批次</h2><select aria-label="历史批次" id="history">${list.map((x) => `<option value="${x.id}" ${x.id === batch.id ? 'selected' : ''}>${esc(label(x))}</option>`).join('')}</select><small>该批数据截至 ${esc(fmt(batch.cutoff))}（北京时间）</small></div><div class="stack" id="report">读取已核验快照…</div>`
      q('#history').onchange = (e) => busy('正在读取快照…', () => show(list, e.target.value, !operating))
      const box = q('#report')
      try {
        const data = await api(path() + '/batch/' + batch.id)
        if (!box.isConnected) return
        if (data.fieldSite) {
          const hours = (v) => (v == null ? '—' : v.toFixed(2) + ' h')
          box.innerHTML = `<section class="panel stack"><h2>${esc(data.fieldSite)} · 本批次</h2>
            <div class="meters">${[
              ['严格有效产出', hours(data.strict)],
              ['上传时长', hours(data.uploaded)],
              ['有记录的成员', data.people + ' 人'],
              ['待筛选', data.pending + ' 条'],
            ]
              .map(([k, v]) => `<div class="metric"><small>${k}</small><strong>${v}</strong></div>`)
              .join('')}</div>
            <small>以上仅统计正式名单内的账号。总览按采集日取最新批次，历史批次的审核结果可能有变化。</small>
            <div class="toolbar"><a href="${destination}">${destinationTitle} →</a><a href="#users">人员管理 →</a></div></section>`
          if (data.newcomers) {
            const panel = document.createElement('section')
            panel.className = 'panel stack'
            box.append(panel)
            showNewcomers(panel, data.newcomers)
          }
        } else showSnapshot(box, data, batch, false, true)
      } catch (e) {
        box.textContent = '当前批次读取失败'
        throw e
      }
    }
    async function history(id) {
      stored.innerHTML = ''
      batch = null
      note()
      const list = await api(path() + '/history')
      const latest = list
        .filter((b) => b.basis === 'captured' && b.status === '已对账' && !b.error && b.end <= today())
        .sort((a, b) => b.end.localeCompare(a.end) || Date.parse(b.cutoff) - Date.parse(a.cutoff))[0]
      q('#last-capture').textContent = latest
        ? '最近保存的采集日为 ' + latest.end + (latest.end === today() ? '，可再次拉取今天的数据。' : '。')
        : '暂无按采集日保存的批次。'
      if (operating && !viewOnly && !id) {
        // Re-fetch an unfinished last day, then continue through today (31-day limit).
        const cutoffDay = latest && new Date(Date.parse(latest.cutoff) + 8 * 3600000).toISOString().slice(0, 10)
        const next = latest && cutoffDay > latest.end
          ? new Date(Date.parse(latest.end) + 86400000).toISOString().slice(0, 10)
          : latest?.end || today()
        v.start.value = next < offset(-30) ? offset(-30) : next > today() ? today() : next
        v.end.value = today()
        v.basis.value = 'captured'
        if (next < offset(-30)) q('#last-capture').textContent += '已选最近 31 天，更早日期需分批补拉。'
      }
      await show(list, id, !operating)
    }
    scene.onchange = () => busy('正在核对场景授权…', () => history())
    q('#disconnect').onclick = () =>
      busy('退出中…', async () => {
        await api('/cloud/logout', {})
        signIn()
      })
    if (viewOnly) {
      const note = document.createElement('small')
      note.textContent = '当前账号只读，可查阅历史批次。请联系有云端同步权限的同事拉取新数据。'
      f.replaceWith(note)
      return busy('正在读取本地批次…', () => history())
    }
    for (const b of q('#periods').children)
      b.onclick = () => {
        ;[v.start.value, v.end.value] = periods[b.textContent]()
        note()
      }
    f.onchange = note
    f.onsubmit = async (e) => {
      e.preventDefault()
      const n = note(),
        dl = !operating && e.submitter?.id === 'cloud-download'
      if (!(n >= 1 && n <= (dl ? 3660 : 31)))
        return message('请选择 1 至 ' + (dl ? 3660 : 31) + ' 个自然日', true)
      const range = { start: v.start.value, end: v.end.value, basis: v.basis.value }
      if (dl) {
        const kind = v.kind.value,
          daily = v.format.value === 'zip',
          bid = v.cut.value === 'batch' ? batch.id : null
        return busy('正在生成文件…', async () => {
          const r = await request(path() + '/export', { ...range, kind, daily, batch: bid })
          const name = `scene-${scene.value}-${kind}-${kind === 'screeners' ? 'screened' : range.basis}-${range.start}-${range.end}.${daily ? 'zip' : 'csv'}`
          download(name, await r.blob())
          message('已开始下载 ' + name)
        })
      }
      return busy('正在逐任务拉取并核对时长，请保持页面打开…', async () => {
        const result = await api(path() + '/sync', range)
        await history(result.id)
        message(result.duplicate ? '数据未变，已打开原批次。' : '已核对并保存批次 #' + result.id + '。')
      })
    }
    await busy('正在读取本地批次…', () => history())
  }
  el.innerHTML = '<section class="loading">正在核对云端会话…</section>'
  try {
    const { scenes } = await api('/cloud/status')
    if (el.isConnected) await workspace(scenes)
  } catch (e) {
    signIn(e.message)
  }
}
