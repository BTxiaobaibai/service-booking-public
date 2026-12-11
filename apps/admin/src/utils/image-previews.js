// 后台图片地址：已保存图片使用展示图，上传草稿使用本地文件预览。
import { onBeforeUnmount, watch } from 'vue';

// 统一读取后台展示地址；缺少展示图时由组件显示占位。
export function imagePreviewUrl(photo) {
  return photo?.localPreviewUrl || photo?.display_image?.url || undefined;
}

// 管理表单中的本地图像地址，草稿移除、保存、取消或离页后释放。
export function useUploadPreviews(readPhotos) {
  const urls = new Set();

  // 上传成功后先用浏览器已经选中的文件回显。
  function createPreview(file) {
    const url = URL.createObjectURL(file);
    urls.add(url);
    return url;
  }

  // 更新图片列表后释放不再使用的文件，排序时保留在用的地址。
  function releaseUnused(activeUrls) {
    const active = new Set(activeUrls);
    for (const url of urls) {
      if (!active.has(url)) {
        URL.revokeObjectURL(url);
        urls.delete(url);
      }
    }
  }

  watch(() => readPhotos().map((photo) => photo.localPreviewUrl), releaseUnused, {
    flush: 'post',
  });
  onBeforeUnmount(() => releaseUnused([]));
  return createPreview;
}
