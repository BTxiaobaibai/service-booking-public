# 技术参考检查：验证文档范围、本地链接与 JSON 示例的基本完整性。
$ErrorActionPreference = 'Stop'

# 以脚本位置定位仓库，避免从其他工作目录执行时检查到错误文件。
$workspaceDir = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$docNames = @('docs\reference\database-design-v1.md', 'docs\reference\api-contract-v1.md', 'docs\product\prd.md', 'docs\product\ui-layout-baseline.md', 'docs\product\mvp.md', 'docs\reference\system-architecture-design.md')
$failures = [System.Collections.Generic.List[string]]::new()
$jsonCount = 0
$linkCount = 0

# 只检查文档存在、最新规则、链接及代码块闭合，不执行示例接口或SQL。
foreach ($docName in $docNames) {
    $docPath = Join-Path $workspaceDir $docName
    if (-not (Test-Path -LiteralPath $docPath)) {
        $failures.Add("缺少文档：$docName")
        continue
    }
    $content = Get-Content -LiteralPath $docPath -Raw -Encoding UTF8
    if (-not $content.StartsWith('# ')) {
        $failures.Add("文档缺少一级标题：$docName")
    }
    if (-not $content.Contains('07:30—21:30')) {
        $failures.Add("文档缺少当前连续营业时间：$docName")
    }
    if ($content -match '08:00(?:—|–|至)12:00|13:00(?:—|–|至)18:00|19:00(?:—|–|至)21:00|预约不得跨越午休|避免缓冲侵占午休') {
        $failures.Add("文档仍包含旧分段营业或固定午休规则：$docName")
    }

    $fences = [regex]::Matches($content, '(?m)^```[^\r\n]*$')
    if ($fences.Count % 2 -ne 0) {
        $failures.Add("代码块未闭合：$docName")
    }

    foreach ($match in [regex]::Matches($content, '\[[^\]]+\]\(([^\)]+)\)')) {
        $target = $match.Groups[1].Value
        if ($target -match '^https?://' -or $target.StartsWith('#')) {
            continue
        }
        $relativeTarget = $target.Split('#')[0]
        $resolved = Join-Path (Split-Path $docPath -Parent) $relativeTarget
        $linkCount++
        if (-not (Test-Path -LiteralPath $resolved)) {
            $failures.Add("文档链接不存在：$docName -> $target")
        }
    }

    foreach ($match in [regex]::Matches($content, '(?s)```json\r?\n(.*?)\r?\n```')) {
        try {
            # 将JSON代码块作为数据解析，仅检查语法，不向服务器发送请求。
            $null = ConvertFrom-Json -InputObject $match.Groups[1].Value
            $jsonCount++
        } catch {
            $failures.Add("JSON示例无效：$docName")
        }
    }
}

