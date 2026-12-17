export const user = {}
export const can = (k) => !!user.permissions?.includes(k)
export const today = () => new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10)
export const esc = (v) =>
  String(v ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;')
export const options = (o, selected) =>
  Object.entries(o)
    .map(
      ([v, l]) =>
        `<option value="${esc(v)}" ${String(selected) === v ? 'selected' : ''}>${esc(l)}</option>`,
    )
    .join('')
export const refresh = () => window.dispatchEvent(new Event('reloadpage'))
export function toast(message) {
  document.querySelectorAll('.toast').forEach((old) => old.remove())
  let n = document.createElement('div')
  n.className = 'toast'
  n.textContent = message
  ;(document.querySelector('dialog[open]:last-of-type') || document.body).append(n)
  setTimeout(() => n.remove(), 3600)
}
window.addEventListener('unhandledrejection', (e) => toast(e.reason.message || e.reason))
export async function request(path, data) {
  const headers = {},
    body = data instanceof FormData ? data : JSON.stringify(data)
  if (body && typeof body === 'string') headers['Content-Type'] = 'application/json'
  if (localStorage.token) headers.Authorization = 'Bearer ' + localStorage.token
  let r
  try {
    r = await fetch('/api/v1' + path, { method: data === undefined ? 'GET' : 'POST', headers, body })
  } catch {
    throw Error('网络连接中断，请检查后重试')
  }
  if (r.status === 401 && path != '/auth/login') {
    delete localStorage.token
    location.hash = 'login'
  }
  if (!r.ok)
    throw Object.assign(Error((await r.json().catch(() => null))?.detail || '操作失败，请重试'), {
      status: r.status,
    })
  return r
}
export async function api(path, data) {
  let r = await request(path, data)
  return r.status === 204 ? null : r.json()
}
export function download(name, blob) {
  let a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = name
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 10000)
}
export function modal(title, html) {
  let d = document.createElement('dialog')
  d.innerHTML = `<header><h2>${esc(title)}</h2><button type="button" aria-label="关闭">×</button></header><section>${html}</section>`
  document.body.append(d)
  d.querySelector('button').onclick = () => d.close()
  d.onclose = () => d.remove()
  d.showModal()
  let b = d.querySelector('section')
  b.close = () => d.close()
  return b
}
export function form(title, fields, submit, init = {}) {
  let h = Object.entries(fields)
    .map(([key, f]) => {
      let [label, type = 'text'] = Array.isArray(f) ? f : [f],
        v = init[key] ?? '',
        a = `name="${esc(key)}" ${label.endsWith('?') || type === 'checkbox' ? '' : 'required'}`
      return `<label>${esc(label.replace(/\?$/, ''))}${typeof type === 'object' ? `<select ${a}>${options(type, v)}</select>` : type === 'textarea' ? `<textarea ${a}>${esc(v)}</textarea>` : `<input ${a} type="${type}" ${type === 'checkbox' && Number(v) ? 'checked' : ''} step="any" value="${esc(v)}">`}</label>`
    })
    .join('')
  let b = modal(title, `<form class="stack">${h}<button class="primary">确认提交</button></form>`)
  b.querySelector('form').onsubmit = async (e) => {
    e.preventDefault()
    let data = {},
      btn = e.submitter
    for (let i of e.target.elements)
      if (i.name)
        data[i.name] =
          i.type === 'checkbox' ? i.checked : i.type === 'number' && i.value !== '' ? +i.value : i.value
    btn.disabled = true
    try {
      await submit(data)
      b.close()
      toast('已保存')
      refresh()
    } finally {
      btn.disabled = false
    }
  }
  return b
}
export function table(el, rows, columns, actions, onAction, bulk) {
  let keys = Object.keys(columns),
    label = (k) => (Array.isArray(columns[k]) ? columns[k][0] : columns[k]),
    page = 0,
    size = 12,
    order,
    dir = 1,
    list
  el.innerHTML = `<div class="toolbar"><div class="grow"></div>${Object.keys(bulk || {})
    .map((k) => `<button data-bulk="${esc(k)}">${esc(k)}</button>`)
    .join(
      '',
    )}<button data-export>导出 CSV</button></div><div class="scroll"><table><thead><tr>${keys.map((k) => `<th data-key="${esc(k)}">${esc(label(k))} ↕</th>`).join('')}${actions ? '<th>操作</th>' : ''}</tr></thead><tbody></tbody></table></div><footer></footer>`
  const body = el.querySelector('tbody'),
    foot = el.querySelector('footer')
  function render() {
    list = [...rows]
    if (order)
      list.sort(
        (a, b) =>
          dir * String(a[order] ?? '').localeCompare(String(b[order] ?? ''), 'zh', { numeric: true }),
      )
    let part = list.slice(page * size, (page + 1) * size)
    body.innerHTML =
      part
        .map(
          (r, i) =>
            `<tr data-idx="${i}">${keys.map((k) => `<td>${Array.isArray(columns[k]) ? columns[k][1](r) : esc(r[k] ?? '—')}</td>`).join('')}${actions ? `<td>${actions(r)}</td>` : ''}</tr>`,
        )
        .join('') ||
      `<tr><td colspan="${keys.length + Number(!!actions)}" class="empty">暂无记录</td></tr>`
    body.onclick = async (e) => {
      let tr = e.target.closest('tr'),
        btn = e.target.closest('[data-act]')
      if (!tr) return
      let r = part[tr.dataset.idx]
      if (btn) {
        btn.disabled = true
        try {
          await onAction(btn.dataset.act, r)
        } finally {
          btn.disabled = false
        }
      }
    }
    foot.innerHTML = `共 ${list.length} 条 <button ${page ? '' : 'disabled'}>上一页</button> ${page + 1} / ${Math.ceil(list.length / size) || 1} <button ${(page + 1) * size >= list.length ? 'disabled' : ''}>下一页</button>`
    foot.firstElementChild.onclick = () => {
      page--
      render()
    }
    foot.lastElementChild.onclick = () => {
      page++
      render()
    }
  }
  el.querySelectorAll('th[data-key]').forEach(
    (n) =>
      (n.onclick = () => {
        dir = order === n.dataset.key ? -dir : 1
        order = n.dataset.key
        render()
      }),
  )
  el.querySelectorAll('[data-bulk]').forEach(
    (n) =>
      (n.onclick = () => {
        if (!list.length) return toast('暂无可操作的记录')
        const box = modal(
          n.dataset.bulk,
          `<div class="stack"><small>点击记录选择或取消，可多选。</small><div class="stack" data-targets>${list.map((row, i) => `<button data-row="${i}" aria-pressed="false">${esc([row.id, row.day, row.name, row.username, row.device, row.time, row.status].filter(Boolean).join(' · '))}</button>`).join('')}</div><button data-submit class="primary" disabled>确认操作</button></div>`,
        )
        const picked = new Set(),
          submit = box.querySelector('[data-submit]')
        box.querySelector('[data-targets]').onclick = (e) => {
          const btn = e.target.closest('[data-row]')
          if (!btn) return
          const item = list[btn.dataset.row]
          if (!picked.delete(item)) picked.add(item)
          btn.setAttribute('aria-pressed', String(picked.has(item)))
          btn.classList.toggle('primary', picked.has(item))
          submit.disabled = !picked.size
          submit.textContent = '确认操作 · ' + picked.size + ' 条'
        }
        submit.onclick = async () => {
          box.inert = true
          try {
            await bulk[n.dataset.bulk]([...picked])
            box.close()
            refresh()
          } finally {
            box.inert = false
          }
        }
      }),
  )
  el.querySelector('[data-export]').onclick = () => {
    let cell = (v) =>
      '"' +
      String(v ?? '')
        .replace(/^[=+@\-\t\r]/, (m) => "'" + m)
        .replaceAll('"', '""') +
      '"'
    download(
      'DCMS-' + today() + '.csv',
      new Blob(
        [
          '\ufeff' +
            [keys.map(label), ...list.map((r) => keys.map((k) => r[k]))]
              .map((r) => r.map(cell).join(','))
              .join('\r\n'),
        ],
        { type: 'text/csv' },
      ),
    )
  }
  render()
}
