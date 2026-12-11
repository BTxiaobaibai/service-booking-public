// 跨端浏览器冒烟检查：验收小程序 H5 和管理端，截图支持指定输出位置。
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { chromium } = process.env.PLAYWRIGHT_MODULE_DIR
  ? require(path.join(process.env.PLAYWRIGHT_MODULE_DIR, 'playwright'))
  : require('playwright');

const expectedMode = process.argv[2] || 'online';
const target = process.argv[3] || 'all';
assert.ok(['online', 'offline'].includes(expectedMode), '参数应为 online 或 offline');
assert.ok(['all', 'client', 'admin'].includes(target), '目标应为 all、client 或 admin');
const configuredOutputDir = process.env.SMOKE_OUTPUT_DIR;
const outputDir = configuredOutputDir
  ? path.resolve(configuredOutputDir)
  : fs.mkdtempSync(path.join(os.tmpdir(), 'service-booking-smoke-'));
if (configuredOutputDir) {
  fs.mkdirSync(outputDir, { recursive: true });
}
console.log('冒烟截图目录：' + outputDir);

// 点击原生底部导航，检查导航名称与具体业务路径都由uni-app管理。
async function switchTab(page, label) {
  await page.locator('uni-tabbar').getByText(label, { exact: true }).click();
}

// 客户端在线时检查真实门店及导航，离线时只拦截本页面请求，保留运行中的后端。
async function checkClient(page) {
  if (expectedMode === 'offline') {
    await page.route('**/api/store', (route) => route.abort('failed'));
  }
  await page.goto('http://127.0.0.1:5173/', { waitUntil: 'networkidle' });
  if (expectedMode === 'online') {
    await page.locator('.store-hero__name').waitFor();
    assert.ok((await page.locator('.store-hero__name').innerText()).trim());
    assert.match(await page.locator('.store-hero__summary').innerText(), /营业时间/);
    await switchTab(page, '服务项目');
    const tabs = page.locator('.service-catalog__tabs');
    await tabs.getByText('养生服务', { exact: true }).waitFor();
    await tabs.getByText('生活服务价目', { exact: true }).waitFor();
    await switchTab(page, '我的');
    await page.getByText('请在微信小程序中登录', { exact: true }).waitFor();
    await switchTab(page, '首页');
    await page.locator('.store-hero__name').waitFor();
  } else {
    await page.getByText('连接失败，请检查网络后重试。', { exact: true }).waitFor();
    await page.locator('.app-button').click();
    await page.getByText('连接失败，请检查网络后重试。', { exact: true }).waitFor();
  }
}

// 从当前账号菜单核对角色，避免依赖窄屏隐藏的顶部账号文字。
async function checkAdminRole(page, name) {
  const accountMenu = page.getByRole('button', { name: '个人中心' });
  const label = page.getByRole('menuitem', { name, exact: true });
  await accountMenu.click();
  await label.waitFor();
  await accountMenu.click();
  await label.waitFor({ state: 'hidden' });
}

