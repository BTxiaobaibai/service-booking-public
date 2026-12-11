// 目录封面回归：右栏两侧半屏预载，保留此前已经发起的请求。

import assert from 'node:assert/strict';
import test from 'node:test';
import { collectNearbyCoverIds } from '../src/utils/catalog-covers.js';

const cards = [
  { id: 1, top: 10, bottom: 70 },
  { id: 2, top: 80, bottom: 140 },
  { id: 3, top: 140, bottom: 210 },
  { id: 4, top: 150, bottom: 250 },
  { id: 5, top: 320, bottom: 380 },
  { id: 6, top: 490, bottom: 560 },
];

test('catalog loads covers from different groups on screen and preloads nearby covers', () => {
  const starting = new Set();
  const requested = collectNearbyCoverIds(cards, 0, 100, starting);
  assert.deepEqual([...requested], [1, 2, 3]);
  assert.equal(starting.size, 0);
  assert.equal(collectNearbyCoverIds(cards, -10, 100, requested), requested);
});

test('catalog jump keeps requested covers and serves both sides of the new viewport', () => {
  const starting = new Set([1, 2]);
  const requested = collectNearbyCoverIds(cards, 280, 100, starting);
  assert.deepEqual([...requested], [1, 2, 4, 5]);
  assert.equal(collectNearbyCoverIds(cards, 280, 100, requested), requested);
  assert.equal(collectNearbyCoverIds(cards, 280, 0, requested), requested);
});
