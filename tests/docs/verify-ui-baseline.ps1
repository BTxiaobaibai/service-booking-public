# UI 留档检查：验证已确认页面文件与当前关键业务规则是否保留。
$ErrorActionPreference = 'Stop'

# 以脚本目录定位已确认的小程序与后台视觉留档。
$workspaceDir = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$baselineDir = Join-Path $workspaceDir 'design\ui-baseline'
$htmlFiles = @(
    'index.html',
    '01-home-trust-first.html',
    '02-store-detail.html',
    '03-store-detail-posters.html',
    '04-service-tabs.html',
    '05-appointment-flow.html',
    '07-appointment-management.html',
    '08-science-content.html',
    '09-profile.html',
    '10-profile-settings.html',
    '11-contact-feedback.html',
    'admin-foundation.html',
    'admin-booking-list.html',
    'admin-booking-operations.html',
    'admin-booking-cancellation.html',
    'admin-booking-no-show.html',
    'admin-booking-restriction-release.html',
    'admin-workbench-booking-closures.html',
    'admin-store-settings.html',
    'admin-service-catalog.html',
    'admin-account-management.html',
    'admin-booking-violation-reset.html',
    'admin-customers-profile-audit.html'
)

$failures = [System.Collections.Generic.List[string]]::new()
$contents = @{}

# 确认留档是完整HTML文件；这里只读源码，不启动浏览器或执行页面脚本。
foreach ($name in $htmlFiles) {
    $path = Join-Path $baselineDir $name
    if (-not (Test-Path -LiteralPath $path)) {
        $failures.Add("缺少文件：$name")
        continue
    }

    $content = Get-Content -LiteralPath $path -Raw
    $contents[$name] = $content
    if ($content -notmatch '^<!DOCTYPE html>' -or $content -notmatch '</html>\s*$') {
        $failures.Add("不是完整独立HTML：$name")
    }
}

# 禁止已淘汰的备选方向和选择控件混入已确认视觉基线。
$forbiddenPatterns = [ordered]@{
    '交互选择标记' = 'data-choice=|onclick="toggleSelect|function toggleSelect'
    '未选首页方向' = '项目转化优先|预约效率优先'
    '未选海报方向' = '淘宝式长图在前'
    '备选方案编号' = '采用A方案|采用B方案|采用C方案|<span class="badge">[ABC]</span>|<span class="letter">[ABC]</span>'
    '已删除方案说明' = '已删除|class="removed"'
}

foreach ($entry in $contents.GetEnumerator()) {
    foreach ($rule in $forbiddenPatterns.GetEnumerator()) {
        if ($entry.Value -match $rule.Value) {
            $failures.Add("$($entry.Key)仍包含$($rule.Key)")
        }
    }
}

# 用关键文字保留已确认方向；文本匹配不能代替页面交互验收。
$requiredText = [ordered]@{
    '01-home-trust-first.html' = '门店信任优先'
    '02-store-detail.html' = '独立门店详情页'
    '03-store-detail-posters.html' = '信息与资质在前'
    '04-service-tabs.html' = '刮痧和拔罐归入养生服务'
    '05-appointment-flow.html' = '预约已确认'
    '07-appointment-management.html' = '本次属于临期取消'
    '08-science-content.html' = '原生微信分享'
    '10-profile-settings.html' = '预约联系电话'
    '11-contact-feedback.html' = '已确认视觉留档'
    'admin-foundation.html' = '重置演示'
    'admin-booking-list.html' = '重置演示'
    'admin-booking-operations.html' = '重置演示'
    'admin-booking-cancellation.html' = '重置演示'
    'admin-booking-no-show.html' = '重置演示'
    'admin-booking-restriction-release.html' = '重置演示'
    'admin-workbench-booking-closures.html' = '重置演示'
    'admin-store-settings.html' = '重置演示'
    'admin-service-catalog.html' = '重置演示'
    'admin-account-management.html' = '重置演示'
    'admin-booking-violation-reset.html' = '重置演示'
    'admin-customers-profile-audit.html' = '返回顾客档案'
}

