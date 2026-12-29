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
    context.setDefaultTimeout(10000)
    await context.routeWebSocket('**/*', socket => socket.close())
    await context.route('**/*', route => {
      const url = new URL(route.request().url())
      const asset = url.origin === origin && assets.get(url.pathname)
      return asset ? route.fulfill(asset) : route.abort()
    })
    const page = await context.newPage()
    page.on('pageerror', error => errors.push(error.name))
    await page.goto(origin)
    try {
      return await run(page)
    } finally {
      // 不能让页面异常造成的缺项恰好命中反例预期。
      if (errors.length) throw Error('页面运行异常 ' + errors.join(','))
    }
  } finally {
    await context.close()
  }
}

async function fit(page) {
  const sizes = await page.evaluate(() => [
    innerWidth, Math.max(innerWidth, document.documentElement.scrollWidth),
  ])
  assert.deepEqual(sizes, [page.viewportSize().width, page.viewportSize().width], '根页面宽度')
}

module.exports = { chromium, visit, fit, expect }
