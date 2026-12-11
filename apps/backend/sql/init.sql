-- 初始化空库或保留数据升级已知旧库，使用 MySQL 8.0.26 的 mysql 客户端执行。
-- 先选择单门店目标库。最新建表定义和已支持的旧库差异维护在这个文件。
SET NAMES utf8mb4;

-- 过程只供本次执行。失败时下次执行会清理上次可能遗留的同名过程。
DROP PROCEDURE IF EXISTS __service_booking_apply_schema;
DELIMITER $$
CREATE PROCEDURE __service_booking_apply_schema()
SQL SECURITY INVOKER
BEGIN
    DECLARE target_schema VARCHAR(64);
    DECLARE lock_name VARCHAR(64);
    DECLARE lock_held INT DEFAULT 0;
    DECLARE starting_tables INT;
    DECLARE changes_applied INT DEFAULT 0;
    DECLARE rule_no INT;
    DECLARE rules JSON;
    DECLARE rule_data JSON;
    DECLARE rule_table VARCHAR(64);
    DECLARE rule_name VARCHAR(64);
    DECLARE rule_definition TEXT;
    DECLARE old_definition TEXT;
    DECLARE actual_definition TEXT;
    DECLARE actual_enforced VARCHAR(3);
    DECLARE actual_nullable VARCHAR(3);
    DECLARE actual_default TEXT;
    DECLARE change_nullability BOOL DEFAULT FALSE;
    DECLARE ddl_suffix TEXT;
    DECLARE error_detail VARCHAR(128);

    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        IF lock_held = 1 THEN
            DO RELEASE_LOCK(lock_name);
        END IF;
        RESIGNAL;
    END;

    SET target_schema = DATABASE();
    SET lock_name = CONCAT('service-booking:', LEFT(SHA2(target_schema, 256), 48));
    SET lock_held = COALESCE(GET_LOCK(lock_name, 0), 0);
    IF lock_held <> 1 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Schema update is already running in this database';
    END IF;

    -- 保证选中的是专用业务库。允许已识别的建表中断库续跑。
    SELECT COUNT(*) INTO starting_tables
    FROM information_schema.TABLES WHERE TABLE_SCHEMA = target_schema;
    IF EXISTS (
        SELECT 1 FROM information_schema.TABLES
        WHERE TABLE_SCHEMA = target_schema
          AND (TABLE_TYPE <> 'BASE TABLE' OR ENGINE <> 'InnoDB' OR TABLE_NAME NOT IN (
              'store_profile', 'service_category', 'service_item', 'users', 'appointments',
              'appointment_event', 'booking_restriction', 'retained_booking_restriction',
              'store_closure', 'media_asset', 'media_usage'
          ))
    ) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Selected database has unrelated tables, views or non-InnoDB tables';
    END IF;

    -- 识别 v0.7.3 起沿用的字段，避免把更早的签到或图片模型当成已支持的旧版本。
    IF EXISTS (
        SELECT 1 FROM JSON_TABLE(
            JSON_ARRAY(
                JSON_ARRAY('store_profile', 'booking_buffer_minutes'),
                JSON_ARRAY('service_category', 'business_type'),
                JSON_ARRAY('service_item', 'category_id'),
                JSON_ARRAY('users', 'display_name'),
                JSON_ARRAY('users', 'booking_phone'),
                JSON_ARRAY('appointments', 'check_in_code'),
                JSON_ARRAY('appointments', 'check_in_failed_count'),
                JSON_ARRAY('appointments', 'check_in_locked_until'),
                JSON_ARRAY('appointment_event', 'reason_text'),
                JSON_ARRAY('media_asset', 'uploaded_by_user_id'),
                JSON_ARRAY('media_usage', 'usage_location')
            ), '$[*]' COLUMNS (table_name VARCHAR(64) PATH '$[0]', column_name VARCHAR(64) PATH '$[1]')
        ) AS required_fields
        JOIN information_schema.TABLES AS existing
          ON existing.TABLE_SCHEMA = target_schema AND existing.TABLE_NAME = required_fields.table_name
        LEFT JOIN information_schema.COLUMNS AS actual
          ON actual.TABLE_SCHEMA = target_schema AND actual.TABLE_NAME = required_fields.table_name
         AND actual.COLUMN_NAME = required_fields.column_name
        WHERE actual.COLUMN_NAME IS NULL
    ) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Unsupported legacy schema; automatic upgrade starts at v0.7.3';
    END IF;

    -- 新库直接采用最新结构。旧库只新建缺失的表。

    IF starting_tables < 11 THEN
