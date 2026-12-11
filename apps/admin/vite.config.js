// 管理端构建配置：加载接口地址，启用 Vue，并设置本地开发端口。
import { existsSync } from 'node:fs';
import { defineConfig, loadEnv } from 'vite';
import vue from '@vitejs/plugin-vue';

// 生成管理端配置：设置接口地址，开发和预览时按配置接入游客静态包。
export default defineConfig(async ({ command, mode }) => {
  // loadEnv读取对应模式的VITE_配置；进程变量优先于文件，且这些值会公开到前端。
  const env = loadEnv(mode, process.cwd(), 'VITE_');
  const apiBaseUrl =
    process.env.VITE_API_BASE_URL ||
    env.VITE_API_BASE_URL ||
    (mode === 'development' ? 'http://127.0.0.1:8000' : '');
  // 提前拒绝空地址和非HTTP(S)协议，避免把错误地址打进发布包。
  if (!apiBaseUrl || !/^https?:\/\//.test(apiBaseUrl)) {
    throw new Error('请显式设置有效的 VITE_API_BASE_URL，再构建目标环境。');
  }

  const plugins = [vue()];
  const touristPreview = new URL('./tourist/local-preview.js', import.meta.url);
  let touristEnabled =
    (process.env.VITE_TOURIST_ENABLED ?? env.VITE_TOURIST_ENABLED ?? 'true') === 'true';
  let proxy;

  if (command === 'serve' && touristEnabled) {
    // 正式构建可单独执行，本地运行时才加载游客预览逻辑。
    touristEnabled = existsSync(touristPreview);
    if (touristEnabled) {
      const { touristLocalPreview } = await import(touristPreview.href);
      plugins.push(touristLocalPreview());
      proxy = { '/tourist/': 'http://127.0.0.1:5176' };
    }
  }

  return {
    // 将同一个入口开关交给前端和本地代理。
    plugins,
    define: {
      'import.meta.env.VITE_API_BASE_URL': JSON.stringify(apiBaseUrl),
      'import.meta.env.VITE_TOURIST_ENABLED': JSON.stringify(String(touristEnabled)),
    },
    // 只监听本机；端口占用就报错，不自动换端口导致访问地址变化。
    server: { host: '127.0.0.1', port: 5174, strictPort: true, proxy },
    preview: { port: 5174 },
  };
});