// 管理端正式页面通过隔离响应验证，在线模式另检查实际后端健康状态。
async function checkAdmin(page) {
  const adminUrl = process.env.SMOKE_ADMIN_URL || 'http://127.0.0.1:5174';
  const apiUrl = process.env.SMOKE_ADMIN_API_URL || 'http://127.0.0.1:8000';
  if (expectedMode === 'online') {
    const response = await page.request.get(apiUrl + '/health');
    assert.equal(response.status(), 200);
    assert.equal((await response.json()).service, 'service-booking-api');
  }

  const testPassword = 'isolated-password-2026';
  const newPassword = 'isolated-password-updated';
  let accountRole = 'operator';
  let passwordChange = true;
  let password = testPassword;
  let requestFailure = 'credentials';
  let profileUnavailable = false;
  let profileRevoked = false;
  let sequence = 0;
  let logoutCalls = 0;

  // 在浏览器中模拟正式契约，不接收真实运营凭据。
  await page.route('**/api/admin/auth/**', async (route) => {
    const request = route.request();
    const pathname = new URL(request.url()).pathname;
    const responseHeaders = {
      'access-control-allow-origin': adminUrl,
      'access-control-allow-headers': 'authorization, content-type',
      'access-control-allow-methods': 'GET, POST, OPTIONS',
      'access-control-expose-headers': 'retry-after',
    };
    if (request.method() === 'OPTIONS') {
      await route.fulfill({ status: 204, headers: responseHeaders, body: '' });
      return;
    }
    const reply = (status, body, headers = {}) => route.fulfill({
      status, headers: { ...responseHeaders, ...headers }, json: body,
    });
    if (pathname.endsWith('/login')) {
      assert.equal(new URL(request.url()).origin, new URL(apiUrl).origin);
      assert.equal(request.headers().authorization, undefined);
      if (requestFailure === 'network') return route.abort('failed');
      if (requestFailure === 'credentials') {
        return reply(401, { code: 200005, message: '账号或密码不正确，请重新输入。', data: null });
      }
      if (requestFailure === 'validation') {
        return reply(422, { code: 100199, message: '输入不正确。', data: {
          errors: [{ code: 100199, loc: ['body', 'username'], message: '测试用账号字段提示。' }],
        } });
      }
      if (requestFailure === 'rate-limit') {
        return reply(429, { code: 200009, message: '请稍后再试。', data: null }, { 'retry-after': '12' });
      }
      assert.match(request.headers()['content-type'], /application\/x-www-form-urlencoded/);
      assert.equal(new URLSearchParams(request.postData()).get('password'), password);
      sequence += 1;
      return reply(200, {
        access_token: 'local-admin-fixture-' + sequence,
        token_type: 'bearer', expires_in: 900, must_change_password: passwordChange,
      });
    }
    assert.equal(request.headers().authorization, 'Bearer local-admin-fixture-' + sequence);
    if (pathname.endsWith('/me')) {
      if (profileUnavailable) return route.abort('failed');
      if (profileRevoked) return reply(401, { code: 200003, message: '当前登录已失效，请重新登录。', data: null });
      return reply(200, { code: 0, message: '查询成功。', data: {
        id: accountRole === 'admin' ? 1 : 2,
        username: 'test_staff', display_name: '联调账号', avatar: null,
        role: accountRole, is_active: true, must_change_password: passwordChange,
      } });
    }
    if (pathname.endsWith('/change-password')) {
      assert.deepEqual(request.postDataJSON(), { old_password: testPassword, new_password: newPassword });
      passwordChange = false;
      password = newPassword;
      return reply(200, { code: 0, message: '密码已修改。', data: null });
    }
    logoutCalls += 1;
    return reply(200, { code: 0, message: '已退出。', data: null });
  });

  await page.goto(adminUrl + '/security');
  await page.waitForURL('**/login');
  const login = page.getByRole('button', { name: '登录', exact: true });
  const usernameInput = page.getByPlaceholder('请输入账号', { exact: true });
  const passwordInput = page.getByPlaceholder('请输入密码', { exact: true });
  await usernameInput.fill('test_staff');
  await passwordInput.fill(testPassword);
  await login.click();
  await page.getByText('账号或密码不正确，请重新输入。', { exact: true }).waitFor();
  requestFailure = 'network';
  await page.reload();
  // 模拟浏览器只回填原生输入框，未把输入事件传给 Vue。
  const fillAutofillValue = (input, value) => { input.value = value; };
  await usernameInput.evaluate(fillAutofillValue, 'test_staff');
  await passwordInput.evaluate(fillAutofillValue, testPassword);
  await login.click();
  await page.getByText('暂时无法连接后台，请检查网络后重试。', { exact: true }).waitFor();
  requestFailure = 'validation';
  await login.click();
  await page.getByText('测试用账号字段提示。', { exact: true }).waitFor();
  requestFailure = 'rate-limit';
  await login.click();
  await page.getByText(/12 秒后重试/).waitFor();

  requestFailure = null;
  await login.click();
  await page.waitForURL('**/change-password');
  await page.goto(adminUrl + '/security');
  await page.waitForURL('**/change-password');
  await page.getByRole('heading', { name: '修改初始密码' }).waitFor();
  await page.getByPlaceholder('请输入当前密码', { exact: true }).fill(testPassword);
  await page.getByPlaceholder('请输入 15 至 128 位新密码', { exact: true }).fill(newPassword);
  await page.getByPlaceholder('请再次输入新密码', { exact: true }).fill(newPassword);
  await page.getByRole('button', { name: '修改密码', exact: true }).click();
  await page.waitForURL('**/login');
  assert.equal(await page.evaluate(() => sessionStorage.getItem('admin-session')), null);

  await usernameInput.fill('test_staff');
  await passwordInput.fill(newPassword);
  await login.click();
  await page.getByRole('heading', { name: '工作台', exact: true }).waitFor();
  await checkAdminRole(page, '运营人员');
  const shellFits = await page.locator('.admin-layout').evaluate((shell) =>
    shell.scrollWidth <= shell.clientWidth + 1 && document.documentElement.scrollWidth <= innerWidth + 1,
  );
  assert.ok(shellFits, '后台外壳不应横向溢出');
  await page.screenshot({
    path: path.join(outputDir, 'admin-workbench-' + page.viewportSize().width + '.png'),
  });
  await page.getByRole('navigation', { name: '后台导航' }).getByRole('menuitem', { name: '账号安全' }).click();
  await page.getByRole('heading', { name: '账号安全', exact: true }).waitFor();
  await page.getByRole('tab', { name: '账号安全' }).press('Delete');
  await page.getByRole('heading', { name: '工作台', exact: true }).waitFor();
  await page.getByRole('button', { name: '折叠侧栏' }).click();
  await page.getByRole('button', { name: '展开侧栏' }).click();

  profileUnavailable = true;
  await page.reload();
  await page.getByText('暂时无法确认登录状态', { exact: true }).waitFor();
  assert.ok(await page.evaluate(() => sessionStorage.getItem('admin-session')));
  profileUnavailable = false;
  await page.getByRole('button', { name: '重试', exact: true }).click();
  await page.getByRole('heading', { name: '工作台', exact: true }).waitFor();
  await page.goto(adminUrl + '/403');
  await page.getByText('当前账号没有访问权限', { exact: true }).waitFor();
  await page.getByRole('button', { name: '返回工作台' }).click();
  await page.goto(adminUrl + '/missing-fixture-page');
  await page.getByRole('main').getByText('页面不存在', { exact: true }).waitFor();
  await page.getByRole('button', { name: '返回工作台' }).click();

  await page.getByRole('button', { name: '个人中心' }).click();
  await page.getByText('退出登录', { exact: true }).click();
  await page.waitForURL('**/login');
  assert.equal(logoutCalls, 1);
  assert.equal(await page.evaluate(() => sessionStorage.getItem('admin-session')), null);

  accountRole = 'admin';
  await usernameInput.fill('test_staff');
  await passwordInput.fill(newPassword);
  await login.click();
  await page.getByRole('heading', { name: '工作台', exact: true }).waitFor();
  await checkAdminRole(page, '管理员');
  profileRevoked = true;
  await page.reload();
  await page.waitForURL('**/login');
  await page.getByText('当前登录已失效，请重新登录。', { exact: true }).waitFor();
  assert.equal(await page.evaluate(() => sessionStorage.getItem('admin-session')), null);
}

