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

test('390 区分表格局部滚动和根页面溢出', async () => {
  const table = shrink => fixture(`<!DOCTYPE html>
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <body style="margin:0;display:grid">
      <section style="min-width:${shrink}"><div style="overflow-x:auto">
        <table style="width:460px"><tr><td>订单</td><td><button onclick="this.innerText='完成'">查看</button></td></tr></table>
      </div></section>
    </body>`)
  const inspect = async page => {
    await fit(page)
    await button(page,'查看').tap()
    await expect(button(page,'完成')).toBeVisible()
  }
  await visit(browser,390,table('0'),inspect)
  await assert.rejects(visit(browser,390,table('auto'),inspect), e =>
    e instanceof assert.AssertionError && e.message.startsWith('根页面宽度') && e.actual[1] > 390)
})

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
