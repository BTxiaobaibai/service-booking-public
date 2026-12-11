// 门店管理接口：读取已保存配置，局部保存资料或规则，并上传尚未关联的图片。
import { http } from '#admin-http';
import { uploadAdminImage } from './media.js';

export async function getAdminStore(signal) {
  const result = await http.get('/api/admin/store', { signal });
  return result.data;
}

export async function saveAdminStore(changes, signal) {
  const result = await http.put('/api/admin/store', changes, { signal });
  return result.data;
}

export function uploadStorePhoto(file, usageLocation, signal) {
  return uploadAdminImage(file, usageLocation === 'logo' ? 'store_logo' : 'store_gallery', signal);
}
