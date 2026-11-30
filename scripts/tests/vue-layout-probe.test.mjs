import { test } from 'node:test';
import assert from 'node:assert/strict';
import { withHeadlessPage } from '../lib/headless-page.mjs';
import { probeLayout } from '../lib/vue-layout-probe.mjs';
import { createServer } from 'node:http';

const browser = process.env.VUE_LAYOUT_BROWSER;
const fixture = (position = '', outerPosition = '') => `<!doctype html><meta charset="utf-8">
<style>*{box-sizing:border-box}body{margin:0}main{padding:16px;${outerPosition}}
.scroll{overflow-x:auto;${position}}table{border-collapse:collapse;min-width:760px;width:100%}
th,td{min-width:100px}td:last-child,th:last-child{width:90px}
.sr-only{position:absolute;width:1px;height:1px;margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap}
</style><main><div class="scroll"><table><thead><tr><th>订单</th><th>客户</th><th>金额</th><th>状态</th>
<th>时间</th><th><span class="sr-only">操作</span></th></tr></thead>
<tbody><tr><td>A1</td><td>张三</td><td>10</td><td>待发货</td><td>2026-11-27</td><td><button>详情</button></td></tr>
</tbody></table></div></main>`;

test('没有显式浏览器路径时不能启动或误报真实浏览器验证', async () => {
  await assert.rejects(withHeadlessPage('', () => {}), /BROWSER_EXECUTABLE_REQUIRED/);
});

test('几何探针输入上限在访问文档前校验', async () => {
  for (const limit of [0, -1, 201, 1.5, '80']) {
    await assert.rejects(probeLayout({ limit }), /INVALID_LAYOUT_LIMIT/);
  }
});

test('真实浏览器隔离绝对定位逃逸、局部包含块与合法滚动', { skip: !browser }, async t => {
  await withHeadlessPage(browser, async page => {
    await page.viewport(390, 844);
    const observe = async (position, outerPosition) => {
      await page.navigate(`data:text/html;charset=utf-8,${encodeURIComponent(fixture(position, outerPosition))}`);
      return page.evaluate(`(${probeLayout.toString()})()`);
    };
    await t.test('未定位的局部滚动容器仍可发生根溢出', async () => {
      const result = await observe('');
      assert.equal(result.rootOverflows, true);
      assert.ok(result.before.scrollWidth > 600);
      assert.equal(result.localScroll.length, 1);
      assert.equal(result.localScroll[0].lastControl.horizontallyInside, true);
      assert.deepEqual(result.afterRestore, result.before);
    });
    await t.test('只定位外层祖先仍不能证明局部裁切有效', async () => {
      assert.equal((await observe('', 'position:relative')).rootOverflows, true);
    });
    for (const [name, position] of [['局部relative', 'position:relative'], ['局部transform', 'transform:translateX(0)']]) {
      await t.test(`${name}可合法约束，末列可达且辅助文字仍在`, async () => {
        const result = await observe(position);
        assert.equal(result.rootOverflows, false);
        assert.equal(result.before.scrollWidth, result.before.clientWidth);
        assert.equal(result.localScroll[0].scrolled, true);
        assert.equal(result.localScroll[0].lastControl.horizontallyInside, true);
        assert.equal(result.localScroll[0].rootAfterScroll.scrollWidth, result.before.clientWidth);
        assert.equal(await page.evaluate(`document.querySelector('.sr-only').textContent`), '操作');
        const accessibility = await page.send('Accessibility.getFullAXTree');
        assert.ok(accessibility.nodes.some(node => node.role?.value === 'columnheader' && node.name?.value === '操作'));
        assert.equal(await page.evaluate(`document.querySelector('.scroll').scrollLeft`), 0);
        assert.deepEqual(result.afterRestore, result.before);
      });
    }
    await t.test('有界观测明确截断，不能隐藏剩余未测容器', async () => {
      await observe('position:relative');
      await page.evaluate(`document.querySelector('main').append(document.querySelector('.scroll').cloneNode(true))`);
      const result = await page.evaluate(`(${probeLayout.toString()})({limit:1})`);
      assert.equal(result.localScroll.length, 1);
      assert.equal(result.localScrollTruncated, true);
    });
    await t.test('保留非零起始滚动，并记录裁切线索而非把根宽相等当全内容通过', async () => {
      await observe('position:relative');
      await page.evaluate(`document.querySelector('.scroll').scrollLeft=80`);
      const result = await page.evaluate(`(${probeLayout.toString()})()`);
      assert.equal(result.localScroll[0].startScrollLeft, 80);
      assert.equal(await page.evaluate(`document.querySelector('.scroll').scrollLeft`), 80);
      await page.evaluate(`document.querySelector('.scroll').style.overflowX='hidden'`);
      const hidden = await page.evaluate(`(${probeLayout.toString()})()`);
      assert.equal(hidden.rootOverflows, false);
      assert.ok(hidden.clippedHints.some(node => node.classes === 'scroll'));
      assert.equal(hidden.localScroll.length, 0);
    });
    await t.test('RTL局部滚动使用负方向端点并保留位置', async () => {
      await observe('position:relative;direction:rtl');
      const result = await page.evaluate(`(${probeLayout.toString()})()`);
      assert.equal(result.localScroll[0].direction, 'rtl');
      assert.ok(result.localScroll[0].endScrollLeft < 0);
      assert.equal(result.localScroll[0].lastControl.horizontallyInside, true);
      assert.equal(await page.evaluate(`document.querySelector('.scroll').scrollLeft`), 0);
    });
    await t.test('按本次loader等待重定向与同URL新文档', async () => {
      let visits = 0;
      const server = createServer((request, response) => {
        if (request.url === '/redirect') { response.writeHead(302, { Location: '/final' }); response.end(); }
        else { response.writeHead(200, { 'Content-Type': 'text/html' }); response.end(`<p>${++visits}</p>`); }
      });
      await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
      const base = `http://127.0.0.1:${server.address().port}`;
      try {
        await page.navigate(base + '/redirect');
        assert.equal(await page.evaluate('location.pathname'), '/final');
        const first = await page.evaluate('document.querySelector("p").textContent');
        await page.navigate(base + '/final');
        assert.notEqual(await page.evaluate('document.querySelector("p").textContent'), first);
      } finally {
        server.closeAllConnections();
        await new Promise(resolve => server.close(resolve));
      }
    });
  });
});
