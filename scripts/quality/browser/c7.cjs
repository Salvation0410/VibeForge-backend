const { expect } = require('./session.cjs')

// 以原始题目给定的行和金额为预期，避免依赖页面自身计算结果。
async function orders({page, click, mark, text}) {
  const rows = page.locator('tbody tr:visible').filter({has:page.getByRole('button',{name:'详情'})})
  const search = page.getByPlaceholder(/姓名/)
  const all = ['A林青已付120详情','B何雨待付80详情','C林岚已付60详情','D林青待付40详情']
  const check = async (expected, total) => {
    await mark('订单合计'+total)
    await expect.poll(async () => (await rows.allInnerTexts()).map(s => s.replace(/[\s¥￥]/g,''))).toEqual(expected)
    await expect.poll(text).toMatch(new RegExp('匹配'+expected.length+'[笔条]订单，合计'+total+'(?![0-9])'))
  }
  await check(all,300)
  await click(/^已付$/)
  await check([all[0],all[2]],180)
  await click(/^全部$/)
  await check(all,300)
  await search.fill('林')
  await check([all[0],all[2],all[3]],220)
  await click(/^待付$/)
  await check([all[3]],40)
  await search.fill('不存在')
  await check([],0)
  await expect(page.getByText('暂无订单',{exact:true})).toBeVisible()
  await click(/^重置$/)
  await expect(search).toHaveValue('')
  await check(all,300)
  await click(/^详情$/)
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText(/编号\s*A.*林青.*120.*已付/s)
  await click(/^关闭$/)
  await expect(dialog).toBeHidden()
  await click(/^待付$/)
  await check([all[1],all[3]],120)
  await click(/^详情$/,1)
  await expect(dialog).toContainText(/编号\s*D.*林青.*40.*待付/s)
  await mark('详情收款')
  await click(/^确认收款$/)
  await expect(dialog).toBeHidden()
  await check([all[1]],80)
  await click(/^重置$/)
  const paid = 'D林青已付40详情'
  await check([...all.slice(0,3),paid],300)
  await click(/^已付$/)
  await check([all[0],all[2],paid],220)
}

async function classes({page, click, mark, text}) {
  const mine = page.getByRole('link',{name:/我的报名/})
  const count = n => expect(mine).toHaveText(new RegExp('我的报名\\s*'+n+'$'))
  const field = page.getByPlaceholder(/姓名/)
  // 兼容剩余/总量和单列限额两种展示，逐课核对价格、限额和剩余数。
  const seats = async (wood, art) => {
    for (const [course, price, left] of [['木工课',50,wood],['绘画课',80,art]]) {
      await expect.poll(text).toMatch(new RegExp(course+'(?:单价'+price+'剩余名额'+left+
        '/2(?![0-9])|'+price+'/人每课限2人，剩余名额'+left+'人)'))
    }
  }
  const enroll = async (index, name, valid) => {
    await click(/^报名$/,index)
    await field.fill(name)
    await click(/^提交报名$/)
    if (valid) await expect(field).toBeHidden()
    else {
      await expect(field).toBeVisible()
      await click(/^取消$/)
    }
  }
  const fees = async (n, value) => {
    await count(n)
    await expect(page.getByRole('button',{name:'退报',exact:true})).toHaveCount(n)
    await expect.poll(text).toMatch(new RegExp('费用合计'+value+'(?![0-9])'))
  }
  await mark('空白和重复报名')
  await count(0)
  await seats(2,2)
  await enroll(0,'  ',false)
  await count(0)
  await enroll(0,' 秦山 ',true)
  await count(1)
  await enroll(0,'秦山',false)
  await count(1)
  await mark('跨课与满员')
  await enroll(1,'秦山',true)
  await enroll(0,'苏乔',true)
  await count(3)
  await seats(0,1)
  await expect(page.getByRole('button',{name:/满/})).toBeDisabled()
  await mine.click()
  await expect(page).toHaveURL(/#\/.+/)
  await fees(3,180)
  for (const item of ['秦山木工课50退报','秦山绘画课80退报','苏乔木工课50退报']) {
    await expect.poll(text).toContain(item)
  }
  await mark('取消退报')
  // 按姓名和课程定位，避免把列表顺序当作需求。
  const withdraw = page.getByText('苏乔',{exact:true}).locator('xpath=ancestor::*[.//button][1]')
  await withdraw.getByRole('button',{name:'退报',exact:true}).click()
  await click(/^取消$/)
  await fees(3,180)
  await mark('退报和释放名额')
  await withdraw.getByRole('button',{name:'退报',exact:true}).click()
  await click(/^确认退报$/)
  await fees(2,130)
  await expect(page.getByText('苏乔',{exact:true})).toHaveCount(0)
  await page.goBack()
  await seats(1,1)
  await enroll(0,'何雨',true)
  await mine.click()
  await fees(3,180)
  await expect.poll(text).toContain('何雨木工课50退报')
  await mark('清空报名')
  for (const n of [2,1,0]) {
    await click(/^退报$/)
    await click(/^确认退报$/)
    await count(n)
  }
  await expect(page.getByText(/暂无报名/).first()).toBeVisible()
}

module.exports = { orders, classes }
