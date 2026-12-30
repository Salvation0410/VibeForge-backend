// 只回放指定合成题的静态构建产物。清单由本机操作者提供，不让页面指定文件路径。
const fs = require('node:fs')
const path = require('node:path')
const { chromium, visit, fit, expect } = require('./session.cjs')
const checks = { ...require('./v3.cjs'), ...require('./development.cjs'), ...require('./c7.cjs') }

function resources(root) {
  const result = new Map()
  const types = { '.html':'text/html', '.js':'application/javascript', '.css':'text/css' }
  for (const relative of ['index.html', ...fs.readdirSync(path.join(root,'assets')).map(f=>'assets/'+f)]) {
    const contentType = types[path.extname(relative)]
    if (!contentType) continue
    const file = fs.realpathSync(path.join(root,relative))
    if (!file.startsWith(fs.realpathSync(root)+path.sep)) throw Error('产物越界')
    result.set(relative === 'index.html' ? '/' : '/'+relative, {
      body: fs.readFileSync(file), contentType: contentType+'; charset=utf-8',
      headers: { 'Content-Security-Policy': "default-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'none'; form-action 'none'; frame-src 'none'" },
    })
  }
  return result
}

async function main() {
  const runs = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'))
  if (!Array.isArray(runs) || !runs.length) throw Error('清单为空')
  const browser = await chromium.launch({chromiumSandbox:true})
  try {
    for (const [group, name, root] of runs) {
      if (!Object.hasOwn(checks,name) || !/^[a-z0-9-]+$/.test(group)) throw Error('未知样本')
      for (const width of [390,1366]) {
        let step = '加载'
        try {
          await visit(browser,width,resources(root),async page => {
            page.on('dialog', dialog => dialog.accept())
            const text = async () => (await page.locator('body').innerText()).replace(/[\s：:¥￥,]/g,'')
            const mark = async label => {
              step = label
              await fit(page)
            }
            await expect(page.locator('body')).not.toBeEmpty()
            await checks[name]({
              page, mark, text,
              click: (name,i=0) => page.getByRole('button',{name}).nth(i).click(),
              select: (i,index) => page.locator('select').nth(i).selectOption({index}),
            })
            await mark('结束布局')
          })
          console.log(group,name,width,'PASS')
        } catch (error) {
          // 仅记录固定动作和本地测试行号，避免输出页面正文或产物路径。
          const line = error.stack?.match(/(?:v3|development|c7)\.cjs:(\d+)/)?.[1]
          console.error(group,name,width,'FAIL',step,error.name,line || '-')
          process.exitCode = 1
        }
      }
    }
  } finally {
    await browser.close()
  }
}
main().catch(() => { console.error('请核对 Chromium、产物目录及本地样本清单'); process.exitCode=1 })
