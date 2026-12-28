import { api, esc, modal, toast } from './ui.js'

const hours = (ms) => ms == null ? '时长待核对' : (ms / 3600000).toFixed(2) + ' 小时'

export function showNewcomers(panel, people, searching = false) {
  const pending = people.filter((p) => !p.name).length
  panel.innerHTML = `<div class="toolbar"><h3>河南现场 · 新人名单</h3>
    <span class="badge">待补姓名 ${pending} 人</span><small>已补 ${people.length - pending} 人</small></div>
    <small>仅显示所选日期内在现场设备上有采集记录、尚未进入正式名单的拼音账号。采集天数与签到分开统计，补录姓名不会改动工资。</small>
    ${people.length ? '<div class="newcomer-list"></div>' : '<small>' + (searching ? '没有匹配的新人。' : '本期没有符合条件的新人。') + '</small>'}`
  const list = panel.querySelector('.newcomer-list')
  if (!list) return
  for (const person of people) {
    const item = document.createElement('div')
    item.className = 'newcomer-item'
    list.append(item)
    const draw = () => {
      const { name, account, days } = person
      const count = days.reduce((n, d) => n + d.count, 0)
      item.innerHTML = `<details>
        <summary><b>${esc(name || account)}</b> ${name ? '<small>' + esc(account) + '</small>' : ''}
          <span>采集 ${days.length} 天 · ${count} 条</span> <small>最近 ${esc(days[0].day)} · 展开明细</small>
        </summary>
        ${days.map((d) => `<div class="toolbar">
          <b>${esc(d.day)}</b><span>${esc(d.devices.join('、'))}</span>
          <span>上传 ${d.count} 条 · ${hours(d.uploaded)}</span><span>严格通过 ${hours(d.strict)}</span>
        </div>`).join('')}</details>
        <button type="button">${name ? '更正姓名' : '补录姓名'}</button>`
      item.querySelector('button').onclick = () => {
        const box = modal(name ? '更正新人姓名' : '补录新人姓名', `<form class="stack">
          <div>河南现场 · <b>${esc(account)}</b></div>
          <label>姓名<input name="person" required maxlength="60" value="${esc(name)}" autocomplete="off"></label>
          <small>仅更新新人名单。正式名单录入该账号后，系统自动采用正式姓名。</small>
          <button class="primary">保存姓名</button></form>`)
        box.querySelector('input').focus()
        box.querySelector('form').onsubmit = async (event) => {
          event.preventDefault()
          const form = event.target
          const save = form.querySelector('button')
          save.disabled = true
          try {
            const result = await api('/roster/newcomer', {
              account, previous: name, day: days[0].day, name: form.elements.person.value,
            })
            person.name = result.name
            box.close()
            draw()
            const left = people.filter((p) => !p.name).length
            panel.querySelector('.badge').textContent = '待补姓名 ' + left + ' 人'
            panel.querySelector('.badge + small').textContent = '已补 ' + (people.length - left) + ' 人'
            toast('新人姓名已保存')
          } catch (err) {
            toast(err.message)
          } finally {
            save.disabled = false
          }
        }
      }
    }
    draw()
  }
}
