// 后台账号管理接口：分页查询、创建运营账号、变更访问状态和重置密码。
import { http } from '#admin-http';

const usersPath = '/api/admin/users';

// 将已应用的编号、昵称和登录方式交给服务端分页。
export async function listAdminUsers({ userId, keyword, loginType, offset, limit }, signal) {
  const params = { offset, limit };
  if (userId !== null) params.user_id = userId;
  if (keyword) params.keyword = keyword;
  if (loginType) params.login_type = loginType;
  const { data } = await http.get(usersPath, { params, signal });
  return data;
}

// 顾客档案按实际预约结果筛选后，再由后端分页。
export async function listCustomerBookingHistory(id, { result, offset, limit }, signal) {
  const params = { offset, limit };
  if (result) params.result = result;
  const { data } = await http.get(usersPath + '/' + id + '/booking-history', { params, signal });
  return data;
}

// 顾客档案读取该顾客的完整限制历史，包括已到期和已解除的旧限制。
export async function listCustomerRestrictionHistory(id, { offset, limit }, signal) {
  const { data } = await http.get(usersPath + '/' + id + '/restriction-history', {
    params: { offset, limit },
    signal,
  });
  return data;
}

// 创建独立运营密码账号，后端负责保存临时密码并标记首次改密。
export async function createOperator(username, password, signal) {
  const { data } = await http.post(usersPath, { username, password, role: 'operator' }, { signal });
  return data;
}

// 按本次确认的操作提交角色或启停字段，省略另一项。
export function updateAdminUserAccess(id, changes, signal) {
  return http.put(usersPath + '/' + id + '/access', changes, { signal });
}

// 管理员用自己的当前密码确认，并为目标设置临时密码。
export function resetAdminUserPassword(id, adminPassword, temporaryPassword, signal) {
  return http.post(
    usersPath + '/' + id + '/reset-password',
    { admin_password: adminPassword, temporary_password: temporaryPassword },
    { signal },
  );
}
