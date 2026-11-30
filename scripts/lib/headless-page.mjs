// 仅供本地验收：独占无头浏览器及随机调试端口，不连接用户浏览器或读取其配置。
import { spawn } from 'node:child_process';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { setTimeout as wait } from 'node:timers/promises';

export async function withHeadlessPage(executable, action) {
  if (!executable || !path.isAbsolute(executable)) throw new Error('BROWSER_EXECUTABLE_REQUIRED');
  const profile = await mkdtemp(path.join(tmpdir(), 'vue-layout-acceptance-'));
  const child = spawn(executable, ['--headless=new', '--disable-gpu', '--no-first-run',
    '--no-default-browser-check', '--remote-debugging-address=127.0.0.1', '--remote-debugging-port=0',
    `--user-data-dir=${profile}`, 'about:blank'], { windowsHide: true, stdio: 'ignore' });
  let startupError;
  child.on('error', () => { startupError = true; });
  let socket;
  const pending = new Map();
  const listeners = new Map();
  let sequence = 0;
  let closeBrowser;
  let originalError;
  const loaded = new Set();
  try {
    let port;
    for (let attempt = 0; attempt < 120; attempt++) {
      if (startupError || child.exitCode !== null) throw new Error('BROWSER_START_FAILED');
      try {
        const raw = await readFile(path.join(profile, 'DevToolsActivePort'), 'utf8');
        const candidate = Number(raw.split('\n')[0]);
        if (Number.isInteger(candidate) && candidate > 0 && candidate <= 65535) { port = candidate; break; }
      } catch { /* 浏览器尚未就绪，不读取或输出原始诊断。 */ }
      await wait(100);
    }
    if (!port) throw new Error('BROWSER_START_TIMEOUT');
    const response = await fetch(`http://127.0.0.1:${port}/json/list`, { signal: AbortSignal.timeout(5000) });
    const target = (await response.json()).find(item => item.type === 'page');
    if (!target?.webSocketDebuggerUrl) throw new Error('BROWSER_PAGE_UNAVAILABLE');
    socket = new WebSocket(target.webSocketDebuggerUrl);
    await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error('BROWSER_CONNECT_TIMEOUT')), 5000);
      socket.onopen = () => { clearTimeout(timer); resolve(); };
      socket.onerror = () => { clearTimeout(timer); reject(new Error('BROWSER_CONNECT_FAILED')); };
    });
    socket.onmessage = ({ data }) => {
      const message = JSON.parse(data);
      if (message.method === 'Page.lifecycleEvent' && message.params.name === 'load') loaded.add(message.params.loaderId);
      if (message.id) pending.get(message.id)?.(message);
      else for (const listener of listeners.get(message.method) || []) listener(message.params);
    };
    const send = (method, params = {}) => new Promise((resolve, reject) => {
      const id = ++sequence;
      const timer = setTimeout(() => { pending.delete(id); reject(new Error('BROWSER_COMMAND_TIMEOUT')); }, 10000);
      pending.set(id, message => {
        clearTimeout(timer); pending.delete(id);
        if (message.error) reject(new Error('BROWSER_COMMAND_FAILED'));
        else resolve(message.result);
      });
      socket.send(JSON.stringify({ id, method, params }));
    });
    const evaluate = async expression => {
      const result = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
      if (result.exceptionDetails) throw new Error('BROWSER_EVALUATION_FAILED');
      return result.result.value;
    };
    await send('Runtime.enable');
    await send('Page.enable');
    await send('Page.setLifecycleEventsEnabled', { enabled: true });
    closeBrowser = () => send('Browser.close');
    const page = { send, evaluate,
      on(method, listener) { listeners.set(method, [...(listeners.get(method) || []), listener]); },
      async viewport(width, height = 900) {
        if (!Number.isInteger(width) || width < 200 || width > 4000) throw new Error('INVALID_VIEWPORT');
        await send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false });
      },
      async navigate(url) {
        const result = await send('Page.navigate', { url });
        if (result.errorText) throw new Error('BROWSER_NAVIGATION_FAILED');
        if (!result.loaderId) throw new Error('BROWSER_DOCUMENT_NAVIGATION_REQUIRED');
        // 绑定本次主框架及loader，允许重定向和URL规范化，不复用上一文档complete。
        for (let attempt = 0; attempt < 100; attempt++) {
          if (loaded.has(result.loaderId)) {
            const tree = await send('Page.getFrameTree');
            if (tree.frameTree.frame.id === result.frameId && tree.frameTree.frame.loaderId === result.loaderId
                && await evaluate(`document.readyState === 'complete'`)) return;
          }
          await wait(50);
        }
        throw new Error('BROWSER_DOCUMENT_TIMEOUT');
      },
    };
    return await action(page);
  } catch (error) {
    originalError = error;
    throw error;
  } finally {
    // 只停止本函数创建的浏览器；删除前确认路径仍在本次专用临时目录中。
    try {
      await closeBrowser?.().catch(() => {});
      socket?.close();
      if (child.exitCode === null) child.kill();
      for (let attempt = 0; attempt < 20 && child.exitCode === null && !startupError; attempt++) await wait(100);
      const relative = path.relative(tmpdir(), profile);
      if (!relative.startsWith('..') && !path.isAbsolute(relative) && relative.startsWith('vue-layout-acceptance-')) {
        await rm(profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 150 });
      }
    } catch {
      if (!originalError) throw new Error('BROWSER_CLEANUP_FAILED');
    }
  }
}
