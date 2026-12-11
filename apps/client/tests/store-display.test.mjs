// 门店展示回归：空值只用于占位，原资料保持不变；图片公开筛选及合法0坐标正确。
import assert from 'node:assert/strict';
import test from 'node:test';
import {
  STORE_DISPLAY_DEFAULTS,
  formatStoreText,
  getStoreImages,
  hasStoreCoordinates,
} from '../src/utils/store-display.js';

// 空字符串、空白和缺项使用统一占位，不把占位文案写回原始资料或作为联系方式。
test('store placeholders do not replace raw optional values', () => {
  const store = Object.freeze({ phone: '', address: '  ', wechat_contact: null });
  assert.equal(formatStoreText(store.phone, STORE_DISPLAY_DEFAULTS.phone), '联系电话暂未提供');
  assert.equal(formatStoreText(store.phone), '');
  assert.equal(formatStoreText(store.address), '');
  assert.equal(formatStoreText(store.wechat_contact), '');
  assert.equal(formatStoreText(undefined, STORE_DISPLAY_DEFAULTS.introduction), '门店介绍待完善');
  assert.equal(formatStoreText('  真实配置  ', STORE_DISPLAY_DEFAULTS.introduction), '真实配置');
  assert.deepEqual(store, { phone: '', address: '  ', wechat_contact: null });
});

// 纬度或经度为0是可用坐标；字符串、null、缺项和越界都不应触发导航。
test('store coordinates require two finite in-range numbers and preserve zero', () => {
  for (const point of [
    { latitude: 0, longitude: 0 },
    { latitude: -90, longitude: 180 },
    { latitude: 90, longitude: -180 },
  ])
    assert.equal(hasStoreCoordinates(point), true);
  for (const point of [
    null,
    {},
    { latitude: 0 },
    { latitude: null, longitude: 0 },
    { latitude: '0', longitude: 0 },
    { latitude: 91, longitude: 0 },
    { latitude: 0, longitude: -181 },
    { latitude: NaN, longitude: 0 },
  ])
    assert.equal(hasStoreCoordinates(point), false);
});

// 仅选中当前分区的公开可读图片，按顺序与编号稳定排列，原API数组不变。
test('store image grouping filters hidden or unusable images without mutating source', () => {
  const images = [
    {
      media_id: 4,
      usage_location: 'environment',
      group_sort_order: 2,
      url: 'https://media.example.com/4.png',
      is_visible: true,
    },
    {
      media_id: 2,
      usage_location: 'environment',
      group_sort_order: 0,
      url: 'https://media.example.com/2.png',
      is_visible: true,
    },
    {
      media_id: 1,
      usage_location: 'environment',
      group_sort_order: 0,
      url: 'https://media.example.com/1.png',
      is_visible: true,
    },
    {
      media_id: 3,
      usage_location: 'environment',
      url: 'https://media.example.com/3.png',
      is_visible: false,
    },
    {
      media_id: 5,
      usage_location: 'certificate',
      url: 'https://media.example.com/5.png',
      is_visible: true,
    },
    { media_id: 6, usage_location: 'environment', url: 'javascript:invalid' },
    null,
  ];
  const original = structuredClone(images);
  assert.deepEqual(
    getStoreImages({ images }, 'environment').map((image) => image.media_id),
    [1, 2, 4],
  );
  assert.deepEqual(getStoreImages({ images }, 'poster'), []);
  assert.deepEqual(getStoreImages({ images: [] }, 'logo'), []);
  assert.deepEqual(getStoreImages(null, 'logo'), []);
  assert.deepEqual(images, original);
});
