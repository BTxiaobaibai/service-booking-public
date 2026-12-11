// 目录测量回归：模拟 uni-app 矩形回包，验证相对坐标、缺失数据和旧布局不会污染页面。

import assert from 'node:assert/strict';
import test from 'node:test';
import {
  readCatalogLayout,
  readCatalogScrollMax,
  readCatalogScrollTop,
} from '../src/utils/catalog-layout.js';

const groups = [
  { id: 40, items: [{ id: 23 }, { id: 15 }] },
  { id: 7, items: [{ id: 31 }] },
];

// 构造实际测量字段，给每次用例独立的原生回包。
function rect(top, height, id) {
  return { id, top, bottom: top + height, height };
}

// 两栏已经滚过不同距离，项目顺序按目录而非数字ID升序。
function measuredLayout() {
  return [
    rect(80, 300),
    rect(-70, 950),
    [rect(-50, 35, 'service-group-40'), rect(105, 35, 'service-group-7')],
    [
      rect(-10, 50, 'service-card-23'),
      rect(50, 50, 'service-card-15'),
      rect(145, 50, 'service-card-31'),
    ],
    rect(80, 300),
    rect(-10, 640),
    [rect(0, 48, 'service-category-40'), rect(48, 48, 'service-category-7')],
  ];
}

test('valid measurements return content coordinates and independent scroll bounds', () => {
  assert.deepEqual(readCatalogLayout(measuredLayout(), groups), {
    sections: [
      { id: 40, top: 20, bottom: 55 },
      { id: 7, top: 175, bottom: 210 },
    ],
    cards: [
      { id: 23, top: 60, bottom: 110 },
      { id: 15, top: 120, bottom: 170 },
      { id: 31, top: 215, bottom: 265 },
    ],
    categories: [
      { id: 40, top: 10, bottom: 58 },
      { id: 7, top: 58, bottom: 106 },
    ],
    projectHeight: 300,
    projectMax: 650,
    categoryHeight: 300,
    categoryMax: 340,
    projectPosition: 150,
    categoryPosition: 90,
  });
});

test('missing and malformed native measurements return null for a bounded retry', () => {
  for (const results of [null, undefined, {}, [], measuredLayout().slice(0, 6)]) {
    assert.equal(readCatalogLayout(results, groups), null);
  }
  const invalidRect = measuredLayout();
  invalidRect[3][0].top = undefined;
  assert.equal(readCatalogLayout(invalidRect, groups), null);

  const invalidHeight = measuredLayout();
  invalidHeight[1].height = Infinity;
  assert.equal(readCatalogLayout(invalidHeight, groups), null);

  const invertedRect = measuredLayout();
  invertedRect[2][0].bottom = invertedRect[2][0].top - 1;
  assert.equal(readCatalogLayout(invertedRect, groups), null);
});

test('same-length stale lists and reordered card geometry cannot become the active layout', () => {
  const stale = measuredLayout();
  stale[2][0].id = 'service-group-8';
  assert.equal(readCatalogLayout(stale, groups), null);

  const reordered = measuredLayout();
  reordered[3].reverse();
  assert.equal(readCatalogLayout(reordered, groups), null);
});

test('scroll events accept only finite numeric offsets, including zero and bounce values', () => {
  for (const scrollTop of [0, -8, 214.5]) {
    assert.equal(readCatalogScrollTop({ detail: { scrollTop } }), scrollTop);
  }
  for (const invalid of [undefined, null, {}, { detail: {} }, { detail: { scrollTop: '42' } }]) {
    assert.equal(readCatalogScrollTop(invalid), null);
  }
  assert.equal(readCatalogScrollTop({ detail: { scrollTop: Infinity } }), null);
});

test('native scroll height gives the actual bottom and allows non-scrollable content', () => {
  assert.equal(readCatalogScrollMax({ detail: { scrollHeight: 853 } }, 256), 597);
  assert.equal(readCatalogScrollMax({ detail: { scrollHeight: 853 } }, 256.5), 596.5);
  assert.equal(readCatalogScrollMax({ detail: { scrollHeight: 160 } }, 256), 0);
});

test('invalid native scroll height or viewport leaves the measured bottom in use', () => {
  for (const scrollHeight of [undefined, null, 0, -10, '853', Infinity]) {
    assert.equal(readCatalogScrollMax({ detail: { scrollHeight } }, 256), null);
  }
  for (const viewportHeight of [undefined, null, 0, -10, '256', Infinity]) {
    assert.equal(readCatalogScrollMax({ detail: { scrollHeight: 853 } }, viewportHeight), null);
  }
  assert.equal(readCatalogScrollMax(undefined, 256), null);
});
