// 纯演示数据。使用相对时间，让首次打开就有可签到、可取消和待结单的样例。
const brandLogo = new URL('../../src/assets/brand-logo.png', import.meta.url).href;
const wellnessPhoto = new URL('./wellness.jpg', import.meta.url).href;
const lifePhoto = new URL('./life-service.jpg', import.meta.url).href;

export const demoPassword = 'tourist-demo-12345';
export const demoCheckInCode = '048206';
export const demoUserId = 9000;
export const minute = 60_000;
export const day = 24 * 60 * minute;

// 接口响应使用北京时间串，现有预约列表直接读取日期和时分。
export function storeTime(ms = Date.now()) {
  return new Date(ms + 8 * 60 * minute).toISOString().slice(0, 19) + '+08:00';
}

function makePhoto(media_id, url) {
  return { media_id, display_image: { url }, caption: '', is_visible: true, group_sort_order: 0 };
}

function makeUsers() {
  const exampleCustomers = [
    [201, '演示顾客 · 程程', '000****0201'],
    [202, '演示顾客 · 小周', '000****0202'],
    [203, '演示顾客 · 林林', '000****0203'],
    [204, '演示顾客 · 阿禾', null],
  ];
  return [
    ...exampleCustomers.map(([id, display_name, booking_phone_masked]) => ({
      id,
      display_name,
      booking_phone_masked,
      username: null,
      has_wechat_identity: true,
      is_active: true,
      role: 'customer',
      must_change_password: false,
    })),
    {
      id: 301,
      display_name: '演示运营 · 前台',
      username: 'demo_operator',
      has_wechat_identity: false,
      booking_phone_masked: null,
      is_active: true,
      role: 'operator',
      must_change_password: false,
    },
  ];
}

function makeBookings(now, projects) {
  const samples = [
    [101, 201, 11, -10, 35, 'confirmed'],
    [102, 202, 12, 85, 115, 'confirmed'],
    [103, 203, 11, -100, -55, 'confirmed'],
    [104, 202, 12, -75, -45, 'cancelled'],
    [105, 203, 11, -150, -105, 'no_show'],
    [106, 204, 12, -35, -5, 'in_service'],
    [107, 201, 11, -190, -145, 'completed'],
    [108, 203, 12, -1530, -1500, 'cancelled'],
    [109, 201, 11, -270, -225, 'cancelled'],
  ];
  for (let index = 0; index < 16; index++) {
    const start = -1440 * (Math.floor(index / 4) + 2) - index * 90;
    samples.push([
      120 + index,
      201 + (index % 4),
      11 + (index % 2),
      start,
      start + 45,
      'completed',
    ]);
  }
  return samples.map(([id, user_id, projectId, start, end, status]) => {
    const project = projects.find((item) => item.id === projectId);
    const start_at = storeTime(now + start * minute);
    const end_at = storeTime(now + end * minute);
    const status_history = [
      { event_type: 'submitted', occurred_at: storeTime(now + (start - 3000) * minute) },
    ];
    const resultingEvent = {
      completed: 'completed',
      no_show: 'no_show_marked',
      in_service: 'checked_in',
    }[status];
    if (resultingEvent) status_history.push({ event_type: resultingEvent, occurred_at: end_at });
    const cancellation = { 104: 'store', 108: 'late', 109: 'normal' }[id] ?? null;
    return {
      id,
      user_id,
      start_at,
      end_at,
      status,
      service_name_snapshot: project.name,
      booking_phone_snapshot: '0000000' + String(user_id).padStart(4, '0'),
      note: id === 101 ? '演示签到码为 048206。' : '',
      completion_note: null,
      cancellation_kind: cancellation,
      cancellation_reason: id === 104 ? '演示门店临时调整服务安排。' : null,
      customer_notification_status: id === 104 ? 'pending' : null,
      status_history,
    };
  });
}

export function makeDemoData(now = Date.now()) {
  const photos = [makePhoto(1, brandLogo), makePhoto(2, wellnessPhoto), makePhoto(3, lifePhoto)];
  const categories = [
    { id: 1, name: '养生推荐', business_type: 'wellness', sort_order: 10 },
    { id: 2, name: '日常护理', business_type: 'wellness', sort_order: 100 },
    { id: 3, name: '洗剪服务', business_type: 'life_service', sort_order: 100 },
  ];
  const projects = [
    {
      id: 11,
      name: '肩背舒缓',
      category_id: 1,
      business_type: 'wellness',
      price_cent: 9900,
      duration_minutes: 45,
      description: '肩背放松体验，可到店沟通偏好的力度。',
      published: true,
      sort_order: 10,
      cover_media_id: 2,
      detail_images: [{ media_id: 2 }],
      poster_media_id: null,
    },
    {
      id: 12,
      name: '头部舒缓',
      category_id: 2,
      business_type: 'wellness',
      price_cent: 6900,
      duration_minutes: 30,
      description: '以头部的日常放松为主。',
      published: true,
      sort_order: 100,
      cover_media_id: null,
      detail_images: [],
      poster_media_id: null,
    },
    {
      id: 13,
      name: '日常理发',
      category_id: 3,
      business_type: 'life_service',
      price_cent: 1500,
      duration_minutes: null,
      description: '到店后沟通发型和期望长度。',
      published: true,
      sort_order: 100,
      cover_media_id: 3,
      detail_images: [],
      poster_media_id: null,
    },
  ];
  return {
    account: {
      id: demoUserId,
      username: 'tourist',
      display_name: '游客',
      role: 'tourist',
      avatar: null,
    },
    password: demoPassword,
    store: {
      id: 1,
      name: '若瑶安康堂 · 演示门店',
      introduction: '用于展示预约、门店配置和项目维护。',
      address: '演示街道 18 号',
      phone: '000-00000000',
      wechat_contact: 'demo_store',
      latitude: null,
      longitude: null,
      open_time: '07:30:00',
      close_time: '21:30:00',
      booking_days_ahead: 7,
      booking_min_advance_minutes: 30,
      booking_slot_minutes: 15,
      booking_buffer_minutes: 15,
      booking_capacity: 2,
      late_cancel_threshold_minutes: 120,
      booking_violation_window_days: 30,
      booking_violation_count_threshold: 2,
      booking_restriction_days: 7,
      max_reschedules: 1,
      images: [
        { media_id: 1, usage_location: 'logo' },
        { media_id: 2, usage_location: 'interior' },
      ],
    },
    categories,
    projects,
    photos,
    users: makeUsers(),
    bookings: makeBookings(now, projects),
    closures: [],
    restrictions: [
      {
        id: 501,
        user_id: 203,
        source_type: 'no_show',
        starts_at: storeTime(now - 2 * 60 * minute),
        expires_at: storeTime(now + 7 * day),
        released_at: null,
        release_reason: null,
      },
    ],
    nextIds: {
      categories: 4,
      projects: 14,
      photos: 10,
      users: 302,
      restrictions: 502,
      closures: 1,
    },
    violationResets: {},
    logs: [
      {
        occurred_at: storeTime(now),
        category: 'login',
        action: 'login',
        actor_user_id: demoUserId,
        target_id: demoUserId,
        result: 'success',
      },
      {
        occurred_at: storeTime(now - 2 * minute),
        category: 'booking',
        action: 'booking_store_cancelled',
        actor_user_id: demoUserId,
        target_id: 202,
        result: 'success',
      },
    ],
  };
}

export let demoData = makeDemoData();

export function resetDemoData() {
  demoData = makeDemoData();
}
