// 用户端构建配置：加载接口地址，启用 uni-app，并设置 H5 开发端口。
import { defineConfig, loadEnv } from 'vite';
import uniModule from '@dcloudio/vite-plugin-uni';

// 官方编译插件为 CommonJS 导出，兼容当前 Node 的模块导入方式。
const uni = uniModule.default || uniModule;

// 生成用户端构建配置：用于H5和微信编译流程，按运行模式设置接口地址和插件。
export default defineConfig(({ mode }) => {
  // 同名进程变量优先于环境文件；VITE_变量会进入构建产物，只能放公开信息。
  const env = loadEnv(mode, process.cwd(), 'VITE_');
  const apiBaseUrl =
    process.env.VITE_API_BASE_URL ||
    env.VITE_API_BASE_URL ||
    (mode === 'development' ? 'http://127.0.0.1:8000' : '');
  // 在编译阶段拒绝缺失地址或错误协议，避免发布后才发现请求配置错误。
  if (!apiBaseUrl || !/^https?:\/\//.test(apiBaseUrl)) {
    throw new Error('请显式设置有效的 VITE_API_BASE_URL，再构建目标环境。');
  }
  return {
    // uni插件负责将Vue页面编译为H5或微信目标，define注入两端共用的接口地址。
    plugins: [uni()],
    define: { 'import.meta.env.VITE_API_BASE_URL': JSON.stringify(apiBaseUrl) },
    // 同一H5服务接受本机和局域网连接；微信目标仍由开发者工具运行。
    server: { host: '0.0.0.0', port: 5173, strictPort: true },
  };
});
