// 门店展示规则：集中占位文案、公开图片分组与坐标检查，保留接口原始空值。
export const STORE_DEFAULT_LOGO = '/static/brand/logo.webp';
export const STORE_DISPLAY_DEFAULTS = Object.freeze({
  introduction: '门店介绍待完善',
  phone: '联系电话暂未提供',
  wechat_contact: '微信联系方式暂未提供',
  address: '门店地址待补充',
});

// 格式化门店文字：展示时使用占位；动作调用不传fallback，始终获得真实值或空串。
export function formatStoreText(value, fallback = '') {
  return typeof value === 'string' ? value.trim() || fallback : fallback;
}

// 按使用位置取公开图片：过滤不可用项并复制排序，不修改接口数组或伪造默认媒体记录。
export function getStoreImages(store, usageLocation) {
  if (!Array.isArray(store?.images)) return [];
  return store.images
    .filter(
      (image) =>
        image &&
        image.usage_location === usageLocation &&
        image.is_visible !== false &&
        Number.isInteger(image.media_id) &&
        image.media_id > 0 &&
        typeof image.url === 'string' &&
        /^https?:\/\/\S+$/i.test(image.url),
    )
    .sort((left, right) => {
      const leftOrder = Number.isInteger(left.group_sort_order) ? left.group_sort_order : 0;
      const rightOrder = Number.isInteger(right.group_sort_order) ? right.group_sort_order : 0;
      return leftOrder - rightOrder || left.media_id - right.media_id;
    });
}

// 检查门店导航坐标：两项须为范围内的数值，null和缺项不可用，合法的0不当空值。
export function hasStoreCoordinates(store) {
  return (
    Number.isFinite(store?.latitude) &&
    Number.isFinite(store?.longitude) &&
    store.latitude >= -90 &&
    store.latitude <= 90 &&
    store.longitude >= -180 &&
    store.longitude <= 180
  );
}
