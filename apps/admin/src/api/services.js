// 项目与分类接口：复用后台分页、局部更新、上下架和图片上传。
import { http } from '#admin-http';
import { uploadAdminImage } from './media.js';

const servicePath = '/api/admin/services';
const categoryPath = servicePath + '/categories';

export async function listAdminCategories(signal) {
  const { data } = await http.get(categoryPath, { signal });
  return data.items;
}

export async function saveAdminCategory(id, changes, signal) {
  const result = id
    ? await http.put(categoryPath + '/' + id, changes, { signal })
    : await http.post(categoryPath, changes, { signal });
  return result.data;
}

export function deleteAdminCategory(id, signal) {
  return http.delete(categoryPath + '/' + id, { signal });
}

export async function listAdminServices({ businessType, categoryId, offset, limit }, signal) {
  const params = { offset, limit };
  if (businessType) params.business_type = businessType;
  if (categoryId) params.category_id = categoryId;
  const { data } = await http.get(servicePath, { params, signal });
  return data;
}

export async function getAdminService(id, signal) {
  const { data } = await http.get(servicePath + '/' + id, { signal });
  return data;
}

export async function saveAdminService(id, changes, signal) {
  const result = id
    ? await http.put(servicePath + '/' + id, changes, { signal })
    : await http.post(servicePath, changes, { signal });
  return result.data;
}

export function deleteAdminService(id, signal) {
  return http.delete(servicePath + '/' + id, { signal });
}

export function uploadServicePhoto(file, group, signal) {
  return uploadAdminImage(file, group === 'cover' ? 'service_cover' : 'service_detail', signal);
}
