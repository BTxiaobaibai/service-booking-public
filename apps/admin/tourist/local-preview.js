// 为后台开发和本地预览提供独立的游客静态包服务。
import { execFileSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { resolve } from 'node:path';
import process from 'node:process';
import { fileURLToPath } from 'node:url';
import { preview } from 'vite';

const configFile = fileURLToPath(new URL('./vite.config.js', import.meta.url));
const touristIndex = new URL('../dist-tourist/index.html', import.meta.url);

// 管理游客静态服务的启动和关闭，正式构建时不加载本插件。
export function touristLocalPreview() {
  let touristServer;

  // 启动游客静态包，只在已有构建产物时提供预览。
  async function startTouristPreview() {
    if (!existsSync(touristIndex)) {
      throw new Error('缺少游客构建产物，请先运行 npm run build:tourist。');
    }
    touristServer = await preview({ configFile });
  }

  // 正式开发或预览服务关闭时，释放游客端口。
  async function closeTouristPreview() {
    await touristServer?.close();
  }

  return {
    name: 'ruoyao-tourist-local-preview',

    // 等正式开发服务真正启动时再建包，避免在 Vite 重启时与旧服务抢端口。
    async buildStart() {
      const vitePackage = import.meta.resolve('vite/package.json');
      const viteBin = fileURLToPath(new URL('./bin/vite.js', vitePackage));
      execFileSync(process.execPath, [viteBin, 'build', '--config', configFile], {
        env: { ...process.env, NODE_ENV: 'production' },
        stdio: 'inherit',
      });
      await startTouristPreview();
    },

    // 联调生产包时直接提供两个已构建的站点。
    async configurePreviewServer(server) {
      const { root, build } = server.config;
      if (!existsSync(resolve(root, build.outDir, 'index.html'))) {
        throw new Error('缺少正式后台构建产物，请先运行 npm run build。');
      }
      await startTouristPreview();
    },

    closeServer: closeTouristPreview,
    closePreviewServer: closeTouristPreview,
  };
}
