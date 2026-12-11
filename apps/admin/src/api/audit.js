// 后台操作日志接口：将查询条件和页码交给服务端，只读取摘要。
import { http } from '#admin-http';

// 省略空筛选项，显式保留登录记录开关的 false。
export async function listAuditLogs(
  { date, category, result, include_session_successes, limit, offset },
  signal,
) {
  const params = { limit, offset };
  if (date) params.date = date;
  if (category) params.category = category;
  if (result) params.result = result;
  if (typeof include_session_successes === 'boolean') {
    params.include_session_successes = include_session_successes;
  }
  const { data } = await http.get('/api/admin/audit-logs', { params, signal });
  return data;
}