$dbPath = Join-Path $workspaceDir 'docs\reference\database-design-v1.md'
$apiPath = Join-Path $workspaceDir 'docs\reference\api-contract-v1.md'
if ((Test-Path -LiteralPath $dbPath) -and (Test-Path -LiteralPath $apiPath)) {
    $db = Get-Content -LiteralPath $dbPath -Raw -Encoding UTF8
    $api = Get-Content -LiteralPath $apiPath -Raw -Encoding UTF8
    foreach ($text in @('不建联系人表', 'appointment_date_lock', 'occupied_end_at', '07:30—21:30', '中午12点不再是阻断边界', '字段和数据库术语入门', '用一笔预约串起这些表')) {
        if (-not $db.Contains($text)) { $failures.Add("数据库约定缺少：$text") }
    }
    if ($db -notmatch '(?m)^\| online_capacity \| INT \| 必填；默认2 \|') {
        $failures.Add('线上容量的字段类型、默认值或说明不完整')
    }

    # 这里校验的是完整技术参考的字段说明，不代表当前版本要创建这些表。
    $fieldManifest = [ordered]@{
        'store_profile' = @('id', 'created_at', 'updated_at', 'version', 'code', 'name', 'tagline', 'introduction_html', 'province', 'city', 'district', 'address', 'phone', 'wechat_contact', 'latitude', 'longitude', 'timezone', 'health_certificate_held', 'default_share_media_id', 'show_service_statistics', 'nonmedical_notice', 'booking_notice')
        'opening_period' = @('id', 'created_at', 'updated_at', 'version', 'weekday', 'start_time', 'end_time', 'sort_order')
        'booking_rule' = @('id', 'created_at', 'updated_at', 'version', 'advance_days', 'slot_step_minutes', 'online_capacity', 'buffer_minutes', 'max_reschedules', 'late_cancel_minutes', 'late_cancel_window_days', 'late_cancel_threshold', 'restriction_days', 'configuration_version')
        'store_closure' = @('id', 'created_at', 'updated_at', 'version', 'start_at', 'end_at', 'kind', 'reason', 'active', 'created_by_user_id', 'created_by_admin_id')
        'legal_document' = @('id', 'created_at', 'updated_at', 'version', 'kind', 'revision', 'title', 'body_html', 'published', 'published_at')
        'service_category' = @('id', 'created_at', 'updated_at', 'version', 'code', 'name', 'business_type', 'sort_order', 'active')
        'service_item' = @('id', 'created_at', 'updated_at', 'version', 'code', 'category_id', 'business_type', 'name', 'summary', 'price_cent', 'duration_minutes', 'booking_enabled', 'published', 'sort_order', 'recommended', 'detail_html', 'scenes_text', 'precautions_text', 'review_count', 'rating_sum', 'like_count', 'favorite_count')
        'staff' = @('id', 'created_at', 'updated_at', 'version', 'code', 'name', 'introduction', 'active', 'sort_order')
        'service_staff' = @('service_id', 'staff_id')
        'app_user' = @('id', 'created_at', 'updated_at', 'version', 'identity_provider', 'wx_app_id', 'wx_open_id', 'dev_fixture_code', 'nickname', 'booking_phone', 'phone_source', 'role', 'status', 'agreement_revision', 'privacy_revision')
        'admin_account' = @('id', 'created_at', 'updated_at', 'version', 'username', 'password_hash', 'must_change_password', 'status', 'linked_user_id')
        'auth_session' = @('id', 'created_at', 'updated_at', 'app_user_id', 'admin_account_id', 'access_token_hash', 'expires_at', 'revoked_at', 'last_seen_at')
        'account_action_proof' = @('id', 'created_at', 'updated_at', 'user_id', 'session_id', 'purpose', 'proof_hash', 'expires_at', 'consumed_at')
        'appointment' = @('id', 'created_at', 'updated_at', 'version', 'public_no', 'booked_by_user_id', 'service_id', 'staff_id', 'service_name_snapshot', 'staff_name_snapshot', 'price_cent_snapshot', 'duration_minutes_snapshot', 'buffer_minutes_snapshot', 'store_snapshot', 'booking_phone_snapshot', 'note', 'local_date', 'start_at', 'service_end_at', 'occupied_end_at', 'status', 'reschedule_count', 'checked_in_at', 'completed_at', 'cancelled_at', 'cancel_reason_code', 'cancel_reason_text', 'is_late_cancel', 'late_cancel_exempted', 'cancelled_by', 'rule_snapshot', 'cancel_rule_snapshot')
        'appointment_date_lock' = @('local_date', 'created_at')
        'appointment_event' = @('id', 'appointment_id', 'event_type', 'from_status', 'to_status', 'actor_user_id', 'actor_admin_id', 'occurred_at', 'reason_code', 'reason_text', 'before_data', 'after_data', 'request_id', 'appointment_version')
        'booking_restriction' = @('id', 'created_at', 'updated_at', 'version', 'user_id', 'source_type', 'source_appointment_id', 'starts_at', 'expires_at', 'released_at', 'release_reason', 'retained_identity_hmac')
        'idempotency_record' = @('id', 'created_at', 'updated_at', 'user_id', 'scope', 'idempotency_key', 'request_hash', 'resource_type', 'resource_id', 'result_code', 'safe_result', 'expires_at')
        'media_asset' = @('id', 'updated_at', 'object_key', 'storage_driver', 'mime_type', 'byte_size', 'width', 'height', 'sha256', 'visibility', 'status', 'uploaded_by_user_id', 'uploaded_by_admin_id', 'uploaded_at')
        'media_usage' = @('id', 'created_at', 'updated_at', 'version', 'media_id', 'owner_type', 'owner_code', 'usage_role', 'position', 'caption', 'published')
        'article_category' = @('id', 'created_at', 'updated_at', 'version', 'code', 'name', 'sort_order', 'active')
        'article' = @('id', 'created_at', 'updated_at', 'version', 'code', 'owner_user_id', 'owner_admin_id', 'current_edit_version_id', 'published_version_id', 'status', 'first_published_at', 'last_published_at', 'view_count', 'like_count', 'favorite_count')
        'article_version' = @('id', 'created_at', 'updated_at', 'version', 'article_id', 'code', 'revision', 'category_id', 'title', 'summary', 'body_html', 'author_display', 'created_by_user_id', 'created_by_admin_id', 'tags', 'cover_media_id', 'share_title', 'share_media_id', 'related_service_codes', 'related_article_codes', 'review_status', 'submitted_at', 'reviewed_at', 'reviewed_by_user_id', 'reviewed_by_admin_id', 'review_reason')
        'feedback' = @('id', 'created_at', 'updated_at', 'version', 'user_id', 'content', 'callback_allowed', 'callback_phone_snapshot', 'status', 'handled_at', 'handled_by_admin_id', 'handled_by_user_id', 'handling_note')
        'audit_log' = @('id', 'created_at', 'actor_user_id', 'actor_admin_id', 'action', 'resource_type', 'resource_id', 'result', 'request_id', 'summary')
        'scheduler_run' = @('id', 'job_name', 'started_at', 'finished_at', 'success_count', 'failure_count', 'status', 'error_code')
        'daily_activity' = @('id', 'local_date', 'actor_kind', 'actor_hash', 'user_id', 'first_seen_at', 'last_seen_at')
        'content_daily_view' = @('id', 'created_at', 'local_date', 'content_type', 'content_id', 'viewer_hash')
    }
    foreach ($entry in $fieldManifest.GetEnumerator()) {
        $heading = '(?m)^### ' + [regex]::Escape($entry.Key) + ' '
        $headingMatch = [regex]::Match($db, $heading)
        if (-not $headingMatch.Success) {
            $failures.Add("缺少逐表讲解：$($entry.Key)")
            continue
        }
        $afterHeading = $db.Substring($headingMatch.Index)
        $nextHeading = [regex]::Match($afterHeading.Substring(4), '(?m)^#{2,3} ')
        $section = if ($nextHeading.Success) { $afterHeading.Substring(0, $nextHeading.Index + 4) } else { $afterHeading }
        foreach ($field in $entry.Value) {
            # 同时支持LF和Windows的CRLF换行，字段数量和内容校验保持不变。
            $fieldPattern = '(?m)^\| ' + [regex]::Escape($field) + ' \| [^|\r\n]+ \| [^|\r\n]+ \| [^|\r\n]+ \|\r?$'
            if ($section -notmatch $fieldPattern) {
                $failures.Add("字段缺少类型、空值/默认值或用途：$($entry.Key).$field")
            }
        }
    }
    # 路由初审替代旧协议草案；错误码下一版再审，不强制保留旧枚举/请求头约定。
    foreach ($text in @('不接受OpenID', '手机号', 'request_id', '临期取消', '签到不是完成的必经步骤', '同一套身份和权限规则', '/api/bookings', '/api/admin/bookings')) {
        if (-not $api.Contains($text)) { $failures.Add("API约定缺少：$text") }
    }
    if ($api.Contains('NEEDS_VERIFICATION') -or $db.Contains('NEEDS_VERIFICATION') -or $db.Contains('verification_delay_minutes')) {
        $failures.Add('API或数据库参考仍包含已取消的中间状态或延迟字段')
    }
}

if ($jsonCount -lt 1) {
    $failures.Add('没有检测到JSON示例，需检查文档或验证规则')
}

# 集中输出静态错误并返回失败，不以文档检查代替API或MySQL测试。
if ($failures.Count -gt 0) {
    $failures | ForEach-Object { Write-Error $_ -ErrorAction Continue }
    throw "工程文档静态验证失败，共$($failures.Count)项。"
}

Write-Output "工程文档静态验证通过：$($docNames.Count)份文档，$($linkCount)个本地链接，$($jsonCount)个JSON示例。此检查不代表API或MySQL测试已通过。"
