// 目录坐标：校验原生测量结果，将两栏节点换算到各自的内容坐标。

// 校验矩形上下边缘，避免把未完成的布局换算成无效坐标。
function hasVerticalEdges(rect) {
  return Number.isFinite(rect?.top) && Number.isFinite(rect.bottom) && rect.bottom >= rect.top;
}

// 按目录顺序核对每个节点，旧页签即使节点数量相同也不能用于当前布局。
function readPositions(nodes, expectedIds, prefix, contentTop) {
  if (!Array.isArray(nodes) || nodes.length !== expectedIds.length) return null;

  const positions = [];
  let previousTop = -Infinity;
  for (const [index, node] of nodes.entries()) {
    const id = expectedIds[index];
    if (!hasVerticalEdges(node) || node.id !== prefix + id) return null;

    const top = node.top - contentTop;
    const bottom = node.bottom - contentTop;
    if (!Number.isFinite(top) || !Number.isFinite(bottom) || top < previousTop) return null;
    positions.push({ id, top, bottom });
    previousTop = top;
  }
  return positions;
}

// 读取一次完整测量。结果缺失或与当前目录不符时，由页面决定是否重测。
export function readCatalogLayout(results, groups) {
  if (!Array.isArray(results) || results.length !== 7 || !groups.length) return null;
  const [projectView, content, sections, cards, categoryView, categoryList, rows] = results;
  if (
    ![projectView, content, categoryView, categoryList].every(
      (rect) => hasVerticalEdges(rect) && Number.isFinite(rect.height) && rect.height >= 0,
    ) ||
    projectView.height <= 0 ||
    categoryView.height <= 0
  ) {
    return null;
  }

  const groupIds = groups.map((group) => group.id);
  const serviceIds = groups.flatMap((group) => group.items.map((item) => item.id));
  const sectionPositions = readPositions(sections, groupIds, 'service-group-', content.top);
  const cardPositions = readPositions(cards, serviceIds, 'service-card-', content.top);
  const categoryPositions = readPositions(rows, groupIds, 'service-category-', categoryList.top);
  if (!sectionPositions || !cardPositions || !categoryPositions) return null;

  const projectHeight = projectView.height;
  const categoryHeight = categoryView.height;
  const projectMax = Math.max(0, content.height - projectHeight);
  const categoryMax = Math.max(0, categoryList.height - categoryHeight);
  const projectScrollTop = projectView.top - content.top;
  const categoryScrollTop = categoryView.top - categoryList.top;
  if (!Number.isFinite(projectScrollTop) || !Number.isFinite(categoryScrollTop)) return null;

  return {
    sections: sectionPositions,
    cards: cardPositions,
    categories: categoryPositions,
    projectHeight,
    projectMax,
    categoryHeight,
    categoryMax,
    projectPosition: Math.min(projectMax, Math.max(0, projectScrollTop)),
    categoryPosition: Math.min(categoryMax, Math.max(0, categoryScrollTop)),
  };
}

// 只读取原生滚动事件的有限数值，负值留给页面按可滚动范围限制。
export function readCatalogScrollTop(event) {
  const scrollTop = event?.detail?.scrollTop;
  return Number.isFinite(scrollTop) ? scrollTop : null;
}

// 原生滚动高度和实测视口使用同一坐标单位。字段缺失时由页面沿用测量边界。
export function readCatalogScrollMax(event, viewportHeight) {
  const scrollHeight = event?.detail?.scrollHeight;
  if (!Number.isFinite(scrollHeight) || scrollHeight <= 0) return null;
  if (!Number.isFinite(viewportHeight) || viewportHeight <= 0) return null;
  return Math.max(0, scrollHeight - viewportHeight);
}
