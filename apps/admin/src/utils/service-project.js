// 项目表单转换：金额以分提交，图片组独立保存，已有项目类型只读。
export const serviceTypes = [
  { value: 'wellness', label: '养生服务' },
  { value: 'life_service', label: '生活服务' },
];

export const projectImageGroups = [
  { key: 'cover', label: '封面' },
  { key: 'detail', label: '详情图' },
  { key: 'poster', label: '海报' },
];

export const maxSort = 2_147_483_647;
export const defaultCatalogSort = 100;

export function serviceTypeLabel(value) {
  return serviceTypes.find((item) => item.value === value)?.label ?? '';
}

export function priceInYuan(cents) {
  return (cents / 100).toFixed(2);
}

export function priceInCents(value) {
  const text = value.trim();
  if (!/^\d{1,8}(\.\d{1,2})?$/.test(text)) return null;
  const [yuan, fraction = ''] = text.split('.');
  const cents = Number(yuan) * 100 + Number(fraction.padEnd(2, '0'));
  return cents <= maxSort ? cents : null;
}

export function servicePhotos(service) {
  return {
    cover: service?.cover ? [service.cover] : [],
    detail: [...(service?.detail_images ?? [])].sort(
      (a, b) => a.group_sort_order - b.group_sort_order,
    ),
    poster: service?.poster ? [service.poster] : [],
  };
}

export function serviceDraft(service) {
  return {
    name: service?.name ?? '',
    business_type: service?.business_type ?? 'wellness',
    category_id: service?.category_id ?? null,
    price: service ? priceInYuan(service.price_cent) : '',
    duration_minutes: service?.duration_minutes ?? null,
    sort_order: service?.sort_order ?? defaultCatalogSort,
    description: service?.description ?? '',
  };
}

export function serviceDraftError(draft, categories) {
  if (!draft.name.trim() || draft.name.trim().length > 100) return '请输入 1 至 100 字的项目名称。';
  if (
    !categories.some(
      (category) =>
        category.id === draft.category_id && category.business_type === draft.business_type,
    )
  ) {
    return '请选择与业务类型一致的分类。';
  }
  if (priceInCents(draft.price) === null) return '请输入有效的价格，最多保留两位小数。';
  if (draft.business_type === 'wellness') {
    const duration = draft.duration_minutes;
    if (!Number.isInteger(duration) || duration < 15 || duration > 1440 || duration % 15 !== 0) {
      return '养生项目时长须为 15 至 1440 分钟，按 15 分钟递增。';
    }
  }
  if (!Number.isInteger(draft.sort_order) || draft.sort_order < 0 || draft.sort_order > maxSort) {
    return '项目排序须为 0 至 2147483647 的整数。';
  }
  if (draft.description.trim().length > 10_000) return '项目介绍最多 10000 字。';
  return '';
}

function detailsBinding(photos) {
  return photos.map(({ media_id, caption, is_visible }) => ({ media_id, caption, is_visible }));
}

// 编辑只传变化字段。单图用 null 清空，详情图用 [] 清空。
export function serviceChanges(draft, photos, original) {
  const fields = {
    name: draft.name.trim(),
    category_id: draft.category_id,
    price_cent: priceInCents(draft.price),
    duration_minutes: draft.business_type === 'wellness' ? draft.duration_minutes : null,
    sort_order: draft.sort_order,
    description: draft.description.trim(),
  };
  if (!original) {
    return {
      ...fields,
      business_type: draft.business_type,
      published: false,
      cover_media_id: photos.cover[0]?.media_id ?? null,
      detail_images: detailsBinding(photos.detail),
      poster_media_id: photos.poster[0]?.media_id ?? null,
    };
  }
  const changes = {};
  for (const [name, value] of Object.entries(fields)) {
    if (value !== original[name]) changes[name] = value;
  }
  const cover = photos.cover[0]?.media_id ?? null;
  const poster = photos.poster[0]?.media_id ?? null;
  if (cover !== (original.cover?.media_id ?? null)) changes.cover_media_id = cover;
  if (poster !== (original.poster?.media_id ?? null)) changes.poster_media_id = poster;
  const details = detailsBinding(photos.detail);
  if (JSON.stringify(details) !== JSON.stringify(detailsBinding(servicePhotos(original).detail))) {
    changes.detail_images = details;
  }
  return changes;
}
