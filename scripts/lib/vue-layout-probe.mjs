/**
 * 在浏览器Runtime中执行的有限几何观测。只临时滚动并还原，不修改CSS或源码。
 * 结果不是全页面可用性、移动设备仿真或生产视觉门禁；不能用局部超宽矩形直接判根溢出。
 */
export async function probeLayout(options = {}) {
  const limit = options.limit ?? 80;
  if (!Number.isInteger(limit) || limit < 1 || limit > 200) throw new Error('INVALID_LAYOUT_LIMIT');
  const root = document.documentElement;
  const geometry = () => ({ viewportWidth: innerWidth, clientWidth: root.clientWidth,
    scrollWidth: root.scrollWidth, scrollX, overflowX: getComputedStyle(root).overflowX,
    bodyOverflowX: getComputedStyle(document.body).overflowX });
  const describe = element => ({ tag: element.tagName.toLowerCase(),
    id: element.id.slice(0, 100), classes: String(element.getAttribute('class') || '').slice(0, 200) });
  const clip = element => {
    const box = element.getBoundingClientRect();
    return { left: box.left + element.clientLeft, right: box.left + element.clientLeft + element.clientWidth };
  };
  const all = [...document.querySelectorAll('body *')];
  const candidates = all.filter(element => {
    const style = getComputedStyle(element);
    return ['auto', 'scroll'].includes(style.overflowX) && element.clientWidth > 0
      && element.scrollWidth > element.clientWidth + 1;
  });
  const before = geometry();
  const original = { x: scrollX, y: scrollY };
  const localScroll = [];
  try {
    for (const element of candidates.slice(0, limit)) {
      const x = element.scrollLeft, y = element.scrollTop;
      try {
        const direction = getComputedStyle(element).direction;
        element.scrollTo({ left: direction === 'rtl' ? -element.scrollWidth : element.scrollWidth,
          top: y, behavior: 'instant' });
        await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        const boundary = clip(element);
        const controls = [...element.querySelectorAll('button,a,input,select')]
          .filter(item => item.getClientRects().length && getComputedStyle(item).visibility !== 'hidden');
        const last = controls.at(-1);
        const rect = last?.getBoundingClientRect();
        localScroll.push({ ...describe(element), clientWidth: element.clientWidth, scrollWidth: element.scrollWidth,
          direction, startScrollLeft: x, endScrollLeft: element.scrollLeft,
          scrolled: Math.abs(element.scrollLeft - x) > 1,
          lastControl: last ? { ...describe(last),
            horizontallyInside: rect.left >= boundary.left - 1 && rect.right <= boundary.right + 1 } : null,
          rootAfterScroll: geometry() });
      } finally {
        element.scrollTo({ left: x, top: y, behavior: 'instant' });
      }
    }
  } finally {
    window.scrollTo({ left: original.x, top: original.y, behavior: 'instant' });
  }
  const positioned = all.filter(element => getComputedStyle(element).position === 'absolute');
  const clipped = all.filter(element => ['hidden', 'clip'].includes(getComputedStyle(element).overflowX)
    && element.clientWidth > 0 && element.scrollWidth > element.clientWidth + 1);
  return { observation: 'bounded-browser-layout', before, afterRestore: geometry(),
    rootOverflows: before.scrollWidth > before.clientWidth + 1,
    localScroll, localScrollTruncated: candidates.length > limit,
    // 隐藏溢出可能是合法装饰，也可能裁掉内容；只提供有界线索，不能自动认定通过或失败。
    clippedHints: clipped.slice(0, limit).map(element => ({ ...describe(element),
      clientWidth: element.clientWidth, scrollWidth: element.scrollWidth })),
    clippedHintsTruncated: clipped.length > limit,
    // offsetParent仅作定位线索，不能独立证明实际裁切链或辅助技术可用性。
    absoluteHints: positioned.slice(0, limit).map(element => ({ ...describe(element),
      offsetParent: element.offsetParent ? describe(element.offsetParent) : null,
      left: element.getBoundingClientRect().left, right: element.getBoundingClientRect().right })),
    absoluteHintsTruncated: positioned.length > limit,
  };
}
