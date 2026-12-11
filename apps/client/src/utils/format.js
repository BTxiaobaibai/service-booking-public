// 页面展示格式：统一营业时间、服务金额和公开图片地址的读取。
export function formatBusinessHours(openTime, closeTime) {
  return openTime && closeTime ? openTime.slice(0, 5) + '—' + closeTime.slice(0, 5) : '待完善';
}

// 公开商品继续使用接口的整数分，显示时格式化成元并保留必要的小数。
export function formatServicePrice(priceCent) {
  const yuan = Math.floor(priceCent / 100);
  const cents = priceCent % 100;
  return '¥' + yuan + (cents ? '.' + String(cents).padStart(2, '0').replace(/0$/, '') : '');
}

// 详情长图按原尺寸比例留出空间；过长的图在预览中查看全幅。
export function getMediaAspectPadding(image) {
  const { width_px: width, height_px: height } = image;
  if (!Number.isInteger(width) || !Number.isInteger(height) || width <= 0 || height <= 0) {
    return '75%';
  }
  return Math.min((height / width) * 100, 180) + '%';
}

// 签名图片携带实际过期时间，缺少有效时间的普通地址没有这一限制。
export function getImageExpiry(image) {
  const timestamp = Date.parse(image?.expires_at);
  return Number.isFinite(timestamp) ? timestamp : Infinity;
}

// 预览按已授权的图片对象读取原图地址；隐藏图片不可见。
export function getPublicImageUrl(image) {
  const url = image?.url;
  return image?.is_visible !== false && typeof url === 'string' && /^https?:\/\/\S+$/i.test(url)
    ? url
    : '';
}

// 普通浏览只取展示图，即使缩略图缺失或过期也保留占位。
export function getDisplayImageUrl(image) {
  if (image?.is_visible === false || getImageExpiry(image?.display_image) <= Date.now()) return '';
  return getPublicImageUrl(image?.display_image);
}
