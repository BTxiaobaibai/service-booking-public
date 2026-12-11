// 门店配置表单：保留空值、数字零和图片顺序，只生成当前页签修改的字段。
export const storePhotoGroups = [
  { name: 'logo', label: 'Logo' },
  { name: 'exterior', label: '门头照片' },
  { name: 'environment', label: '店内环境' },
  { name: 'certificate', label: '门店资质' },
  { name: 'poster', label: '门店海报' },
];

const textFields = [
  { name: 'name', label: '门店名称', maxLength: 100 },
  { name: 'phone', label: '门店电话', maxLength: 32 },
  { name: 'wechat_contact', label: '门店微信', maxLength: 100 },
  { name: 'address', label: '门店地址', maxLength: 255 },
  { name: 'introduction', label: '门店介绍', maxLength: 10_000 },
];

const integerMax = 2_147_483_647;
export const storeRuleGroups = [
  {
    label: '可约设置',
    fields: [
      {
        name: 'booking_days_ahead',
        label: '可提前预约天数',
        unit: '天',
        min: 0,
        max: 30,
        hint: '填 0 表示仅开放当天。',
      },
      {
        name: 'booking_min_advance_minutes',
        label: '最少提前时间',
        unit: '分钟',
        min: 0,
        max: integerMax,
      },
      {
        name: 'booking_slot_minutes',
        label: '开始时间间隔',
        unit: '分钟',
        options: [15, 30, 45, 60],
      },
      { name: 'booking_capacity', label: '同时预约容量', unit: '笔', min: 1, max: 100 },
      {
        name: 'booking_buffer_minutes',
        label: '服务后缓冲',
        unit: '分钟',
        min: 0,
        max: 120,
        step: 15,
        hint: '按 15 分钟递增。',
      },
    ],
  },
  {
    label: '取消、改约与限制',
    fields: [
      {
        name: 'late_cancel_threshold_minutes',
        label: '临期取消界限',
        unit: '分钟',
        min: 0,
        max: integerMax,
        hint: '填 0 表示开始前均为正常取消。',
      },
      { name: 'max_reschedules', label: '每笔可改约次数', unit: '次', options: [0, 1] },
      {
        name: 'booking_violation_window_days',
        label: '违规统计窗口',
        unit: '天',
        min: 1,
        max: 36_500,
      },
      {
        name: 'booking_violation_count_threshold',
        label: '触发限制次数',
        unit: '次',
        min: 1,
        max: integerMax,
      },
      { name: 'booking_restriction_days', label: '预约限制时长', unit: '天', min: 1, max: 36_500 },
    ],
  },
];

export function profileDraftFrom(store) {
  return {
    name: store?.name ?? '',
    phone: store?.phone ?? '',
    wechat_contact: store?.wechat_contact ?? '',
    address: store?.address ?? '',
    introduction: store?.introduction ?? '',
    open_time: (store?.open_time ?? '').slice(0, 5),
    close_time: (store?.close_time ?? '').slice(0, 5),
    longitude: String(store?.longitude ?? ''),
    latitude: String(store?.latitude ?? ''),
  };
}

export function ruleDraftFrom(store) {
  const draft = {};
  for (const group of storeRuleGroups) {
    for (const field of group.fields) draft[field.name] = store?.[field.name] ?? null;
  }
  return draft;
}

export function orderedStorePhotos(photos = []) {
  return storePhotoGroups.flatMap(({ name }) =>
    photos
      .filter((photo) => photo.usage_location === name)
      .sort((first, second) => first.group_sort_order - second.group_sort_order),
  );
}

function imageBindings(photos) {
  return storePhotoGroups.flatMap(({ name }) =>
    photos
      .filter((photo) => photo.usage_location === name)
      .map(({ media_id, usage_location, caption, is_visible }) => ({
        media_id,
        usage_location,
        caption,
        is_visible,
      })),
  );
}

function storeTime(value) {
  return /^([01][0-9]|2[0-3]):(00|15|30|45)$/.test(value);
}

export function profileValidation(draft) {
  if (!draft.name.trim()) return '请输入门店名称。';
  for (const field of textFields) {
    if (draft[field.name].trim().length > field.maxLength) {
      return field.label + '最多 ' + field.maxLength + ' 个字符。';
    }
  }
  if (!storeTime(draft.open_time) || !storeTime(draft.close_time)) {
    return '请填写营业起止时间，时间须对齐 15 分钟。';
  }
  if (draft.close_time <= draft.open_time) return '关门时间须晚于开门时间。';
  const longitude = draft.longitude.trim();
  const latitude = draft.latitude.trim();
  if (Boolean(longitude) !== Boolean(latitude)) return '请同时填写或清空经度和纬度。';
  if (
    longitude &&
    (!Number.isFinite(Number(longitude)) ||
      Math.abs(Number(longitude)) > 180 ||
      !Number.isFinite(Number(latitude)) ||
      Math.abs(Number(latitude)) > 90)
  ) {
    return '请输入有效的经纬度，经度范围为 −180 至 180，纬度范围为 −90 至 90。';
  }
  return '';
}

export function storeProfileChanges(draft, photos, saved) {
  const original = profileDraftFrom(saved);
  const changes = {};
  for (const { name } of textFields) {
    const value = draft[name].trim();
    if (value !== original[name]) changes[name] = value;
  }
  for (const name of ['open_time', 'close_time']) {
    if (draft[name] !== original[name]) changes[name] = draft[name];
  }
  const longitude = draft.longitude.trim() === '' ? null : Number(draft.longitude);
  const latitude = draft.latitude.trim() === '' ? null : Number(draft.latitude);
  if (longitude !== (saved?.longitude ?? null) || latitude !== (saved?.latitude ?? null)) {
    changes.longitude = longitude;
    changes.latitude = latitude;
  }
  const bindings = imageBindings(photos);
  if (
    JSON.stringify(bindings) !== JSON.stringify(imageBindings(orderedStorePhotos(saved?.images)))
  ) {
    changes.images = bindings;
  }
  return changes;
}

export function ruleValidation(draft) {
  for (const { fields } of storeRuleGroups) {
    for (const field of fields) {
      const value = draft[field.name];
      if (field.options) {
        if (!field.options.includes(value)) return '请选择' + field.label + '。';
      } else if (
        !Number.isInteger(value) ||
        value < field.min ||
        value > field.max ||
        value % (field.step ?? 1) !== 0
      ) {
        return (
          field.label + '须为 ' + field.min + ' 至 ' + field.max + ' 的整数。' + (field.hint ?? '')
        );
      }
    }
  }
  return '';
}

export function storeRuleChanges(draft, saved) {
  const original = ruleDraftFrom(saved);
  const changes = {};
  for (const name of Object.keys(original)) {
    if (draft[name] !== original[name]) changes[name] = draft[name];
  }
  return changes;
}
