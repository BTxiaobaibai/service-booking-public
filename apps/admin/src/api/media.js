// 后台图片接口：以文件表单上传，业务表单保存后才建立使用关联。
import { http } from '#admin-http';

export async function uploadAdminImage(file, purpose, signal) {
  const form = new FormData();
  form.append('image', file);
  form.append('upload_purpose', purpose);
  const { data } = await http.post('/api/admin/media', form, { signal });
  return data;
}
