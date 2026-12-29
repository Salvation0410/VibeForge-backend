const { before, after, test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { chromium, visit, fit, expect } = require('./session.cjs')

let browser
before(async () => { browser = await chromium.launch() })
after(async () => { await browser?.close() })

const html = name => fs.readFileSync(path.join(__dirname, name + '.html'), 'utf8')
const fixture = body => new Map([['/', { body, contentType: 'text/html; charset=utf-8' }]])
const button = (page, name) => page.getByRole('button', { name, exact: true })

async function orders(page) {
  const rows = page.getByRole('list', { name: '订单' }).getByRole('listitem')
  const all = ['A 已付', 'B 待付', 'C 已付']
  await expect(rows).toHaveText(all)
  await button(page, '已付').click()
  await fit(page)
  // 同步夹具在点击处理器内完成重绘。先留存中间结果，反例也要走完恢复操作。
  const paid = await rows.allInnerTexts()
  await button(page, '全部').click()
  await expect(rows).toHaveText(all)
  assert.deepEqual(paid, ['A 已付', 'C 已付'], '已付订单明细')
}

for (const width of [390, 1366]) {
  test('R15 订单筛选和恢复 ' + width, async () => {
    await visit(browser, width, fixture(html('orders')), orders)
  })
  test('R15 拒绝只切换按钮的实现 ' + width, async () => {
    const broken = html('orders').replace('order.endsWith(filter)', 'true')
    await assert.rejects(visit(browser, width, fixture(broken), orders), error =>
      error instanceof assert.AssertionError && error.message.startsWith('已付订单明细') &&
      error.actual.join() === 'A 已付,B 待付,C 已付')
  })
}
