// 公开门店接口：读取门店摘要并检查首屏必要字段，供首页和后续门店页面复用。
import { request, RequestError } from './request.js';

const bookingStates = ['open', 'paused', 'outside_business_hours'];

// 查询公开门店：不要求登录，返回后端业务体，缺失必要资料时走统一失败状态。
export async function getStore() {
  const response = await request('/api/store');
  const store = response.data;
  if (
    !store ||
    !Number.isInteger(store.id) ||
    typeof store.name !== 'string' ||
    !store.name.trim() ||
    typeof store.open_time !== 'string' ||
    typeof store.close_time !== 'string' ||
    !bookingStates.includes(store.online_booking_state) ||
    !Array.isArray(store.images)
  ) {
    throw new RequestError('门店资料暂时无法显示，请稍后重试。', { statusCode: 200 });
  }
  return response;
}
