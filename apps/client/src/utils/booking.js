// 预约页面共用日期、选时、手机号与提交编号规则。
const chinaOffsetMs = 8 * 60 * 60 * 1000;
const dayMs = 24 * 60 * 60 * 1000;
const datePattern = /^\d{4}-\d{2}-\d{2}$/;
const timePattern = /^(?:[01]\d|2[0-3]):[0-5]\d$/;
const weekdays = ['日', '一', '二', '三', '四', '五', '六'];

// 从门店时区快照取预约日期和时段，以起止时间计算实际服务时长。
export function formatBookingListTime(startAt, endAt) {
  const date = startAt.slice(0, 10);
  const day = new Date(date + 'T00:00:00Z').getUTCDay();
  const endDate = endAt.slice(0, 10);
  const formatDate = (value) => Number(value.slice(5, 7)) + '月' + Number(value.slice(8)) + '日';
  return {
    date: formatDate(date) + ' 周' + weekdays[day],
    range:
      startAt.slice(11, 16) +
      '–' +
      (date === endDate ? '' : formatDate(endDate) + ' ') +
      endAt.slice(11, 16),
    duration: Math.round((Date.parse(endAt) - Date.parse(startAt)) / 60000),
  };
}

// 将设备时钟转换为首店使用的北京时间，供接单管理展示预计区间。
export function formatBookingZoneTime(timestamp) {
  return new Date(timestamp + chinaOffsetMs).toISOString().slice(0, 16).replace('T', ' ');
}

// 按本门店的北京时间生成含今天的开放日期，避免跟随手机时区跨日。
export function bookingDates(daysAhead, now = Date.now()) {
  if (!Number.isInteger(daysAhead) || daysAhead < 0 || daysAhead > 30) return [];
  return Array.from({ length: daysAhead + 1 }, (_, index) => {
    const day = new Date(now + chinaOffsetMs + index * dayMs);
    const date = day.toISOString().slice(0, 10);
    const label =
      (index === 0 ? '今天 ' : index === 1 ? '明天 ' : '') +
      date.slice(5).replace('-', '月') +
      '日';
    return { date, label, weekday: '周' + weekdays[day.getUTCDay()] };
  });
}

// 确认页只接收合法的门店日期和整分钟服务起止时间。
export function isBookingDate(date) {
  if (typeof date !== 'string' || !datePattern.test(date)) return false;
  const value = new Date(date + 'T00:00:00Z');
  return Number.isFinite(value.getTime()) && value.toISOString().slice(0, 10) === date;
}

// 门店日期按日历进退，跨月、跨年时与设备所在时区无关。
export function shiftBookingDate(date, days) {
  if (!isBookingDate(date) || !Number.isInteger(days)) return '';
  return new Date(Date.parse(date + 'T00:00:00Z') + days * dayMs).toISOString().slice(0, 10);
}

// 核对选时接口或页面跳转携带的服务区间。
export function isBookingTimeRange(start, end) {
  return (
    typeof start === 'string' &&
    typeof end === 'string' &&
    timePattern.test(start) &&
    timePattern.test(end) &&
    start < end
  );
}

// 移除路由中的无效 ID，避免发出错误请求。
export function bookingRouteId(value) {
  if (typeof value !== 'string' || !/^[1-9]\d*$/.test(value)) return null;
  const id = Number(value);
  return Number.isSafeInteger(id) ? id : null;
}

// 优先采用平台随机 UUID。无该能力时生成防重编号，编号不承担认证用途。
function newRequestId() {
  if (typeof globalThis.crypto?.randomUUID === 'function') return globalThis.crypto.randomUUID();
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (symbol) => {
    const value = Math.floor(Math.random() * 16);
    return (symbol === 'x' ? value : (value & 3) | 8).toString(16);
  });
}

// 相同正文重试复用编号。改时间或备注时视为新的提交意图。
export function bookingAttempt(previous, body) {
  const signature = JSON.stringify(body);
  return previous?.signature === signature ? previous : { signature, requestId: newRequestId() };
}

// 预约电话仅允许个人资料接口支持的 11 位大陆手机号。
export function bookingPhoneError(value) {
  return /^1[3-9][0-9]{9}$/.test(value) ? '' : '请输入有效的 11 位手机号。';
}
