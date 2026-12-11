// 用户端健康请求：通过 uni.request 查询后端状态，并校验接口响应。
// 查询后端状态：供用户端连接检测调用，用Promise将平台回调转换为可await的结果。
export function getHealth(apiBaseUrl) {
  // 执行请求并接收完成回调：用于本次健康查询，成功resolve、失败reject。
  return new Promise((resolve, reject) => {
    // uni.request兼容H5和微信目标；GET只查状态，5秒超时后走失败处理。
    uni.request({
      url: `${apiBaseUrl.replace(/\/$/, '')}/health`,
      method: 'GET',
      timeout: 5000,
      // 处理HTTP响应：用于健康查询成功回调，继续校验状态和字段后再交给页面。
      success(response) {
        const data = response.data;
        if (
          response.statusCode !== 200 ||
          data?.status !== 'ok' ||
          data?.service !== 'service-booking-api' ||
          typeof data?.version !== 'string' ||
          !['development', 'test', 'production'].includes(data?.environment)
        ) {
          reject(new Error('接口响应不符合健康检查约定'));
          return;
        }
        // 只有通过约定校验的数据才交给页面，更新真实连接状态。
        resolve(data);
      },
      // 处理网络失败：用于健康查询失败回调，将断网或超时交给页面展示并重试。
      fail() {
        reject(new Error('无法连接后端，请检查接口地址及服务状态'));
      },
    });
  });
}
