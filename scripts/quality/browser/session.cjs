const { chromium } = require('playwright')
const { expect } = require('playwright/test')
const assert = require('node:assert/strict')

const origin = 'https://fixture.invalid'

// 每次操作独占上下文。资源仅从调用方预先加载的白名单返回，不启动文件服务器。
async function visit(browser, width, assets, run) {
  const context = await browser.newContext({
    viewport: { width, height: 844 }, hasTouch: width === 390, isMobile: width === 390,
    serviceWorkers: 'block', acceptDownloads: false,
  })
  try {
    const errors = []
    context.setDefaultTimeout(4000)
    await context.routeWebSocket('**/*', socket => socket.close())
    await context.route('**/*', route => {
      const url = new URL(route.request().url())
      const asset = url.origin === origin && assets.get(url.pathname)
      return asset ? route.fulfill(asset) : route.abort()
    })
    const page = await context.newPage()
    page.on('pageerror', error => errors.push(error.name))
    await page.goto(origin)
    const result = await run(page)
    assert.deepEqual(errors, [], '页面运行异常 ' + errors.join(','))
    return result
  } finally {
    await context.close()
  }
}

async function fit(page) {
  await expect.poll(() => page.evaluate(() => [
    innerWidth, Math.max(innerWidth, document.documentElement.scrollWidth),
  ])).toEqual([page.viewportSize().width, page.viewportSize().width])
}

module.exports = { chromium, visit, fit, expect }