foreach ($rule in $requiredText.GetEnumerator()) {
    if (-not $contents.ContainsKey($rule.Key) -or -not $contents[$rule.Key].Contains($rule.Value)) {
        $failures.Add("$($rule.Key)缺少已确认内容：$($rule.Value)")
    }
}

# 检查营业时间已改为连续时段，没有残留旧午休、晚饭分组。
foreach ($name in @('01-home-trust-first.html', '02-store-detail.html', '05-appointment-flow.html', '07-appointment-management.html', '11-contact-feedback.html')) {
    if (-not $contents.ContainsKey($name)) { continue }
    if (-not $contents[$name].Contains('07:30—21:30')) {
        $failures.Add("$($name)缺少当前连续营业时间")
    }
    if ($contents[$name] -match '08:00(?:—|–)12:00|13:00(?:—|–)18:00|19:00(?:—|–)21:00') {
        $failures.Add("$($name)仍包含旧分段营业时间")
    }
}

foreach ($name in @('05-appointment-flow.html', '07-appointment-management.html')) {
    if (-not $contents.ContainsKey($name)) { continue }
    if ($contents[$name] -match 'class="period"') {
        $failures.Add("$($name)仍包含旧早午晚展示分组")
    }
}

# 05 号展示动态选时和详情，07 号复用同一留档并单独保留变更流程。
$bookingPreviews = [ordered]@{
    '05-appointment-flow.html' = @('data-continuous-times', '选择改约时间', 'rbo-code-grid', '提交成功后直接进入本次预约详情')
    '07-appointment-management.html' = @('href="05-appointment-flow.html"', '原预约时间', '新预约时间')
}
foreach ($entry in $bookingPreviews.GetEnumerator()) {
    if (-not $contents.ContainsKey($entry.Key)) { continue }
    foreach ($text in $entry.Value) {
        if (-not $contents[$entry.Key].Contains($text)) {
            $failures.Add("$($entry.Key)缺少预约视觉基线内容：$text")
        }
    }
}

# 留档共用品牌样式与资源，避免各页复制后出现主题不一致。
foreach ($name in $htmlFiles | Where-Object { $_ -ne 'index.html' }) {
    if ($contents.ContainsKey($name) -and -not $contents[$name].Contains('href="brand-theme.css"')) {
        $failures.Add("$($name)未引用共享品牌样式")
    }
}
foreach ($asset in @('brand-theme.css', 'brand-logo.webp')) {
    if (-not (Test-Path -LiteralPath (Join-Path $baselineDir $asset))) {
        $failures.Add("缺少可迁移的品牌资源：$asset")
    }
}

# 小程序索引保留十份留档，后台基础留档使用独立入口。
if ($contents.ContainsKey('index.html')) {
    foreach ($adminPage in @('admin-foundation.html', 'admin-booking-list.html', 'admin-booking-operations.html', 'admin-booking-cancellation.html')) {
        if (-not $contents['index.html'].Contains('href="' + $adminPage + '"')) {
            $failures.Add("索引缺少 PC 后台留档入口：$adminPage")
        }
    }
    $links = [regex]::Matches($contents['index.html'], '(?:src|href)="([0-9][^"]+\.html)"') |
        ForEach-Object { $_.Groups[1].Value } |
        Sort-Object -Unique
    if ($links.Count -ne 10) {
        $failures.Add("索引应包含10个当前留档链接，实际为$($links.Count)个")
    }
    foreach ($link in $links) {
        if (-not (Test-Path -LiteralPath (Join-Path $baselineDir $link))) {
            $failures.Add("索引链接目标不存在：$link")
        }
    }
}

if ($failures.Count -gt 0) {
    $failures | ForEach-Object { Write-Error $_ -ErrorAction Continue }
    throw "UI视觉基线验证失败，共$($failures.Count)项。"
}

Write-Output "UI视觉基线验证通过，共检查$($htmlFiles.Count)个HTML文件。"
