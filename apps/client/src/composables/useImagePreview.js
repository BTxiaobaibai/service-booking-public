// 图片原图组预览：平时由页面加载展示图，点击时才读取原图并处理过期签名。
import { onHide } from '@dcloudio/uni-app';
import { onScopeDispose } from 'vue';
import { getImageExpiry, getPublicImageUrl } from '../utils/format.js';
import { getStartupContext } from '../utils/startup-timing.js';

// 预览接口只反馈调用结果；日志记录已存文件大小及调用时序，不探测原图网络。
function logPreview(event, details) {
  if (!import.meta.env?.DEV) return;
  // eslint-disable-next-line no-console -- 开发包仅记录媒体编号、大小及时间，不记录签名链接。
  console.info('[image-preview]', { event, ...getStartupContext(), ...details });
}

// reload 是所在页面的原查询，用于点击时重签并核对图片是否仍可见。
export function useImagePreview(reload) {
  let version = 0;
  let opening = false;

  // 离开页面或卸载后，旧查询即使成功也不能打开预览。
  function cancelPreview() {
    version++;
    opening = false;
  }

  // getImages 读取当前组，mediaId 保证刷新后仍从用户点击的对应图片开始。
  async function openPreview(getImages, mediaId) {
    if (opening) return;
    const pendingVersion = version;
    const tappedAt = Date.now();
    let signatureRefreshMs = null;
    opening = true;
    try {
      let images = getImages();
      if (images.some((image) => getImageExpiry(image) <= Date.now())) {
        const refreshStartedAt = Date.now();
        await reload();
        signatureRefreshMs = Date.now() - refreshStartedAt;
        if (pendingVersion !== version) return;
        images = getImages();
      }

      const validImages = images.filter(
        (image) => getPublicImageUrl(image) && getImageExpiry(image) > Date.now(),
      );
      const selected = validImages.find((image) => image.media_id === mediaId);
      const current = getPublicImageUrl(selected);
      const details = {
        mediaId,
        originalBytes: Number.isSafeInteger(selected?.byte_size) ? selected.byte_size : null,
        imageCount: validImages.length,
        signatureRefreshMs,
      };
      if (!current) {
        logPreview('unavailable', { ...details, elapsedSinceTapMs: Date.now() - tappedAt });
        uni.showToast({ title: '图片暂时无法查看', icon: 'none' });
        return;
      }

      const calledAt = Date.now();
      logPreview('open-requested', { ...details, elapsedSinceTapMs: calledAt - tappedAt });
      // 等平台回报调用结束再解锁，只覆盖原生预览拉起阶段。
      await new Promise((resolve) => {
        uni.previewImage({
          current,
          urls: validImages.map(getPublicImageUrl),
          // success 只记录平台接受调用的时间。
          success: () =>
            logPreview('open-accepted', {
              mediaId,
              previewCallMs: Date.now() - calledAt,
            }),
          // 预览失败时保留诊断时序，旧页面不再弹出提示。
          fail: () => {
            logPreview('open-failed', { mediaId, previewCallMs: Date.now() - calledAt });
            if (pendingVersion === version)
              uni.showToast({ title: '图片暂时无法查看', icon: 'none' });
          },
          complete: resolve,
        });
      });
    } catch {
      if (pendingVersion === version) uni.showToast({ title: '图片暂时无法查看', icon: 'none' });
    } finally {
      if (pendingVersion === version) opening = false;
    }
  }

  onHide(cancelPreview);
  onScopeDispose(cancelPreview);
  return openPreview;
}
