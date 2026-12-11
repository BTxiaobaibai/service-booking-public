// 公开项目接口：检查查询条件和回包，按业务类型读取完整目录与项目详情。
import { getImageExpiry, getPublicImageUrl } from '../utils/format.js';
import { request, RequestError } from './request.js';

const businessTypes = ['wellness', 'life_service'];
export const HOME_SERVICES_CACHE_KEY = 'home-services:preview';

// 完整目录按业务类型缓存，与首页固定两项的查询分开。
export function serviceCatalogCacheKey(businessType) {
  return 'service-catalog:' + businessType;
}

// 复用目录时只考虑会展示的封面，以最早需要换签的时间为界。
export function getEarliestServiceCoverExpiry(items) {
  let earliest = Infinity;
  for (const item of items) {
    const display = item.cover?.display_image;
    if (item.cover?.is_visible !== false && getPublicImageUrl(display)) {
      earliest = Math.min(earliest, getImageExpiry(display));
    }
  }
  return earliest;
}

// 校验路由或分类编号：请求和目录数据都使用可安全比较的正整数。
function isPositiveId(value) {
  return Number.isSafeInteger(value) && value > 0;
}

// 校验列表或详情的展示字段：价格保留整数分，生活服务时长保持空值。
function isService(item) {
  return (
    isPositiveId(item?.id) &&
    isPositiveId(item.category_id) &&
    typeof item.name === 'string' &&
    item.name.trim().length > 0 &&
    typeof item.category_name === 'string' &&
    item.category_name.trim().length > 0 &&
    Number.isSafeInteger(item.price_cent) &&
    item.price_cent >= 0 &&
    (item.sort_order === undefined ||
      (Number.isSafeInteger(item.sort_order) && item.sort_order >= 0)) &&
    item.published !== false &&
    (item.business_type === 'wellness'
      ? Number.isInteger(item.duration_minutes) && item.duration_minutes > 0
      : item.business_type === 'life_service' && item.duration_minutes == null)
  );
}

// 读取指定类型的上架项目：省略limit时返回offset之后的全部匹配项目。
export async function getServices({ businessType, categoryId, offset = 0, limit } = {}) {
  if (
    !businessTypes.includes(businessType) ||
    (categoryId != null && !isPositiveId(categoryId)) ||
    !Number.isInteger(offset) ||
    offset < 0 ||
    offset > 1000000 ||
    (limit !== undefined && (!Number.isInteger(limit) || limit < 1 || limit > 100))
  ) {
    throw new RequestError('项目筛选条件有误，请重新选择。');
  }
  let path = '/api/services?business_type=' + businessType;
  if (offset !== 0 || limit !== undefined) path += '&offset=' + offset;
  if (limit !== undefined) path += '&limit=' + limit;
  if (categoryId != null) path += '&category_id=' + categoryId;

  const response = await request(path);
  const page = response.data;
  if (
    !Array.isArray(page?.items) ||
    !Number.isSafeInteger(page.total) ||
    page.total < 0 ||
    page.offset !== offset ||
    page.limit !== (limit ?? null) ||
    (limit === undefined
      ? page.items.length !== Math.max(0, page.total - offset)
      : page.items.length > limit) ||
    !page.items.every(
      (item) =>
        isService(item) &&
        item.business_type === businessType &&
        (categoryId == null || item.category_id === categoryId),
    )
  ) {
    throw new RequestError('项目列表暂时无法显示，请稍后重试。', { statusCode: 200 });
  }
  return response;
}

// 首页复用公开项目校验，并确认回包只包含所选养生分类的前两项。
export async function getHomeServicePreview() {
  const response = await request('/api/services/home-preview');
  const { category, items } = response.data ?? {};
  if (
    !Array.isArray(items) ||
    items.length > 2 ||
    (items.length === 0
      ? category !== null
      : !isPositiveId(category?.id) ||
        category.business_type !== 'wellness' ||
        typeof category.name !== 'string' ||
        !category.name.trim() ||
        !items.every(
          (item) =>
            isService(item) &&
            item.business_type === 'wellness' &&
            item.category_id === category.id,
        ))
  ) {
    throw new RequestError('首页养生预览暂时无法显示，请稍后重试。', { statusCode: 200 });
  }
  return response;
}

// 对项目按分类分组并排列分类，组内沿用公开项目接口的顺序。
function groupServices(services) {
  const groups = new Map();
  for (const service of services) {
    if (!groups.has(service.category_id)) {
      groups.set(service.category_id, {
        id: service.category_id,
        name: service.category_name,
        sortOrder: service.category_sort_order,
        items: [],
      });
    }
    groups.get(service.category_id).items.push(service);
  }

  return [...groups.values()]
    .sort((a, b) => a.sortOrder - b.sortOrder || a.id - b.id)
    .map(({ id, name, items }) => ({ id, name, items }));
}

// 查询完整目录：一次获取当前业务类型的项目，再按项目携带的分类信息分组。
export async function getServiceCatalog(businessType) {
  const response = await getServices({ businessType });
  const { items } = response.data;
  if (
    !items.every(
      (item) =>
        Number.isInteger(item.category_sort_order) &&
        item.category_sort_order >= 0 &&
        item.category_sort_order <= 2147483647,
    ) ||
    new Set(items.map((item) => item.id)).size !== items.length
  ) {
    throw new RequestError('项目列表暂时无法显示，请稍后重试。', { statusCode: 200 });
  }

  return {
    ...response,
    data: { groups: groupServices(items) },
  };
}

// 小程序养生和生活服务详情读取公开项目，预约确认也复用此查询。
export async function getService(serviceId) {
  if (!isPositiveId(serviceId)) {
    throw new RequestError('项目编号有误，请重新选择。');
  }
  const response = await request('/api/services/' + serviceId);
  const item = response.data;
  if (!isService(item) || item.id !== serviceId || !Array.isArray(item.detail_images)) {
    throw new RequestError('项目详情暂时无法显示，请稍后重试。', { statusCode: 200 });
  }
  return response;
}
