// 页面查询回归：验证重复点击、慢请求和页面离开后的结果不会误写当前状态。
import assert from 'node:assert/strict';
import test from 'node:test';
import { effectScope } from 'vue';
import { invalidatePageQuery } from '../src/composables/page-query-cache.js';
import { usePageQuery } from '../src/composables/usePageQuery.js';

// 创建手动结束的假请求，测试可控制新旧响应的返回顺序。
function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((done, fail) => {
    resolve = done;
    reject = fail;
  });
  return { promise, resolve, reject };
}

// 连续调用加载时只有一笔请求，成功后结束加载并写入data。
test('loading prevents overlapping duplicate requests', async () => {
  const pending = deferred();
  const scope = effectScope();
  let calls = 0;
  const state = scope.run(() =>
    usePageQuery(() => {
      calls += 1;
      return pending.promise;
    }),
  );
  try {
    const first = state.load();
    await state.load();
    assert.equal(calls, 1);
    assert.equal(state.isLoading.value, true);
    pending.resolve({ code: 0, data: { id: 1 } });
    await first;
    assert.deepEqual(state.data.value, { id: 1 });
    assert.equal(state.isLoading.value, false);
  } finally {
    scope.stop();
  }
});

// 切换页面后新请求先完成，即使旧请求随后到达也不会覆盖新数据。
test('cancelled responses cannot overwrite a more recent page query', async () => {
  const old = deferred();
  const next = deferred();
  const scope = effectScope();
  let calls = 0;
  const state = scope.run(() => usePageQuery(() => (calls++ === 0 ? old.promise : next.promise)));
  try {
    const first = state.load();
    state.cancel();
    const second = state.load();
    next.resolve({ code: 0, data: { name: '最新资料' } });
    await second;
    old.resolve({ code: 0, data: { name: '旧资料' } });
    await first;
    assert.deepEqual(state.data.value, { name: '最新资料' });
    assert.equal(state.errorMessage.value, '');
    assert.equal(state.isLoading.value, false);
  } finally {
    scope.stop();
  }
});

// 失败后可重试，开始新请求时清除旧提示，成功后展示最新结果。
test('a failed query can be retried without retaining stale error feedback', async () => {
  const scope = effectScope();
  let calls = 0;
  const state = scope.run(() =>
    usePageQuery(async () => {
      if (calls++ === 0) throw new Error('连接失败，请重试。');
      return { code: 0, data: { id: 1 } };
    }),
  );
  try {
    await state.load();
    assert.equal(state.data.value, null);
    assert.equal(state.errorMessage.value, '连接失败，请重试。');
    await state.load();
    assert.equal(state.errorMessage.value, '');
    assert.equal(state.data.value.id, 1);
  } finally {
    scope.stop();
  }
});

// 组件销毁时自动使请求失效，延迟错误不会产生页面状态回写或未捕获拒绝。
test('disposing a page scope discards a pending rejection', async () => {
  const pending = deferred();
  const scope = effectScope();
  const state = scope.run(() => usePageQuery(() => pending.promise));
  const loading = state.load();
  scope.stop();
  pending.reject(new Error('离开后的错误'));
  await loading;
  assert.equal(state.data.value, null);
  assert.equal(state.errorMessage.value, '');
  assert.equal(state.isLoading.value, false);
});

// 完整成功后起算一分钟。空列表可复用，下拉强制更新并合并同键加载。
test('public page cache keeps empty results for 60 seconds and supports forced refresh', async (t) => {
  const scope = effectScope();
  const first = deferred();
  const next = deferred();
  let now = 100_000;
  t.mock.method(Date, 'now', () => now);
  let calls = 0;
  const state = scope.run(() =>
    usePageQuery(
      () => {
        calls += 1;
        if (calls === 1) return first.promise;
        if (calls === 2) return next.promise;
        return { data: { items: [2] } };
      },
      { cacheKey: () => 'test:empty-catalog' },
    ),
  );
  try {
    const initial = state.load();
    now += 4_000;
    first.resolve({ data: { items: [] } });
    await initial;

    now += 59_999;
    await state.load();
    assert.equal(calls, 1);
    assert.deepEqual(state.data.value, { items: [] });
    assert.equal(state.isLoading.value, false);

    now += 1;
    const refresh = state.load();
    const joinedRefresh = state.reload();
    assert.equal(calls, 2);
    assert.deepEqual(state.data.value, { items: [] });
    assert.equal(state.isLoading.value, true);

    next.resolve({ data: { items: [1] } });
    await Promise.all([refresh, joinedRefresh]);
    assert.deepEqual(state.data.value, { items: [1] });

    await state.reload();
    assert.equal(calls, 3);
    assert.deepEqual(state.data.value, { items: [2] });
  } finally {
    scope.stop();
  }
});

