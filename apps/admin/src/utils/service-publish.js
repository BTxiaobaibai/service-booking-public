// 项目上下架：确认后只提交发布状态，已有资料随服务端响应回显。
import { ElMessageBox } from 'element-plus';
import { saveAdminService } from '../api/services.js';

export async function confirmServicePublish(item, signal) {
  const publish = !item.published;
  const action = publish ? '上架' : '下架';
  let effect = '下架后顾客无法浏览或新约此项目，已有预约继续处理。';
  if (publish) {
    effect =
      item.business_type === 'wellness'
        ? '上架后顾客可浏览并按门店规则预约。'
        : '上架后顾客可在生活服务价目中查看。';
  }
  try {
    await ElMessageBox.confirm(
      '确认' + action + '「' + item.name + '」？' + effect,
      '确认' + action,
      {
        type: 'warning',
        confirmButtonText: '确认' + action,
        cancelButtonText: '取消',
      },
    );
  } catch {
    return null;
  }
  if (signal.aborted) return null;
  return saveAdminService(item.id, { published: publish }, signal);
}