// 注入纯虚构响应，验证业务错误、损坏响应和切换页面后的旧响应保护。
async function checkClientDefenses(browser) {
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  try {
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    const fixture = {
      id: 1, name: '最新门店资料', introduction: '前端隔离验收', address: '', phone: '',
      open_time: '07:30:00', close_time: '21:30:00', online_booking_state: 'paused',
      images: [{ media_id: 1, usage_location: 'logo', url: 'http://127.0.0.1:5173/broken-fixture.png' }],
    };
    let mode = 'business';
    let pendingRoute;
    let releaseSlow;
    const slowReceived = new Promise((resolve) => { releaseSlow = resolve; });
    await page.route('**/broken-fixture.png', (route) => route.fulfill({ status: 404, body: '' }));
    await page.route('**/api/store', async (route) => {
      if (mode === 'slow') {
        pendingRoute = route;
        releaseSlow();
        return;
      }
      const status = mode === 'business' ? 404 : 200;
      const body = mode === 'business'
        ? { code: 300001, message: '验收用门店尚未配置。', data: null }
        : { code: 0, message: '查询成功。', data: mode === 'invalid' ? null : fixture };
      await route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
    });
    await page.goto('http://127.0.0.1:5173/', { waitUntil: 'networkidle' });
    await page.getByText('验收用门店尚未配置。', { exact: true }).waitFor();
    mode = 'invalid';
    await page.locator('.app-button').click();
    await page.getByText('门店资料暂时无法显示，请稍后重试。', { exact: true }).waitFor();
    mode = 'slow';
    await page.locator('.app-button').click();
    await slowReceived;
    await page.getByText('正在加载', { exact: true }).waitFor();
    await switchTab(page, '服务项目');
    mode = 'valid';
    await switchTab(page, '首页');
    await page.getByText(fixture.name, { exact: true }).waitFor();
    // 业务图片不可读时，应加载包内品牌图，并且结束图片加载状态。
    await page.waitForFunction(() => {
      const logo = document.querySelector('.store-hero__logo img');
      return logo?.getAttribute('src')?.includes('/static/brand/logo.webp') && logo.complete && logo.naturalWidth > 0;
    });
    await pendingRoute.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ code: 0, message: '查询成功。', data: { ...fixture, name: '应忽略的旧门店' } }),
    });
    // 给旧响应一个渲染周期，确认最后结果仍来自最新请求。
    await page.waitForTimeout(250);
    assert.equal(await page.locator('.store-hero__name').innerText(), fixture.name);
    assert.ok((await page.locator('.store-hero__summary').innerText()).includes('当前暂停接单'));
    assert.deepEqual(errors, []);
    console.log('client: 业务错误、损坏响应、加载反馈、图片回退、导航返回刷新和旧响应保护通过。');
  } finally {
    await context.close();
  }
}

