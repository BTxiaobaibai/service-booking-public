// 管理端健康请求：通过 axios 查询后端状态，并校验接口响应。
import axios from 'axios';

// 查询后端状态：供管理端连接检测调用，校验响应后返回数据，失败交给页面处理。
export async function getHealth(apiBaseUrl) {
  // 去掉地址末尾的斜杠再拼路径；超时防止页面一直停在加载状态。
  const response = await axios.get(`${apiBaseUrl.replace(/\/$/, '')}/health`, {
    timeout: 5000,
  });
  const data = response.data;
  // 收到HTTP响应不等于业务成功，继续检查服务标识、版本和环境字段。
  if (
    response.status !== 200 ||
    data?.status !== 'ok' ||
    data?.service !== 'service-booking-api' ||
    typeof data?.version !== 'string' ||
    !['development', 'test', 'production'].includes(data?.environment)
  ) {
    throw new Error('接口响应不符合健康检查约定');
  }
  return data;
}
