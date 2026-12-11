// 目录封面加载：基于已测量的卡片坐标，复用右栏可视区与上下半屏的预载范围。

// 按右栏内容坐标挑选应请求的封面；已请求项继续渲染，只有新增项目时才复制集合。
export function collectNearbyCoverIds(cards, scrollTop, viewportHeight, requestedIds) {
  if (!Number.isFinite(scrollTop) || !Number.isFinite(viewportHeight) || viewportHeight <= 0) {
    return requestedIds;
  }

  const start = Math.max(0, scrollTop);
  const preload = viewportHeight / 2;
  const from = Math.max(0, start - preload);
  const to = start + viewportHeight + preload;
  let result = requestedIds;

  for (const card of cards) {
    if (card.top >= to) break;
    if (card.bottom <= from || result.has(card.id)) continue;
    if (result === requestedIds) result = new Set(requestedIds);
    result.add(card.id);
  }

  return result;
}