// 启动独立浏览器，在三种屏宽验证页面布局、原生导航和可见交互反馈。
async function main() {
  const browser = await chromium.launch({
    headless: true,
    ...(process.env.PLAYWRIGHT_CHANNEL ? { channel: process.env.PLAYWRIGHT_CHANNEL } : {}),
  });
  try {
    const applications = target === 'all' ? ['client', 'admin'] : [target];
    for (const application of applications) {
      for (const width of [320, 390, 1440]) {
        const context = await browser.newContext({ viewport: { width, height: 1000 } });
        try {
          const page = await context.newPage();
          const errors = [];
          page.on('pageerror', (error) => errors.push(error.message));
          if (application === 'client') await checkClient(page);
          else await checkAdmin(page);
          const dimensions = await page.evaluate(() => ({
            viewport: innerWidth, content: document.documentElement.scrollWidth,
          }));
          assert.ok(dimensions.content <= dimensions.viewport + 1, '页面不应横向溢出');
          assert.deepEqual(errors, [], '页面不应存在运行错误');
          await page.screenshot({
            path: path.join(outputDir, 'frontend-' + application + '-' + width + '-' + expectedMode + '.png'),
            fullPage: true,
          });
          console.log(application + ' ' + width + 'px ' + expectedMode + ': 页面反馈、无溢出和无运行错误通过。');
        } finally {
          await context.close();
        }
      }
    }
    if (applications.includes('client') && expectedMode === 'online') {
      await checkClientDefenses(browser);
    }
  } finally {
    await browser.close();
  }
}

// 命令失败时提供明确反馈与非零退出码，供人工检查或后续自动化识别。
main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
