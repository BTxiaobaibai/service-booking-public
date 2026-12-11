// 微信开发包的启动诊断：项目事件和公开 API 共用 App.onLaunch 的时钟基准。
const enabled = import.meta.env?.DEV === true;
const homePath = 'pages/index/index';
const entryTypes = ['navigation', 'render', 'script', 'loadPackage'];
const launchMetrics = ['appLaunch', 'downloadPackage', 'evaluateScript'];
const renderMetrics = ['firstRender', 'firstPaint', 'firstContentfulPaint'];
let launchAt;
let stages;

export function getStartupContext(at = Date.now()) {
  if (!enabled || launchAt === undefined) return {};
  return { launchId: launchAt, sinceLaunchMs: Math.max(0, at - launchAt) };
}

function logStartup(event, details = {}) {
  if (!enabled) return;
  // eslint-disable-next-line no-console -- 仅开发包记录固定事件名和安全计时字段。
  console.info('[startup]', { event, ...getStartupContext(), ...details });
}

// 项目事件只记第一次，切回首页、下拉刷新仍可用同一 launchId 看 API。
export function markStartup(event) {
  if (!enabled || !stages || stages.has(event)) return;
  stages.add(event);
  logStartup(event);
}

function recordPlatformEntries(entries, seen) {
  if (!Array.isArray(entries)) return;
  for (const entry of entries) {
    if (!launchMetrics.includes(entry?.name) && !renderMetrics.includes(entry?.name)) continue;
    if (renderMetrics.includes(entry.name) && typeof entry.path === 'string' && entry.path) {
      const [path] = entry.path.split('?');
      if (path !== homePath && path !== '/' + homePath) continue;
    }
    // 平台指标可能在 App.onLaunch 前发生；不把它的时间字段换算成项目相对时钟。
    const durationMs = Number.isFinite(entry.duration) ? entry.duration : null;
    const platformStartTime = Number.isFinite(entry.startTime) ? entry.startTime : null;
    const key = JSON.stringify([entry.name, platformStartTime, durationMs]);
    if (seen.has(key)) continue;
    seen.add(key);
    logStartup(entry.name, { durationMs, platformStartTime });
  }
}

export function startStartupTiming(platform) {
  if (!enabled || launchAt !== undefined) return;
  launchAt = Date.now();
  stages = new Set();
  markStartup('app-launch-hook');

  const seen = new Set();
  try {
    const performance = platform.getPerformance?.();
    if (!performance) {
      markStartup('platform-performance-unavailable');
      return;
    }
    const observer = performance.createObserver?.((list) => {
      recordPlatformEntries(list.getEntries(), seen);
    });
    // 订阅未来数据，并补读 onLaunch 前已缓冲的包下载、脚本等数据。
    const supported = observer?.supportedEntryTypes;
    const types =
      Array.isArray(supported) && supported.length
        ? entryTypes.filter((type) => supported.includes(type))
        : entryTypes;
    if (observer && types.length) {
      observer.observe({ entryTypes: types });
      setTimeout(() => observer.disconnect?.(), 30_000);
    }
    recordPlatformEntries(performance.getEntries?.(), seen);
  } catch {
    // 旧基础库或指标不可用时仍保留应用、页面和请求日志。
    markStartup('platform-performance-unavailable');
  }
}
