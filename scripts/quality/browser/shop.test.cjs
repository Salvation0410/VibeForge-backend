const { before, after, test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { chromium, visit, fit, expect } = require('./session.cjs')

let browser
before(async () => { browser = await chromium.launch() })
after(async () => { await browser?.close() })

const source = fs.readFileSync(path.join(__dirname, 'shop.html'), 'utf8')
const script = file => ({
  body: fs.readFileSync(path.resolve(__dirname, '../node_modules', file)),
  contentType: 'application/javascript',
})
const assets = new Map([
  ['/vue.js', script('vue/dist/vue.global.prod.js')],
  ['/router.js', script('vue-router/dist/vue-router.global.prod.js')],
])
const click = (p, name) => p.getByRole('button', { name, exact:true }).click()
const link = (p, name) => p.getByRole('link', { name, exact:true }).click()

// 每个变体只改变一条业务规则。只有指定观测点的业务断言失败才算检出。
function scenario(name, mutations, exercise) {
  for (const width of [390, 1366]) {
    for (const mutation of [null, ...mutations]) {
      const [point, from, to] = mutation || []
      test([name, width, point || '正常'].join(' '), async () => {
        if (mutation) assert.equal(source.split(from).length, 2)
        const files = new Map(assets)
        files.set('/', { body: mutation ? source.replace(from, () => to) : source,
          contentType: 'text/html; charset=utf-8' })
        const run = visit(browser, width, files, async page => {
          await expect(page.getByLabel('搜索')).toBeVisible()
          await fit(page)
          await exercise(page)
          await fit(page)
        })
        if (!mutation) return run
        await assert.rejects(run, e => e instanceof assert.AssertionError &&
          e.message.split('\n')[0] === point)
      })
    }
  }
}

const names = p => p.getByRole('listitem').getByRole('link').allInnerTexts()
scenario('搜索分页', [
  ['组合', 'x.kind === this.kind', 'true'],
  ['搜索回首页', 'query(){ this.page=1 }', 'query(){}'],
  ['无匹配', 'x.name.includes(this.query)', "this.query==='乌龙' || x.name.includes(this.query)"],
], async p => {
  const search = p.getByLabel('搜索')
  await click(p, '下一页')
  assert.deepEqual(await names(p), ['红茶','白桃茶'])
  await search.fill('白')
  assert.deepEqual(await names(p), ['白茶','白瓷杯'], '搜索回首页')
  await p.getByLabel('类别').selectOption('茶')
  assert.deepEqual(await names(p), ['白茶','白桃茶'], '组合')
  await search.fill('乌龙')
  assert.deepEqual(await names(p), [], '无匹配')
  await expect(p.getByText('暂无结果')).toBeVisible()
  await search.clear()
  assert.deepEqual(await names(p), ['白茶','红茶'])
  await search.fill('红')
  await click(p, '重置')
  await expect(search).toHaveValue('')
  await expect(p.getByLabel('类别')).toHaveValue('')
  assert.deepEqual(await names(p), ['白茶','白瓷杯'])
  await expect(p.getByText('共 4 项')).toBeVisible()
})

scenario('表单', [
  ['拒绝空白', 'if (!this.draft.trim()) return', ''],
  ['新增', 'items.unshift', 'items.push'],
  ['删除目标', 'items.indexOf(this.target)', '1'],
  ['取消保留', '@click="$refs.confirm.close()"', '@click="remove"'],
], async p => {
  const field = p.getByLabel('名称')
  const submit = async value => { await field.fill(value); await click(p,'保存') }
  await submit('')
  await expect(p.locator('input:invalid')).toBeVisible()
  await submit('  ')
  assert.deepEqual(await names(p), ['白茶','白瓷杯'], '拒绝空白')
  await submit(' 绿茶 ')
  assert.deepEqual(await names(p), ['绿茶','白茶'], '新增')
  await expect(p.getByText('共 5 项')).toBeVisible()
  const row = name => p.getByRole('listitem').filter({hasText:name})
  await click(row('绿茶'), '编辑')
  await expect(field).toHaveValue('绿茶')
  await submit('龙井')
  assert.deepEqual(await names(p), ['龙井','白茶'])
  for (const action of ['取消','确认']) {
    await click(row('龙井'), '删除')
    const dialog = p.getByRole('dialog')
    await expect(dialog).toContainText('龙井')
    await fit(p)
    await click(dialog, action)
    await expect(dialog).toBeHidden()
    if (action === '取消') assert.deepEqual(await names(p), ['龙井','白茶'], '取消保留')
  }
  assert.deepEqual(await names(p), ['白茶','白瓷杯'], '删除目标')
  await expect(p.getByText('共 4 项')).toBeVisible()
})

scenario('路由与购物车', [
  ['跨页收藏', 'saved.push(item)', "saved.push({name:'红茶'})"],
  ['满减边界', 'total>=100', 'total>100'],
  ['运费', 'total<80', 'total<50'],
], async p => {
  if (p.viewportSize().width === 390) {
    await expect(p.getByRole('navigation')).toBeHidden()
    await p.getByRole('button',{name:'菜单'}).tap()
  }
  await expect(p.getByRole('navigation')).toBeVisible()
  await link(p,'购物车')
  const amount = () => p.locator('main output').innerText()
  assert.equal(await amount(),'原价 0，实付 0')
  await link(p,'商品')
  await link(p,'白茶')
  await expect(p).toHaveURL(/\/detail\/1$/)
  await expect(p.getByRole('heading')).toHaveText('白茶 30 元')
  await click(p,'收藏')
  await click(p,'加购')
  await click(p,'加购')
  await p.goBack()
  await expect(p.getByLabel('搜索')).toBeVisible()
  await link(p,'收藏')
  assert.equal(await p.locator('main').innerText(),'白茶','跨页收藏')
  await link(p,'购物车')
  assert.equal(await amount(),'原价 60，实付 68','运费')
  await link(p,'商品')
  await link(p,'白瓷杯')
  await click(p,'加购')
  await link(p,'购物车')
  await expect(p.getByText('已选 3 件')).toBeVisible()
  await expect(p.locator('main p')).toHaveText(['白茶','白茶','白瓷杯'])
  assert.equal(await amount(),'原价 100，实付 85','满减边界')
})

scenario('日期统计', [
  ['并列', '.map(d=>d[0])', '.slice(0,1).map(d=>d[0])'],
  ['日期联动', 'from.value<=day', 'true'],
], async p => {
  const report = p.getByRole('heading')
  await expect(report).not.toBeInViewport()
  await link(p,'查看统计')
  await expect(report).toBeInViewport()
  assert.equal(await report.innerText(),'合计 19，峰值 2026-01-01、2026-01-02','并列')
  await p.getByLabel('开始日期').fill('2026-01-02')
  assert.equal(await report.innerText(),'合计 11，峰值 2026-01-02','日期联动')
  await p.getByLabel('结束日期').fill('2026-01-02')
  assert.equal(await report.innerText(),'合计 8，峰值 2026-01-02')
  await p.getByLabel('开始日期').fill('2026-01-04')
  await p.getByLabel('结束日期').fill('2026-01-05')
  assert.equal(await report.innerText(),'合计 0，峰值 无')
})

test('390 拒绝菜单展开后导航仍不可见', async () => {
  const files = new Map(assets)
  files.set('/', { body: source.replace('open=!open', 'open=false'), contentType: 'text/html; charset=utf-8' })
  await assert.rejects(visit(browser, 390, files, async page => {
    await page.getByRole('button', { name:'菜单' }).tap()
    assert.equal(await page.getByRole('navigation').isVisible(), true, '菜单展开')
  }), e => e instanceof assert.AssertionError && e.message.startsWith('菜单展开'))
})
