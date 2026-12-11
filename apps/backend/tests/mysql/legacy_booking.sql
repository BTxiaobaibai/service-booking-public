-- 为受支持的旧结构写入一笔虚构预约，用于核对数据库升级前后的数据。
INSERT INTO service_category (id, name, business_type)
VALUES (1, 'CI sample category', 'wellness');

INSERT INTO service_item (id, name, business_type, category_id, description, price_cent, duration_minutes)
VALUES (11, 'CI sample service', 'wellness', 1, 'Migration fixture', 9900, 30);

INSERT INTO users (id, display_name, role)
VALUES (21, 'CI sample customer', 'customer');

INSERT INTO appointments (
    id, user_id, service_id, service_name_snapshot, price_cent_snapshot,
    start_at, end_at, occupied_until, status, check_in_code, request_id, created_at
)
VALUES (
    31, 21, 11, 'CI sample service', 9900,
    '2030-01-02 03:00:00', '2030-01-02 03:30:00', '2030-01-02 03:45:00',
    'confirmed', '000031', '00000000-0000-4000-8000-000000000031', '2030-01-01 03:00:00'
);
