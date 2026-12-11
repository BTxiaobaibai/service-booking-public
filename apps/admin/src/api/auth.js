// 后台认证接口：适配登录表单、本人资料、改密和服务端退出。
import { http, RequestError } from '#admin-http';

const authPath = '/api/admin/auth';

// 解析登录返回，令牌期限由后端按秒提供。
export async function loginAdmin(username, password) {
  const form = new URLSearchParams({ username, password });
  const token = await http.post(authPath + '/login', form, {
    skipAuth: true,
    responseKind: 'token',
  });
  if (
    typeof token?.access_token !== 'string' ||
    !/^[a-zA-Z0-9._~-]+$/.test(token.access_token) ||
    token.token_type !== 'bearer' ||
    !Number.isSafeInteger(token.expires_in) ||
    token.expires_in <= 0 ||
    typeof token.must_change_password !== 'boolean'
  ) {
    throw new RequestError('登录结果暂时无法使用，请重试。');
  }
  return token;
}

// 本人资料是角色和改密状态的权威来源。
export async function getAdminAccount(accountVerificationToken) {
  const { data } = await http.get(authPath + '/me', { accountVerificationToken });
  if (
    !Number.isSafeInteger(data?.id) ||
    data.id <= 0 ||
    !['admin', 'operator'].includes(data.role) ||
    data.is_active !== true ||
    typeof data.must_change_password !== 'boolean'
  ) {
    throw new RequestError('无法确认当前后台账号，请重新登录。');
  }
  return data;
}

// 个人资料页保存当前账号的显示名称。
export async function saveAdminProfile(displayName, signal) {
  const { data } = await http.put('/api/admin/profile', { display_name: displayName }, { signal });
  return data;
}

// 个人资料页上传当前账号的头像，文件表单沿用后端 image 字段。
export async function saveAdminAvatar(file, signal) {
  const form = new FormData();
  form.append('image', file);
  const { data } = await http.post('/api/admin/profile/avatar', form, { signal });
  return data;
}

// 修改当前登录账号自己的密码。
export function changeAdminPassword(oldPassword, newPassword) {
  return http.post(authPath + '/change-password', {
    old_password: oldPassword,
    new_password: newPassword,
  });
}

// 由服务端作废账号的旧后台令牌。
export function logoutAdmin() {
  return http.post(authPath + '/logout');
}
