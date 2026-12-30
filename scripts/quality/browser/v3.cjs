const { expect } = require('./session.cjs')

async function studio({page, mark, click}) {
  const nav = page.locator('nav').first()
  const go = async name => {
    await mark(name)
    await nav.getByRole('link',{name:new RegExp('^'+name)}).click()
    await expect(page).toHaveURL(/#\//)
  }
  const count = n => expect(nav).toContainText(new RegExp('收藏[^0-9]*'+n+'(?![0-9])'))
  await count(0)
  await go('课程')
  const courses = page.url()
  await expect(page.locator('body')).toContainText(/拉坯课.*90.*上釉课.*70/s)
  await click(/收藏|移除/)
  await count(1)
  await click(/收藏|移除/,1)
  await count(2)
  await click(/收藏|移除/)
  await count(1)
  await go('首页')
  await count(1)
  await page.goBack()
  await expect(page).toHaveURL(courses)
  await go('收藏')
  await expect(page.locator('body')).toContainText(/上釉课.*70/s)
  await expect(page.getByText(/拉坯课/)).not.toBeVisible()
  await click(/取消收藏|移除/)
  await count(0)
  await expect(page.getByText(/暂无收藏/).first()).toBeVisible()
}

async function tea({mark, click, text}) {
  // 100 元减后为 85，仍收运费。200 元仅减一次。
  for (const [action,n,raw,paid] of [
    ['',0,0,0],['白',1,30,38],['白',2,60,68],['白',3,90,90],
    ['减',2,60,68],['岩',3,100,93],['岩',4,140,125],
    ['白',5,170,155],['白',6,200,185],['清',0,0,0],
  ]) {
    await mark('结算'+raw)
    if (action==='白' || action==='岩') await click(/加入|加购/,action==='白'?0:1)
    if (action==='减') await click(/减少|减一|^[-−]$/)
    if (action==='清') await click(/清空/)
    for (const [key,value] of [['(?:总件数|共)',n],['原价(?:合计)?',raw],['实付(?:金额)?',paid]]) {
      await expect.poll(text).toMatch(new RegExp(key+value+'(?![0-9])'))
    }
  }
}

async function parcel({page, mark, select, text}) {
  for (const [i,name,total,avg,peak,days] of [
    [-1,'全部',23,'7.7','周四、周五',[8,8,7]],[1,'北站',12,'4.0','周五',[3,6,3]],
    [2,'南站',11,'3.7','周四',[5,2,4]],[0,'全部',23,'7.7','周四、周五',[8,8,7]],
  ]) {
    await mark(name)
    if (i>=0) {
      if (await page.locator('select').count()) await select(0,i)
      else await page.getByText(name,{exact:true}).first().click()
    }
    for (const part of ['合计'+total,'日均值'+avg,'最高日'+peak,days[0]+'周四'+days[1]+'周五'+days[2]+'周六']) {
      await expect.poll(async () => (await text()).replaceAll('件','')).toContain(part)
    }
    await expect.poll(async () => {
      const bars = await page.locator('[style*="height:"]:visible').evaluateAll(nodes =>
        nodes.map(node => node.getBoundingClientRect().height))
      return bars.length===3 && bars.every((h,j) =>
        h>0 && Math.abs(h/Math.max(...bars)-days[j]/Math.max(...days))<0.02)
    }).toBe(true)
  }
}

async function gear({page, mark, click, select, text}) {
  const boxes = page.getByRole('checkbox')
  const query = page.locator('input:not([type=checkbox]):not([type=radio])').first()
  const sort = label => page.locator('select').nth(1).selectOption({label})
  const pair = async (a,b) => {
    await mark(a+b)
    await expect(boxes).toHaveCount(2)
    await expect.poll(text).toMatch(new RegExp(a+'.*'+b))
  }
  const total = value => expect.poll(text).toMatch(new RegExp('总租金(?:（[13]天）)?'+value+'(?![0-9])'))
  await sort('日租金从低到高')
  await pair('单人帐','天幕')
  await click(/下一页/)
  await pair('双人帐','单人艇')
  await query.fill('人')
  await pair('单人帐','双人帐')
  await select(0,2)
  await pair('单人艇','双人艇')
  await sort('日租金从高到低')
  await pair('双人艇','单人艇')
  await query.fill('不存在')
  await expect(boxes).toHaveCount(0)
  await query.clear()
  await pair('双人艇','桨板')
  await select(0,0)
  await sort('日租金从低到高')
  await pair('单人帐','天幕')
  await boxes.first().check()
  await total(20)
  await click(/下一页/)
  await boxes.nth(1).check()
  await total(70)
  await click(/上一页/)
  await expect(boxes.first()).toBeChecked()
  await mark('三日租金')
  if (await page.locator('select').count()===3) await select(2,1)
  else await page.getByText(/^3\s*天$/).first().click()
  await total(210)
  await click(/清空/)
  await total(0)
  await expect(boxes.first()).not.toBeChecked()
  await click(/下一页/)
  await expect(boxes.nth(1)).not.toBeChecked()
}

async function room({page, mark, click, select, text}) {
  const rows = page.locator('tbody tr:visible')
  const row = name => rows.filter({hasText:name})
  const search = page.locator('input').last()
  const add = async (name,i,j) => {
    await page.locator('input').first().fill(name)
    await select(0,i)
    await select(1,j)
    await click(/新增|添加/)
  }
  const verify = async names => {
    await expect(rows).toHaveCount(names.length)
    for (const name of names) await expect(row(name)).toBeVisible()
    await expect.poll(text).toMatch(new RegExp('匹配[^0-9]*'+names.length+'(?![0-9])'))
  }
  const initial = ['沈月','秦山']
  await mark('无效提交')
  await verify(initial)
  await add('   ',0,1)
  await verify(initial)
  await add('苏乔',0,0)
  await verify(initial)
  await mark('新增和搜索')
  await add(' 苏乔 ',0,1)
  await verify([...initial,'苏乔'])
  await search.fill('苏')
  await verify(['苏乔'])
  await search.clear()
  await verify([...initial,'苏乔'])
  await mark('删除并复用时段')
  await row('沈月').getByRole('button',{name:/删除/}).click()
  if (await page.getByRole('button',{name:'确认删除'}).count()) await click(/^确认删除$/)
  await verify(['秦山','苏乔'])
  const slot = row('苏乔').locator('select')
  if (await slot.count()) {
    await slot.selectOption({label:'上午'})
    await expect(slot.locator('option:checked')).toHaveText('上午')
  } else {
    await row('苏乔').getByRole('button',{name:/编辑/}).click()
    await select(1,0)
    await click(/保存/)
    await expect(row('苏乔')).toContainText('上午')
  }
  await verify(['秦山','苏乔'])
  await mark('改约后原时段释放')
  await add('周平',0,1)
  await verify(['秦山','苏乔','周平'])
}

module.exports = { studio, tea, parcel, gear, room }
