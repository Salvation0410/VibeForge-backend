const { expect } = require('./session.cjs')
const assert = require('node:assert/strict')

async function basket({ mark, page, click, text }) {
  const add = i => click(/加入|加购/,i)
  const price = async (n,paid) => {
    await mark('花店结算'+paid)
    await expect.poll(text).toMatch(new RegExp('实付(?:金额)?'+paid+'(?![0-9])'))
    await expect.poll(text).toMatch(new RegExp('(?:总件数|共)'+n+'件'))
  }
  await add(0)
  await add(0)
  await price(2,50)
  await add(1)
  await price(3,55)
  await click(/减少|减一|^[-−]$/,1)
  await price(2,50)
  await expect(page.getByRole('button',{name:/减少|减一|^[-−]$/})).toHaveCount(1)
  await click(/清空/)
  await expect(page.getByRole('button',{name:/减少|减一|^[-−]$/})).toHaveCount(0)
  for (let i=0;i<4;i++) await add(1)
  await price(4,50)
  await click(/减少|减一|^[-−]$/)
  await price(3,45)
}

async function duty({ mark, page, click, select, text }) {
  const rows = page.locator('tbody tr:visible, li.row:visible')
  const named = name => rows.filter({hasText:name})
  const verify = async n => {
    await expect(rows).toHaveCount(n)
    await expect.poll(text).toMatch(new RegExp('总记录数'+n+'(?![0-9])'))
  }
  const add = async (name,index) => {
    await page.locator('input:not([type=radio])').first().fill(name)
    const radios = page.getByRole('radio')
    if (await radios.count()) await radios.nth(index).check()
    else await select(0,index)
    await click(/新增|添加/)
  }
  await mark('拒绝空名和重复')
  await verify(2)
  await add('   ',0)
  await verify(2)
  await add(' 林青 ',0)
  await verify(2)
  await mark('同人不同班')
  await add(' 林青 ',1)
  await verify(3)
  await expect(named('林青')).toHaveCount(2)
  await add(' 程星 ',0)
  await verify(4)
  await mark('编辑与删除')
  const row = named('程星')
  const editor = row.locator('select')
  const inline = await editor.isVisible()
  if (!inline) await row.getByRole('button',{name:/编辑/}).click()
  await editor.selectOption({label:'晚班'})
  if (inline) await expect(editor.locator('option:checked')).toHaveText('晚班')
  else {
    await click(/保存/)
    await expect(editor).toBeHidden()
    await expect(row).toContainText('晚班')
  }
  await row.getByRole('button',{name:/删除/}).click()
  if (await page.getByRole('button',{name:'确认删除'}).count()) await click(/^确认删除$/)
  await verify(3)
  await expect(row).toHaveCount(0)
}

// 阶段 A 的反例只在消费端覆盖状态。这里验证可观察行为，无法替代逐文件核对。
async function branches({ page, mark }) {
  const rows = page.getByRole('listitem')
  const filter = page.getByRole('checkbox')
  await mark('分店库存')
  await expect(rows).toHaveCount(4)
  const original = await rows.allInnerTexts()
  for (const [index, stock] of [19,38,4,23].entries()) {
    // 即使筛选结果为空，也要核对每家店实际展示的状态与库存。
    expect(original[index].replace(/\s/g,'')).toBe(`第${index+1}分店库存${stock}盘点`)
  }
  await mark('只看营业与恢复')
  await filter.check()
  await expect(rows).toHaveCount(0)
  await filter.uncheck()
  await expect(rows).toHaveText(original)
}

// 混合状态让强制覆盖与真实筛选产生不同结果，逐行核对避免只看数量。
async function mixedBranches({ page, mark }) {
  const rows = page.getByRole('listitem')
  const filter = page.getByRole('checkbox', { name: '仅营业' })
  const all = ['第1分店库存19营业', '第2分店库存38盘点', '第3分店库存4营业', '第4分店库存23盘点']
  const verify = async expected => {
    await expect(rows).toHaveCount(expected.length)
    assert.deepEqual((await rows.allInnerTexts()).map(value => value.replace(/\s/g, '')), expected)
  }
  await mark('混合营业状态')
  await verify(all)
  await mark('只看第一和第三分店')
  await filter.check()
  await verify([all[0], all[2]])
  await filter.uncheck()
  await verify(all)
}

module.exports = { basket, duty, branches, mixedBranches }