-- 门店资料：一个部署一家门店；建表后运行init_store.py填初值，或直接由后台首次保存。
CREATE TABLE IF NOT EXISTS store_profile (
    id INT NOT NULL COMMENT '固定为1，标识唯一门店',
    name VARCHAR(100) NOT NULL COMMENT '门店名称',
    introduction TEXT NOT NULL COMMENT '门店介绍',
    address VARCHAR(255) NOT NULL COMMENT '门店地址',
    phone VARCHAR(32) NOT NULL COMMENT '门店公开联系电话，不是用户绑定手机号',
    wechat_contact VARCHAR(100) NOT NULL DEFAULT '' COMMENT '公开门店微信联系方式',
    latitude DECIMAL(10,7) NULL COMMENT '门店纬度，单位度',
    longitude DECIMAL(10,7) NULL COMMENT '门店经度，单位度',
    open_time TIME NOT NULL COMMENT '开始营业时间，例如07:30:00',
    close_time TIME NOT NULL COMMENT '结束营业时间，例如21:30:00',
    booking_min_advance_minutes INT NOT NULL DEFAULT 120 COMMENT '最少提前预约分钟数；0表示无需额外等待',
    booking_capacity INT NOT NULL DEFAULT 2 COMMENT '同一时刻线上服务容量，1至100',
    booking_days_ahead INT NOT NULL DEFAULT 3 COMMENT '提前开放自然日数，0至30；0表示仅当天',
    booking_slot_minutes INT NOT NULL DEFAULT 15 COMMENT '预约开始时间粒度，15/30/45/60分钟',
    booking_buffer_minutes INT NOT NULL DEFAULT 15 COMMENT '服务后缓冲，0至120且为15的倍数',
    late_cancel_threshold_minutes INT NOT NULL DEFAULT 120 COMMENT '临期取消的提前量，分钟。0表示开始前均为正常取消',
    booking_violation_window_days INT NOT NULL DEFAULT 30 COMMENT '预约违规滚动统计窗口，天',
    booking_violation_count_threshold INT NOT NULL DEFAULT 2 COMMENT '预约违规触发限制的次数',
    booking_restriction_days INT NOT NULL DEFAULT 7 COMMENT '预约限制持续时间，天',
    max_reschedules INT NOT NULL DEFAULT 1 COMMENT '每笔预约可成功改约的次数，0关闭',
    PRIMARY KEY (id),
    -- CHECK是数据库约束：直接执行SQL也不能插入第二家门店或颠倒营业时间。
    CONSTRAINT ck_store_single_row CHECK (id = 1),
    CONSTRAINT ck_store_open_before_close CHECK (open_time < close_time),
    CONSTRAINT ck_store_coordinates CHECK (
        (latitude IS NULL AND longitude IS NULL) OR
        (latitude IS NOT NULL AND longitude IS NOT NULL AND latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180)
    ),
    CONSTRAINT ck_store_booking_advance CHECK (booking_min_advance_minutes >= 0),
    CONSTRAINT ck_store_booking_capacity CHECK (booking_capacity BETWEEN 1 AND 100),
    CONSTRAINT ck_store_booking_days CHECK (booking_days_ahead BETWEEN 0 AND 30),
    CONSTRAINT ck_store_booking_slot CHECK (booking_slot_minutes IN (15, 30, 45, 60)),
    CONSTRAINT ck_store_booking_buffer CHECK (booking_buffer_minutes BETWEEN 0 AND 120 AND booking_buffer_minutes % 15 = 0),
    CONSTRAINT ck_store_late_cancel_threshold_minutes CHECK (late_cancel_threshold_minutes BETWEEN 0 AND 2147483647),
    CONSTRAINT ck_store_booking_violation_window_days CHECK (booking_violation_window_days BETWEEN 1 AND 36500),
    CONSTRAINT ck_store_booking_violation_count_threshold CHECK (booking_violation_count_threshold BETWEEN 1 AND 2147483647),
    CONSTRAINT ck_store_booking_restriction_days CHECK (booking_restriction_days BETWEEN 1 AND 36500),
    CONSTRAINT ck_store_max_reschedules CHECK (max_reschedules BETWEEN 0 AND 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    COMMENT='单门店资料';

-- 自定义分类：先建分类再选项目；同一业务类型名称唯一，不固定单项或组合两种名称。
CREATE TABLE IF NOT EXISTS service_category (
    id INT NOT NULL AUTO_INCREMENT COMMENT '分类主键，供项目选择',
    name VARCHAR(32) NOT NULL COMMENT '自定义分类名称',
    business_type VARCHAR(32) NOT NULL COMMENT 'wellness养生；life_service生活',
    sort_order INT NOT NULL DEFAULT 100 COMMENT '分类展示排序，数字越小越靠前',
    PRIMARY KEY (id),
    UNIQUE KEY uq_category_type_name (business_type, name),
    UNIQUE KEY uq_category_id_type (id, business_type),
    CONSTRAINT ck_category_type CHECK (business_type IN ('wellness', 'life_service')),
    CONSTRAINT ck_category_name CHECK (TRIM(name) <> ''),
    CONSTRAINT ck_category_sort_order CHECK (sort_order >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    COMMENT='独立维护的项目分类';

-- 服务项目：共用一张表，用business_type区分养生服务和生活价目。
CREATE TABLE IF NOT EXISTS service_item (
    id INT NOT NULL AUTO_INCREMENT COMMENT '项目主键，由数据库自增生成',
    name VARCHAR(100) NOT NULL COMMENT '项目名称',
    business_type VARCHAR(32) NOT NULL COMMENT 'wellness为养生；life_service为生活服务',
    category_id INT NOT NULL COMMENT '所属分类ID，必须与项目业务类型一致',
    description TEXT NOT NULL COMMENT '项目描述',
    price_cent INT NOT NULL COMMENT '价格，单位为分；9900表示99元',
    duration_minutes INT NULL COMMENT '服务时长，单位分钟；生活服务为NULL',
    published BOOL NOT NULL DEFAULT FALSE COMMENT '是否上架；新项目默认不上架',
    sort_order INT NOT NULL DEFAULT 0 COMMENT '展示排序，数字越小越靠前',
    PRIMARY KEY (id),
    -- 同一业务类型名称唯一，含下架项目；并发新增和直接执行SQL也必须遵守。
    UNIQUE KEY uq_service_type_name (business_type, name),
    CONSTRAINT fk_service_category FOREIGN KEY (category_id, business_type)
        REFERENCES service_category(id, business_type) ON DELETE RESTRICT,
    CONSTRAINT ck_service_price CHECK (price_cent >= 0),
    CONSTRAINT ck_service_sort_order CHECK (sort_order >= 0),
    -- 养生时长为15至1440分钟且为15的倍数；生活服务不提供预约时长。
    CONSTRAINT ck_service_type_duration CHECK (
        (business_type = 'life_service' AND duration_minutes IS NULL) OR
        (business_type = 'wellness' AND duration_minutes IS NOT NULL
            AND duration_minutes BETWEEN 15 AND 1440 AND duration_minutes % 15 = 0)
    ),
    -- 联合索引辅助列表筛选和排序；写在建表语句内，重复导入时不会单独重复建索引。
    INDEX ix_service_public_list (published, business_type, sort_order)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    COMMENT='养生与生活服务项目';

-- 最小账号：没有开通密码登录时凭据为NULL，角色不由公开登录请求指定。
CREATE TABLE IF NOT EXISTS users (
    id INT NOT NULL AUTO_INCREMENT COMMENT '内部用户主键，不是MySQL连接账号',
    username VARCHAR(32) NULL COMMENT '后台登录名，唯一；未开通密码登录为NULL',
    display_name VARCHAR(50) NULL COMMENT '本人可修改的显示名称，不改变后台登录名',
    password_hash VARCHAR(255) NULL COMMENT 'Argon2id密码哈希，不存明文；未开通为NULL',
    wechat_appid VARCHAR(128) COLLATE utf8mb4_bin NULL COMMENT '微信小程序AppID，由后端配置确定',
    wechat_openid VARCHAR(128) COLLATE utf8mb4_bin NULL COMMENT '微信核验的应用内用户身份，区分大小写',
    wechat_unionid VARCHAR(128) COLLATE utf8mb4_bin NULL COMMENT '同一开放平台内身份；能获取则保存，允许为空',
    booking_phone VARCHAR(32) NULL COMMENT '账号当前预约联系电话，可本人修改，不作登录凭据',
    role VARCHAR(16) NOT NULL DEFAULT 'customer' COMMENT 'customer普通用户、operator运营、admin管理员',
    is_active BOOL NOT NULL DEFAULT TRUE COMMENT '账号是否启用；禁用不删除记录',
    must_change_password BOOL NOT NULL DEFAULT FALSE COMMENT '临时密码登录后必须先改密；已有账号默认不强制',
    token_version INT NOT NULL DEFAULT 0 COMMENT 'JWT版本；退出、改密及权限变更后递增',
    login_failed_count INT NOT NULL DEFAULT 0 COMMENT '当前密码验证窗口内的失败次数',
    login_window_started_at DATETIME NULL COMMENT '本轮首次密码错误的UTC时间',
    login_locked_until DATETIME NULL COMMENT '暂停密码验证直到此UTC时间；不等于停用账号',
    check_in_lookup_window_started_at DATETIME(6) NULL COMMENT '快捷查码窗口开始时间UTC，尚未查码为NULL',
    check_in_lookup_request_count INT NOT NULL DEFAULT 0 COMMENT '当前快捷查码窗口内已计次数',
    booking_violation_reset_at DATETIME(6) NULL COMMENT '只统计严格晚于此时刻的预约违规，UTC',
    PRIMARY KEY (id),
    UNIQUE KEY uq_users_username (username),
    UNIQUE KEY uq_users_wechat_app_openid (wechat_appid, wechat_openid),
    UNIQUE KEY uq_users_wechat_unionid (wechat_unionid),
    CONSTRAINT ck_users_role CHECK (role IN ('customer', 'operator', 'admin')),
    CONSTRAINT ck_users_security_counts CHECK (token_version >= 0 AND login_failed_count >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    COMMENT='最小用户账号；权限校验由后端读取当前角色';

-- 预约记录：提交成功即确认；联系电话保存独立快照，签到码按预约生成。
CREATE TABLE IF NOT EXISTS appointments (
    id INT NOT NULL AUTO_INCREMENT COMMENT '预约主键',
    user_id INT NULL COMMENT '发起账号由JWT确定；注销后清空',
    service_id INT NOT NULL COMMENT '关联服务项目',
    service_name_snapshot VARCHAR(100) NOT NULL COMMENT '预约时的项目名称',
    price_cent_snapshot INT NOT NULL COMMENT '预约时的价格，单位分',
    booking_phone_snapshot VARCHAR(32) NULL COMMENT '创建时账号联系电话；改号不追改，按注销规则可清理',
    note VARCHAR(500) NULL COMMENT '可选到店备注，空白统一为空',
    start_at DATETIME NOT NULL COMMENT '服务开始UTC时间',
    end_at DATETIME NOT NULL COMMENT '服务结束UTC时间',
    occupied_until DATETIME NOT NULL COMMENT '含缓冲的占用结束UTC时间',
    status VARCHAR(32) NOT NULL DEFAULT 'confirmed' COMMENT '创建即确认并占用容量，门店取消后释放',
    check_in_code CHAR(6) NULL COMMENT '六位签到码，保留前导零；注销后清空',
    check_in_failed_count INT NOT NULL DEFAULT 0 COMMENT '同一预约的连续错误次数',
    check_in_locked_until DATETIME(6) NULL COMMENT '签到码冷却截止时刻，UTC',
    request_id VARCHAR(36) NULL COMMENT '客户端生成的UUID，同次重试沿用；注销后清空',
    created_at DATETIME NOT NULL COMMENT '后端填写的创建UTC时间',
    PRIMARY KEY (id),
    -- 同一账号不能重复保存同一个请求编号，不同内容复用编号由接口拒绝。
    UNIQUE KEY uq_appointment_request (user_id, request_id),
    CONSTRAINT fk_appointment_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT,
    CONSTRAINT fk_appointment_service FOREIGN KEY (service_id) REFERENCES service_item(id) ON DELETE RESTRICT,
    CONSTRAINT ck_appointment_period CHECK (start_at < end_at AND end_at <= occupied_until),
    CONSTRAINT ck_appointment_price CHECK (price_cent_snapshot >= 0),
    CONSTRAINT ck_appointment_status CHECK (status IN ('confirmed', 'in_service', 'completed', 'cancelled', 'no_show')),
    UNIQUE KEY uq_appointment_user_check_in_code (user_id, check_in_code),
    CONSTRAINT ck_appointment_check_in_code CHECK (
        (user_id IS NULL AND check_in_code IS NULL AND request_id IS NULL)
        OR (user_id IS NOT NULL AND check_in_code IS NOT NULL AND LENGTH(check_in_code) = 6 AND request_id IS NOT NULL)
    ),
    CONSTRAINT ck_appointment_check_in_failures CHECK (check_in_failed_count BETWEEN 0 AND 5),
    INDEX ix_appointment_period (status, start_at, occupied_until),
    INDEX ix_appointment_mine (user_id, created_at, id),
    INDEX ix_appointment_check_in_lookup (check_in_code, status, end_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    COMMENT='最小预约；账号和项目删除不会级联清除记录';

-- 预约历史：取消、告知、签到与完成分别记一次，主记录与历史同事务提交。
CREATE TABLE IF NOT EXISTS appointment_event (
    id INT NOT NULL AUTO_INCREMENT,
    appointment_id INT NOT NULL,
    event_type VARCHAR(32) NOT NULL,
    actor_user_id INT NULL,
    occurred_at DATETIME(6) NOT NULL,
    reason_text VARCHAR(500) NULL,
    is_late_cancel BOOL NULL,
    late_cancel_threshold_minutes_snapshot INT NULL,
    booking_violation_window_days_snapshot INT NULL,
    booking_violation_count_threshold_snapshot INT NULL,
    booking_restriction_days_snapshot INT NULL,
    previous_start_at DATETIME NULL,
    new_start_at DATETIME NULL,
    reschedule_request_id VARCHAR(36) NULL,
    corrected_status VARCHAR(16) NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_appointment_event_type (appointment_id, event_type),
    INDEX ix_appointment_event_actor_user_id (actor_user_id),
    CONSTRAINT fk_appointment_event_booking FOREIGN KEY (appointment_id) REFERENCES appointments(id) ON DELETE RESTRICT,
    CONSTRAINT fk_appointment_event_actor FOREIGN KEY (actor_user_id) REFERENCES users(id) ON DELETE SET NULL,
    CONSTRAINT ck_appointment_event_type CHECK (event_type IN ('store_cancelled', 'customer_notified', 'checked_in', 'completed', 'customer_cancelled', 'rescheduled', 'no_show_marked', 'no_show_corrected')),
    CONSTRAINT ck_appointment_event_reason CHECK (
        (event_type IN ('store_cancelled', 'customer_cancelled', 'no_show_corrected') AND reason_text IS NOT NULL AND LENGTH(TRIM(reason_text)) > 0)
        OR (event_type IN ('customer_notified', 'checked_in', 'rescheduled', 'no_show_marked') AND reason_text IS NULL)
        OR (event_type = 'completed' AND (reason_text IS NULL OR LENGTH(TRIM(reason_text)) > 0))
    ),
    CONSTRAINT ck_event_cancellation_rule CHECK (event_type <> 'customer_cancelled' OR (is_late_cancel IS NOT NULL AND late_cancel_threshold_minutes_snapshot IS NOT NULL AND booking_violation_window_days_snapshot IS NOT NULL AND booking_violation_count_threshold_snapshot IS NOT NULL AND booking_restriction_days_snapshot IS NOT NULL)),
    CONSTRAINT ck_event_reschedule CHECK (event_type <> 'rescheduled' OR (previous_start_at IS NOT NULL AND new_start_at IS NOT NULL AND previous_start_at <> new_start_at)),
    CONSTRAINT ck_event_correction CHECK (event_type <> 'no_show_corrected' OR (corrected_status IS NOT NULL AND corrected_status IN ('completed', 'cancelled')))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 预约限制：同一违规事件最多触发一次；按顾客查询有效期，到期由时钟即时判定。
CREATE TABLE IF NOT EXISTS booking_restriction (
    id INT NOT NULL AUTO_INCREMENT,
    user_id INT NOT NULL,
    source_event_id INT NOT NULL,
    source_type VARCHAR(16) NOT NULL,
    starts_at DATETIME(6) NOT NULL,
    expires_at DATETIME(6) NOT NULL,
    violation_window_start_at DATETIME(6) NOT NULL,
    booking_violation_count_threshold_snapshot INT NOT NULL,
    released_at DATETIME(6) NULL,
    released_by_user_id INT NULL,
    release_reason VARCHAR(500) NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_booking_restriction_source (source_event_id),
    INDEX ix_booking_restriction_user_expiry (user_id, expires_at),
    CONSTRAINT fk_booking_restriction_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT,
    CONSTRAINT fk_booking_restriction_event FOREIGN KEY (source_event_id) REFERENCES appointment_event(id) ON DELETE RESTRICT,
    CONSTRAINT fk_booking_restriction_releaser FOREIGN KEY (released_by_user_id) REFERENCES users(id) ON DELETE SET NULL,
    CONSTRAINT ck_booking_restriction_source CHECK (source_type IN ('late_cancel', 'no_show')),
    CONSTRAINT ck_booking_restriction_period CHECK (violation_window_start_at < starts_at AND starts_at < expires_at),
    CONSTRAINT ck_booking_restriction_threshold CHECK (booking_violation_count_threshold_snapshot >= 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 注销后保留的有效限制只存摘要和期限，禁止重新关联历史信息。
CREATE TABLE IF NOT EXISTS retained_booking_restriction (
    wechat_identity_hmac BINARY(32) NOT NULL,
    expires_at DATETIME(6) NOT NULL,
    PRIMARY KEY (wechat_identity_hmac),
    INDEX ix_retained_booking_expiry (expires_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 暂停单独保存，用时段过期或撤销，不改变门店每天的营业时间。
CREATE TABLE IF NOT EXISTS store_closure (
    id INT NOT NULL AUTO_INCREMENT,
    closure_mode VARCHAR(16) NOT NULL,
    start_at DATETIME(6) NOT NULL,
    end_at DATETIME(6) NOT NULL,
    created_at DATETIME(6) NOT NULL,
    created_by_user_id INT NULL,
    request_id VARCHAR(36) NOT NULL,
    revoked_at DATETIME(6) NULL,
    revoked_by_user_id INT NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_store_closure_request (created_by_user_id, request_id),
    INDEX ix_store_closure_period (revoked_at, end_at, start_at),
    CONSTRAINT fk_store_closure_creator FOREIGN KEY (created_by_user_id) REFERENCES users(id) ON DELETE SET NULL,
    CONSTRAINT fk_store_closure_revoker FOREIGN KEY (revoked_by_user_id) REFERENCES users(id) ON DELETE SET NULL,
    CONSTRAINT ck_store_closure_mode CHECK (closure_mode IN ('duration', 'today', 'custom')),
    CONSTRAINT ck_store_closure_period CHECK (start_at < end_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 图片结构：文件表只登记Bucket/Key及实际文件属性，使用表通过外键关联业务。
-- 状态uploading先登记再上传；ready可引用；deleting禁止新引用，失败重试；deleted已物理删除。
-- unreferenced_at为未使用/解绑候选时间，真正清理前必须重新检查media_usage。
-- delete_error只保留安全错误类别，不保存密钥、签名URL或SDK异常正文。
-- 三个归属外键恰好一个有值；头像/Logo/封面位置固定0，唯一键防止并发插入两张。
CREATE TABLE IF NOT EXISTS media_asset (
	id INTEGER NOT NULL AUTO_INCREMENT,
	bucket_name VARCHAR(63) NOT NULL,
	object_key VARCHAR(255) NOT NULL,
	uploaded_by_user_id INTEGER NULL,
	upload_purpose VARCHAR(32) NOT NULL,
	mime_type VARCHAR(32) NOT NULL,
	byte_size INTEGER NOT NULL,
	width_px INTEGER NOT NULL,
	height_px INTEGER NOT NULL,
	file_status VARCHAR(16) NOT NULL,
	created_at DATETIME NOT NULL,
	unreferenced_since DATETIME,
	cleanup_reason_code VARCHAR(32),
	PRIMARY KEY (id),
	CONSTRAINT uq_media_object UNIQUE (bucket_name, object_key),
	CONSTRAINT ck_media_file_status CHECK (file_status IN ('uploading','ready','deleting','deleted')),
	CONSTRAINT ck_media_upload_purpose CHECK (upload_purpose IN ('avatar','store_logo','store_gallery','service_cover','service_detail')),
	CONSTRAINT ck_media_pixel_dimensions CHECK (byte_size > 0 AND width_px > 0 AND height_px > 0),
	FOREIGN KEY(uploaded_by_user_id) REFERENCES users (id) ON DELETE RESTRICT,
	INDEX ix_media_cleanup (file_status, unreferenced_since, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS media_usage (
	id INTEGER NOT NULL AUTO_INCREMENT,
	media_id INTEGER NOT NULL,
	user_id INTEGER,
	store_id INTEGER,
	service_id INTEGER,
	usage_location VARCHAR(32) NOT NULL,
	group_sort_order INTEGER NOT NULL,
	caption VARCHAR(255) NOT NULL,
	is_visible BOOL NOT NULL DEFAULT true,
	PRIMARY KEY (id),
	CONSTRAINT ck_media_one_owner CHECK ((user_id IS NOT NULL) + (store_id IS NOT NULL) + (service_id IS NOT NULL) = 1),
	CONSTRAINT ck_media_usage_location CHECK ((user_id IS NOT NULL AND usage_location = 'avatar') OR (store_id IS NOT NULL AND usage_location IN ('logo','exterior','environment','certificate','poster')) OR (service_id IS NOT NULL AND usage_location IN ('cover','detail','service_poster'))),
	CONSTRAINT ck_media_group_sort_order CHECK (group_sort_order >= 0 AND (usage_location NOT IN ('avatar','logo','cover','service_poster') OR group_sort_order = 0)),
	CONSTRAINT uq_media_user_slot UNIQUE (user_id, usage_location, group_sort_order),
	CONSTRAINT uq_media_store_slot UNIQUE (store_id, usage_location, group_sort_order),
	CONSTRAINT uq_media_service_slot UNIQUE (service_id, usage_location, group_sort_order),
	FOREIGN KEY(media_id) REFERENCES media_asset (id) ON DELETE RESTRICT,
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE RESTRICT,
	FOREIGN KEY(store_id) REFERENCES store_profile (id) ON DELETE RESTRICT,
	FOREIGN KEY(service_id) REFERENCES service_item (id) ON DELETE RESTRICT,
	INDEX ix_media_reference (media_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

    END IF;

    -- 字段差异逐项补齐。每条规则依次是表、列、SQL定义、MySQL类型、可空性、默认值。
    SET rules = JSON_ARRAY(
        JSON_ARRAY('store_profile', 'wechat_contact', 'VARCHAR(100) NOT NULL DEFAULT '''' COMMENT ''公开门店微信联系方式'' AFTER phone', 'varchar(100)', 'NO', ''),
        JSON_ARRAY('store_profile', 'latitude', 'DECIMAL(10,7) NULL COMMENT ''门店纬度，单位度'' AFTER wechat_contact', 'decimal(10,7)', 'YES', NULL),
        JSON_ARRAY('store_profile', 'longitude', 'DECIMAL(10,7) NULL COMMENT ''门店经度，单位度'' AFTER latitude', 'decimal(10,7)', 'YES', NULL),
        JSON_ARRAY('store_profile', 'late_cancel_threshold_minutes', 'INT NOT NULL DEFAULT 120 COMMENT ''临期取消的提前量，分钟。0表示开始前均为正常取消''', 'int', 'NO', '120'),
        JSON_ARRAY('store_profile', 'booking_violation_window_days', 'INT NOT NULL DEFAULT 30 COMMENT ''预约违规滚动统计窗口，天''', 'int', 'NO', '30'),
        JSON_ARRAY('store_profile', 'booking_violation_count_threshold', 'INT NOT NULL DEFAULT 2 COMMENT ''预约违规触发限制的次数''', 'int', 'NO', '2'),
        JSON_ARRAY('store_profile', 'booking_restriction_days', 'INT NOT NULL DEFAULT 7 COMMENT ''预约限制持续时间，天''', 'int', 'NO', '7'),
        JSON_ARRAY('store_profile', 'max_reschedules', 'INT NOT NULL DEFAULT 1 COMMENT ''每笔预约可成功改约的次数，0关闭''', 'int', 'NO', '1'),
        JSON_ARRAY('service_category', 'sort_order', 'INT NOT NULL DEFAULT 100 COMMENT ''分类展示排序，数字越小越靠前''', 'int', 'NO', '100'),
        JSON_ARRAY('users', 'check_in_lookup_window_started_at', 'DATETIME(6) NULL COMMENT ''快捷查码窗口开始时间UTC，尚未查码为NULL'' AFTER login_locked_until', 'datetime(6)', 'YES', NULL),
        JSON_ARRAY('users', 'check_in_lookup_request_count', 'INT NOT NULL DEFAULT 0 COMMENT ''当前快捷查码窗口内已计次数'' AFTER check_in_lookup_window_started_at', 'int', 'NO', '0'),
        JSON_ARRAY('users', 'booking_violation_reset_at', 'DATETIME(6) NULL COMMENT ''只统计严格晚于此时刻的预约违规，UTC''', 'datetime(6)', 'YES', NULL),
        JSON_ARRAY('appointment_event', 'is_late_cancel', 'BOOL NULL', 'tinyint(1)', 'YES', NULL),
        JSON_ARRAY('appointment_event', 'late_cancel_threshold_minutes_snapshot', 'INT NULL', 'int', 'YES', NULL),
        JSON_ARRAY('appointment_event', 'booking_violation_window_days_snapshot', 'INT NULL', 'int', 'YES', NULL),
        JSON_ARRAY('appointment_event', 'booking_violation_count_threshold_snapshot', 'INT NULL', 'int', 'YES', NULL),
        JSON_ARRAY('appointment_event', 'booking_restriction_days_snapshot', 'INT NULL', 'int', 'YES', NULL),
        JSON_ARRAY('appointment_event', 'previous_start_at', 'DATETIME NULL', 'datetime', 'YES', NULL),
        JSON_ARRAY('appointment_event', 'new_start_at', 'DATETIME NULL', 'datetime', 'YES', NULL),
        JSON_ARRAY('appointment_event', 'reschedule_request_id', 'VARCHAR(36) NULL', 'varchar(36)', 'YES', NULL),
        JSON_ARRAY('appointment_event', 'corrected_status', 'VARCHAR(16) NULL', 'varchar(16)', 'YES', NULL)
    );
    SET rule_no = 0;
    WHILE rule_no < JSON_LENGTH(rules) DO
        SET rule_data = JSON_EXTRACT(rules, CONCAT('$[', rule_no, ']'));
        SET rule_table = JSON_UNQUOTE(JSON_EXTRACT(rule_data, '$[0]'));
        SET rule_name = JSON_UNQUOTE(JSON_EXTRACT(rule_data, '$[1]'));
        SET rule_definition = JSON_UNQUOTE(JSON_EXTRACT(rule_data, '$[2]'));
        SELECT MAX(COLUMN_TYPE), MAX(IS_NULLABLE), MAX(COLUMN_DEFAULT)
          INTO actual_definition, actual_nullable, actual_default
        FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = target_schema AND TABLE_NAME = rule_table AND COLUMN_NAME = rule_name;

        IF actual_definition IS NULL THEN
            SET @service_booking_schema_sql = CONCAT('ALTER TABLE ', rule_table, ' ADD COLUMN ', rule_name, ' ', rule_definition);
            PREPARE service_booking_schema_statement FROM @service_booking_schema_sql;
            EXECUTE service_booking_schema_statement;
            DEALLOCATE PREPARE service_booking_schema_statement;
            SET changes_applied = changes_applied + 1;
        ELSEIF actual_definition <> JSON_UNQUOTE(JSON_EXTRACT(rule_data, '$[3]'))
            OR actual_nullable <> JSON_UNQUOTE(JSON_EXTRACT(rule_data, '$[4]'))
            OR NOT (actual_default <=> NULLIF(JSON_UNQUOTE(JSON_EXTRACT(rule_data, '$[5]')), 'null')) THEN
            SET error_detail = CONCAT('Unexpected column definition: ', rule_table, '.', rule_name);
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = error_detail;
        END IF;
        SET rule_no = rule_no + 1;
    END WHILE;

    -- 注销只放宽可空性。先核对原类型，预约字段和签到码约束一起改。
    IF (SELECT COUNT(*) FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = target_schema AND TABLE_NAME = 'appointments'
          AND ((COLUMN_NAME = 'user_id' AND COLUMN_TYPE = 'int')
            OR (COLUMN_NAME = 'check_in_code' AND COLUMN_TYPE = 'char(6)')
            OR (COLUMN_NAME = 'request_id' AND COLUMN_TYPE = 'varchar(36)'))) <> 3 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Unexpected appointment identity, check-in or request column type';
    END IF;
    SET change_nullability = EXISTS (
        SELECT 1 FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = target_schema AND TABLE_NAME = 'appointments'
          AND COLUMN_NAME IN ('user_id', 'check_in_code', 'request_id') AND IS_NULLABLE = 'NO'
    );

    SELECT MAX(COLUMN_TYPE), MAX(IS_NULLABLE) INTO actual_definition, actual_nullable
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = target_schema AND TABLE_NAME = 'media_asset' AND COLUMN_NAME = 'uploaded_by_user_id';
    IF NOT (actual_definition <=> 'int') THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Unexpected media_asset.uploaded_by_user_id type';
    END IF;
    IF actual_nullable = 'NO' THEN
        ALTER TABLE media_asset MODIFY COLUMN uploaded_by_user_id INTEGER NULL;
        SET changes_applied = changes_applied + 1;
    END IF;

    -- CHECK 规则保存最新表达式和已知旧表达式。遇到自定义定义时报错。
    SET rules = JSON_ARRAY(
        JSON_ARRAY('store_profile', 'ck_store_coordinates', '(latitude IS NULL AND longitude IS NULL) OR (latitude IS NOT NULL AND longitude IS NOT NULL AND latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180)', NULL),
        JSON_ARRAY('store_profile', 'ck_store_late_cancel_threshold_minutes', 'late_cancel_threshold_minutes BETWEEN 0 AND 2147483647', NULL),
        JSON_ARRAY('store_profile', 'ck_store_booking_violation_window_days', 'booking_violation_window_days BETWEEN 1 AND 36500', NULL),
        JSON_ARRAY('store_profile', 'ck_store_booking_violation_count_threshold', 'booking_violation_count_threshold BETWEEN 1 AND 2147483647', NULL),
        JSON_ARRAY('store_profile', 'ck_store_booking_restriction_days', 'booking_restriction_days BETWEEN 1 AND 36500', NULL),
        JSON_ARRAY('store_profile', 'ck_store_max_reschedules', 'max_reschedules BETWEEN 0 AND 1', NULL),
        JSON_ARRAY('service_category', 'ck_category_sort_order', 'sort_order >= 0', NULL),
        JSON_ARRAY('appointments', 'ck_appointment_status', 'status IN (''confirmed'', ''in_service'', ''completed'', ''cancelled'', ''no_show'')', 'status IN (''confirmed'', ''in_service'', ''completed'', ''cancelled'')'),
        JSON_ARRAY('appointments', 'ck_appointment_check_in_code', '(user_id IS NULL AND check_in_code IS NULL AND request_id IS NULL) OR (user_id IS NOT NULL AND check_in_code IS NOT NULL AND LENGTH(check_in_code) = 6 AND request_id IS NOT NULL)', 'LENGTH(check_in_code) = 6'),
        JSON_ARRAY('appointment_event', 'ck_appointment_event_type', 'event_type IN (''store_cancelled'', ''customer_notified'', ''checked_in'', ''completed'', ''customer_cancelled'', ''rescheduled'', ''no_show_marked'', ''no_show_corrected'')', 'event_type IN (''store_cancelled'', ''customer_notified'', ''checked_in'', ''completed'')'),
        JSON_ARRAY('appointment_event', 'ck_appointment_event_reason', '(event_type IN (''store_cancelled'', ''customer_cancelled'', ''no_show_corrected'') AND reason_text IS NOT NULL AND LENGTH(TRIM(reason_text)) > 0) OR (event_type IN (''customer_notified'', ''checked_in'', ''rescheduled'', ''no_show_marked'') AND reason_text IS NULL) OR (event_type = ''completed'' AND (reason_text IS NULL OR LENGTH(TRIM(reason_text)) > 0))', '(event_type = ''store_cancelled'' AND reason_text IS NOT NULL AND LENGTH(TRIM(reason_text)) > 0) OR (event_type IN (''customer_notified'', ''checked_in'') AND reason_text IS NULL) OR (event_type = ''completed'' AND (reason_text IS NULL OR LENGTH(TRIM(reason_text)) > 0))'),
        JSON_ARRAY('appointment_event', 'ck_event_cancellation_rule', 'event_type <> ''customer_cancelled'' OR (is_late_cancel IS NOT NULL AND late_cancel_threshold_minutes_snapshot IS NOT NULL AND booking_violation_window_days_snapshot IS NOT NULL AND booking_violation_count_threshold_snapshot IS NOT NULL AND booking_restriction_days_snapshot IS NOT NULL)', NULL),
        JSON_ARRAY('appointment_event', 'ck_event_reschedule', 'event_type <> ''rescheduled'' OR (previous_start_at IS NOT NULL AND new_start_at IS NOT NULL AND previous_start_at <> new_start_at)', 'event_type <> ''rescheduled'' OR (reschedule_request_id IS NOT NULL AND previous_start_at IS NOT NULL AND new_start_at IS NOT NULL AND previous_start_at <> new_start_at)'),
        JSON_ARRAY('appointment_event', 'ck_event_correction', 'event_type <> ''no_show_corrected'' OR (corrected_status IS NOT NULL AND corrected_status IN (''completed'', ''cancelled''))', NULL),
        JSON_ARRAY('media_usage', 'ck_media_usage_location', '(user_id IS NOT NULL AND usage_location = ''avatar'') OR (store_id IS NOT NULL AND usage_location IN (''logo'',''exterior'',''environment'',''certificate'',''poster'')) OR (service_id IS NOT NULL AND usage_location IN (''cover'',''detail'',''service_poster''))', '(user_id IS NOT NULL AND usage_location = ''avatar'') OR (store_id IS NOT NULL AND usage_location IN (''logo'',''exterior'',''environment'',''certificate'',''poster'')) OR (service_id IS NOT NULL AND usage_location IN (''cover'',''detail''))'),
        JSON_ARRAY('media_usage', 'ck_media_group_sort_order', 'group_sort_order >= 0 AND (usage_location NOT IN (''avatar'',''logo'',''cover'',''service_poster'') OR group_sort_order = 0)', 'group_sort_order >= 0 AND (usage_location NOT IN (''avatar'',''logo'',''cover'') OR group_sort_order = 0)')
    );
    SET rule_no = 0;
    WHILE rule_no < JSON_LENGTH(rules) DO
        SET rule_data = JSON_EXTRACT(rules, CONCAT('$[', rule_no, ']'));
        SET rule_table = JSON_UNQUOTE(JSON_EXTRACT(rule_data, '$[0]'));
        SET rule_name = JSON_UNQUOTE(JSON_EXTRACT(rule_data, '$[1]'));
        SET rule_definition = JSON_UNQUOTE(JSON_EXTRACT(rule_data, '$[2]'));
        SET old_definition = NULLIF(JSON_UNQUOTE(JSON_EXTRACT(rule_data, '$[3]')), 'null');
        SELECT MAX(cc.CHECK_CLAUSE), MAX(tc.ENFORCED) INTO actual_definition, actual_enforced
        FROM information_schema.TABLE_CONSTRAINTS AS tc
        JOIN information_schema.CHECK_CONSTRAINTS AS cc
          ON cc.CONSTRAINT_SCHEMA = tc.CONSTRAINT_SCHEMA AND cc.CONSTRAINT_NAME = tc.CONSTRAINT_NAME
        WHERE tc.TABLE_SCHEMA = target_schema AND tc.TABLE_NAME = rule_table
          AND tc.CONSTRAINT_NAME = rule_name AND tc.CONSTRAINT_TYPE = 'CHECK';

        -- MySQL 会给表达式加反引号、字符集前缀和括号，先统一文本格式。
        SET actual_definition = REGEXP_REPLACE(REPLACE(REPLACE(LOWER(actual_definition), '_utf8mb4', ''), CHAR(92), ''), '[`()[:space:]]', '');
        SET old_definition = REGEXP_REPLACE(LOWER(old_definition), '[`()[:space:]]', '');
        IF actual_definition IS NOT NULL AND (
            actual_enforced <> 'YES' OR (
                actual_definition <> REGEXP_REPLACE(LOWER(rule_definition), '[`()[:space:]]', '')
                AND NOT (actual_definition <=> old_definition)
            )
        ) THEN
            SET error_detail = CONCAT('Unexpected check definition: ', rule_table, '.', rule_name);
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = error_detail;
        END IF;

        SET ddl_suffix = '';
        IF rule_name = 'ck_appointment_check_in_code' AND change_nullability THEN
            SET ddl_suffix = CONCAT(
                'MODIFY COLUMN user_id INT NULL COMMENT ''发起账号由JWT确定；注销后清空'', ',
                'MODIFY COLUMN check_in_code CHAR(6) NULL COMMENT ''六位签到码，保留前导零；注销后清空'', ',
                'MODIFY COLUMN request_id VARCHAR(36) NULL COMMENT ''客户端生成的UUID，同次重试沿用；注销后清空'', '
            );
        END IF;
        IF actual_definition IS NULL OR ddl_suffix <> ''
            OR actual_definition <> REGEXP_REPLACE(LOWER(rule_definition), '[`()[:space:]]', '') THEN
            SET @service_booking_schema_sql = CONCAT(
                'ALTER TABLE ', rule_table, ' ',
                IF(actual_definition IS NULL, '', CONCAT('DROP CHECK ', rule_name, ', ')), ddl_suffix,
                'ADD CONSTRAINT ', rule_name, ' CHECK (', rule_definition, ')'
            );
            PREPARE service_booking_schema_statement FROM @service_booking_schema_sql;
            EXECUTE service_booking_schema_statement;
            DEALLOCATE PREPARE service_booking_schema_statement;
            SET changes_applied = changes_applied + 1;
        END IF;
        SET rule_no = rule_no + 1;
    END WHILE;

    -- 快捷签到索引已有且一致则跳过，比较列顺序和可见性。
    SELECT GROUP_CONCAT(COLUMN_NAME ORDER BY SEQ_IN_INDEX), MIN(IS_VISIBLE)
      INTO actual_definition, actual_enforced
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = target_schema AND TABLE_NAME = 'appointments'
      AND INDEX_NAME = 'ix_appointment_check_in_lookup';
    IF actual_definition IS NULL THEN
        ALTER TABLE appointments ADD INDEX ix_appointment_check_in_lookup (check_in_code, status, end_at);
        SET changes_applied = changes_applied + 1;
    ELSEIF actual_definition <> 'check_in_code,status,end_at' OR actual_enforced <> 'YES' OR EXISTS (
        SELECT 1 FROM information_schema.STATISTICS
        WHERE TABLE_SCHEMA = target_schema AND TABLE_NAME = 'appointments'
          AND INDEX_NAME = 'ix_appointment_check_in_lookup'
          AND (NON_UNIQUE <> 1 OR SUB_PART IS NOT NULL OR COLLATION <> 'A' OR INDEX_TYPE <> 'BTREE')
    ) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Unexpected ix_appointment_check_in_lookup definition';
    END IF;

    DO RELEASE_LOCK(lock_name);
    SET lock_held = 0;
    SET @service_booking_schema_sql = NULL;
    SELECT target_schema AS target_database,
           CASE WHEN starting_tables = 0 THEN 'initialized'
                WHEN starting_tables < 11 OR changes_applied > 0 THEN 'upgraded'
                ELSE 'up_to_date' END AS schema_result,
           11 - starting_tables AS tables_created,
           changes_applied AS changes_applied;
END$$
DELIMITER ;
CALL __service_booking_apply_schema();
DROP PROCEDURE __service_booking_apply_schema;
