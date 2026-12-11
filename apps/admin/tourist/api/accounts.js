// 模拟运营账号与个人资料。演示操作者使用 tourist 身份，运营账号只在数据表中展示。
import { RequestError } from '../../src/api/response.js';
import { demoData, storeTime } from '../fixtures/data.js';
import { byId, logAction, matchesText, nextId, withinPage } from './data-utils.js';
import { saveDemoImage } from './catalog.js';

export function listAccounts(params) {
  const rows = demoData.users.filter((row) => {
    if (params.user_id && params.user_id !== row.id) return false;
    if (params.login_type === 'wechat' && !row.has_wechat_identity) return false;
    if (params.login_type === 'password' && !row.username) return false;
    return (
      !params.keyword ||
      [row.display_name, row.username].some((value) => matchesText(value, params.keyword))
    );
  });
  return withinPage(
    rows.sort((a, b) => b.id - a.id),
    params,
  );
}

export function addOperator(body) {
  const username = body.username.trim().toLowerCase();
  if (
    demoData.users.some((row) => row.username === username) ||
    username === demoData.account.username
  ) {
    throw new RequestError('这个演示账号已存在。', 409, 200014);
  }
  const saved = {
    id: nextId('users'),
    username,
    display_name: null,
    role: 'operator',
    has_wechat_identity: false,
    is_active: true,
    must_change_password: true,
    booking_phone_masked: null,
  };
  demoData.users.push(saved);
  logAction('account', 'create_user', saved.id);
  return saved;
}

export function changeAccess(id, changes) {
  const user = byId(demoData.users, id, '账号');
  if (Object.hasOwn(changes, 'role')) user.role = changes.role;
  if (Object.hasOwn(changes, 'is_active')) user.is_active = changes.is_active;
  logAction('account', 'update_access', id);
  return user;
}

export function resetPassword(id, body) {
  const user = byId(demoData.users, id, '账号');
  if (body.admin_password !== demoData.password) {
    logAction('account', 'reset_password_verify', id, 'denied');
    throw new RequestError('演示当前密码不正确。', 401, 200005);
  }
  user.must_change_password = true;
  logAction('account', 'reset_password', id);
  return null;
}

export function changePassword(body) {
  if (body.old_password !== demoData.password) {
    logAction('login', 'change_password', demoData.account.id, 'denied');
    throw new RequestError('演示当前密码不正确。', 401, 200005);
  }
  if (body.old_password === body.new_password)
    throw new RequestError('请设置不同的演示密码。', 422);
  demoData.password = body.new_password;
  logAction('account', 'change_password', demoData.account.id);
  return null;
}

export function saveProfile(body) {
  demoData.account.display_name = body.display_name;
  return demoData.account;
}

export function saveAvatar(file) {
  demoData.account.avatar = saveDemoImage(file);
  return demoData.account;
}

export function listLogs(params) {
  return withinPage(
    demoData.logs.filter((row) => {
      if (params.date && row.occurred_at.slice(0, 10) !== params.date) return false;
      if (params.category && row.category !== params.category) return false;
      if (params.result && row.result !== params.result) return false;
      return (
        params.include_session_successes ||
        row.result !== 'success' ||
        !['login', 'logout', 'wechat_login', 'wechat_logout'].includes(row.action)
      );
    }),
    params,
  );
}

export function enterDemoAccount() {
  logAction('login', 'login', demoData.account.id);
  return { ...demoData.account };
}

export function leaveDemoAccount() {
  logAction('login', 'logout', demoData.account.id);
  return { occurred_at: storeTime() };
}