// 快速切换时合并未完成的养生查询，迟到的生活服务只填自己的缓存。
test('keyed requests are merged and late responses stay with their own query', async () => {
  const scope = effectScope();
  const wellness = deferred();
  const lifeService = deferred();
  let key = 'test:wellness';
  const calledKeys = [];
  const state = scope.run(() =>
    usePageQuery(
      () => {
        calledKeys.push(key);
        return key === 'test:wellness' ? wellness.promise : lifeService.promise;
      },
      { cacheKey: () => key },
    ),
  );
  try {
    const initial = state.load();
    state.cancel();
    key = 'test:life-service';
    const otherType = state.load();
    state.cancel();
    key = 'test:wellness';
    const returnToWellness = state.load();
    assert.deepEqual(calledKeys, ['test:wellness', 'test:life-service']);

    wellness.resolve({ data: { items: ['养生'] } });
    await Promise.all([initial, returnToWellness]);
    lifeService.resolve({ data: { items: ['生活'] } });
    await otherType;
    assert.deepEqual(state.data.value, { items: ['养生'] });

    key = 'test:life-service';
    await state.load();
    assert.deepEqual(state.data.value, { items: ['生活'] });
    assert.equal(calledKeys.length, 2);
  } finally {
    scope.stop();
  }
});

// 公开页刷新失败可保留旧数据和失败提示，切换键后不串数据，成功才清除提示。
test('opted-in public queries retain their own data and refresh error until recovery', async () => {
  const scope = effectScope();
  const failed = deferred();
  const recovered = deferred();
  const initialData = { items: ['养生'] };
  const offline = new Error('连接超时，请稍后重试。');
  let key = 'test:retained-wellness';
  let wellnessCalls = 0;
  const state = scope.run(() =>
    usePageQuery(
      () => {
        if (key !== 'test:retained-wellness') return { data: { items: [] } };
        wellnessCalls++;
        if (wellnessCalls === 1) return { data: initialData };
        return wellnessCalls === 2 ? failed.promise : recovered.promise;
      },
      { cacheKey: () => key, retainOnRefreshError: true },
    ),
  );
  try {
    await state.load();
    const refresh = state.reload();
    assert.equal(state.data.value, initialData);
    failed.reject(offline);
    await refresh;
    assert.equal(state.data.value, initialData);
    assert.equal(state.error.value, offline);

    key = 'test:retained-life-service';
    await state.load();
    assert.deepEqual(state.data.value, { items: [] });
    assert.equal(state.error.value, null);

    key = 'test:retained-wellness';
    const retry = state.load();
    assert.equal(wellnessCalls, 3);
    assert.equal(state.data.value, initialData);
    assert.equal(state.error.value, offline);
    recovered.resolve({ data: { items: [] } });
    await retry;
    assert.deepEqual(state.data.value, { items: [] });
    assert.equal(state.error.value, null);
  } finally {
    scope.stop();
  }
});

// 图片签名先到期时缩短缓存期限，刷新失败清除旧内容，重新加载可恢复。
test('the earlier data expiry triggers refresh and an error clears the old result', async (t) => {
  const scope = effectScope();
  const failed = deferred();
  let now = 100_000;
  let calls = 0;
  t.mock.method(Date, 'now', () => now);
  const state = scope.run(() =>
    usePageQuery(
      () => {
        calls += 1;
        if (calls === 2) return failed.promise;
        return Promise.resolve({ data: { id: calls, expiresAt: now + 30_000 } });
      },
      { cacheKey: () => 'test:expires-with-cover', getExpiresAt: (result) => result.expiresAt },
    ),
  );
  try {
    await state.load();
    now += 29_999;
    await state.load();
    assert.equal(calls, 1);

    now += 1;
    const refresh = state.load();
    assert.equal(calls, 2);
    assert.equal(state.data.value.id, 1);

    failed.reject(new Error('连接失败，请重试。'));
    await refresh;
    assert.equal(state.data.value, null);
    assert.equal(state.errorMessage.value, '连接失败，请重试。');

    await state.load();
    assert.equal(calls, 3);
    assert.equal(state.data.value.id, 3);
  } finally {
    scope.stop();
  }
});

// 失效后允许同键马上发起新请求，旧响应不重新写进页面或缓存。
test('invalidating an in-flight entry detaches it from the next query', async () => {
  const scope = effectScope();
  const stale = deferred();
  const latest = deferred();
  let calls = 0;
  const key = 'test:invalidated';
  const state = scope.run(() =>
    usePageQuery(() => (calls++ === 0 ? stale.promise : latest.promise), { cacheKey: () => key }),
  );
  try {
    const start = state.load();
    invalidatePageQuery(key);
    const refresh = state.load();
    assert.equal(calls, 2);

    latest.resolve({ data: { id: 2 } });
    await refresh;
    stale.resolve({ data: { id: 1 } });
    await start;
    await state.load();
    assert.equal(calls, 2);
    assert.equal(state.data.value.id, 2);
  } finally {
    scope.stop();
  }
});

// 同步校验异常也应释放共享的进行中记录，下一次重试实际执行查询。
test('a synchronous loader failure is retryable with a cache key', async () => {
  const scope = effectScope();
  let calls = 0;
  const state = scope.run(() =>
    usePageQuery(
      () => {
        if (calls++ === 0) throw new Error('查询条件有误。');
        return { data: { items: [1] } };
      },
      { cacheKey: () => 'test:sync-failure' },
    ),
  );
  try {
    await state.load();
    assert.equal(state.errorMessage.value, '查询条件有误。');
    await state.reload();
    assert.equal(calls, 2);
    assert.deepEqual(state.data.value, { items: [1] });
  } finally {
    scope.stop();
  }
});
