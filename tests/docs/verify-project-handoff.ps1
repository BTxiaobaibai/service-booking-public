# 交接文档检查：验证阅读入口、本地链接、版本清单与当前代码状态。
$ErrorActionPreference = 'Stop'

# PSScriptRoot是脚本目录，从它定位仓库根目录，不依赖调用时的终端位置。
$workspaceDir = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
# 按系统路径分隔符和大小写规则限定仓库边界，避免同名前缀的目录通过。
$separator = [System.IO.Path]::DirectorySeparatorChar
$workspacePrefix = $workspaceDir.TrimEnd($separator) + $separator
$pathComparison = if ($separator -eq '\') {
    [System.StringComparison]::OrdinalIgnoreCase
} else {
    [System.StringComparison]::Ordinal
}
$docNames = @(
    'README.md', 'AGENTS.md', 'apps\README.md', 'apps\backend\README.md', 'apps\client\README.md',
    'apps\admin\README.md', 'design\README.md', 'docs\roadmap.md', 'docs\status.md', 'docs\backlog.md',
    'docs\product\mvp.md', 'docs\product\prd.md', 'docs\product\ui-layout-baseline.md',
    'docs\reference\system-architecture-design.md', 'docs\reference\database-design-v1.md',
    'docs\reference\api-contract-v1.md'
)
$failures = [System.Collections.Generic.List[string]]::new()
$contents = @{}
$linkCount = 0

# 检查文档存在、标题、代码块及本地链接；只读文件，不执行文档里的命令。
foreach ($docName in $docNames) {
    $docPath = Join-Path $workspaceDir $docName
    if (-not (Test-Path -LiteralPath $docPath -PathType Leaf)) {
        $failures.Add("缺少交接文档：$docName")
        continue
    }
    $content = Get-Content -LiteralPath $docPath -Raw -Encoding UTF8
    $contents[$docName] = $content
    if (-not $content.StartsWith('# ')) {
        $failures.Add("文档缺少一级标题：$docName")
    }
    $fences = [regex]::Matches($content, '(?m)^' + [char]96 + [char]96 + [char]96 + '[^\r\n]*$')
    if ($fences.Count % 2 -ne 0) {
        $failures.Add("代码块未闭合：$docName")
    }
    $markdownLinks = [regex]::Matches($content, '\[[^\]\r\n]+\]\(([^)\r\n]+)\)')
    $imageLinks = [regex]::Matches($content, '<img\b[^>]*\bsrc="([^"\r\n]+)"')
    foreach ($match in @($markdownLinks) + @($imageLinks)) {
        $target = $match.Groups[1].Value.Trim()
        if ($target -match '^(?:https?://|mailto:)' -or $target.StartsWith('#')) { continue }
        $pathPart = $target.Split('#')[0]
        if ([string]::IsNullOrWhiteSpace($pathPart)) { continue }
        $resolved = [System.IO.Path]::GetFullPath((Join-Path (Split-Path $docPath -Parent) $pathPart))
        $linkCount++
        if (-not $resolved.StartsWith($workspacePrefix, $pathComparison)) {
            $failures.Add("本地链接超出工作区：$docName -> $target")
        } elseif (-not (Test-Path -LiteralPath $resolved)) {
            $failures.Add("本地链接目标不存在：$docName -> $target")
        }
    }
}

$expectedVersions = @('v0.1.1', 'v0.1.2', 'v0.1.3', 'v0.2', 'v0.3', 'v0.4.1', 'v0.4.2', 'v0.4.3', 'v0.5.1', 'v0.5.2', 'v0.6', 'v0.7.1', 'v0.7.2', 'v0.7.3', 'v0.8.1', 'v0.8.2', 'v0.8.3', 'v0.8.4', 'v0.8.5', 'v0.8.6', 'v0.9.1', 'v0.9.2', 'v0.9.3', 'v0.10.1', 'v0.10.2', 'v0.10.3', 'v0.11', 'v0.12.1', 'v0.12.2', 'v0.12.3', 'v0.13', 'v1.0')
# 验证路线的版本数量、重复编号与验收栏目，不表示这些版本已经实现。
if ($contents.ContainsKey('docs\roadmap.md')) {
    $roadmap = $contents['docs\roadmap.md']
    $headings = [regex]::Matches($roadmap, '(?m)^### (v\d+\.\d+(?:\.\d+)?) [^\r\n]+')
    $foundVersions = @($headings | ForEach-Object { $_.Groups[1].Value })
    foreach ($expected in $expectedVersions) {
        if ($foundVersions -notcontains $expected) { $failures.Add("路线缺少版本：$expected") }
    }
    foreach ($found in $foundVersions) {
        if ($expectedVersions -notcontains $found) { $failures.Add("路线新增版本需同步校验清单：$found") }
    }
    if ($foundVersions.Count -ne $expectedVersions.Count) {
        $failures.Add("版本数量不一致：预期$($expectedVersions.Count)，实际$($foundVersions.Count)")
    }
    if (@($foundVersions | Sort-Object -Unique).Count -ne $foundVersions.Count) {
        $failures.Add('路线存在重复版本编号')
    }
    for ($index = 0; $index -lt $headings.Count; $index++) {
        $start = $headings[$index].Index
        $end = if ($index + 1 -lt $headings.Count) { $headings[$index + 1].Index } else { $roadmap.Length }
        $section = $roadmap.Substring($start, $end - $start)
        foreach ($label in @('**本次实现：**', '**学习重点：**', '**数据与边界：**', '**验收：**')) {
            if (-not $section.Contains($label)) {
                $failures.Add("$($foundVersions[$index])缺少：$label")
            }
        }
    }
    foreach ($required in @('先搭好基础架构', '07:30—21:30', '不预建28张业务表', '完整拆分草案', 'MySQL', 'Redis', 'Docker', '账号注销', '待用户审核')) {
        if (-not $roadmap.Contains($required)) { $failures.Add("路线缺少关键范围说明：$required") }
    }
}

# 用交接页的明确状态核对源码入口，避免把历史记录误认为当前进度。
if ($contents.ContainsKey('docs\status.md')) {
    $status = $contents['docs\status.md']
    $current = [regex]::Match($status, '\*\*当前版本：\*\*\s*(v\d+\.\d+(?:\.\d+)?)')
    if (-not $current.Success -or $expectedVersions -notcontains $current.Groups[1].Value) {
        $failures.Add('当前版本没有对应的路线条目')
    }
    # 读取当前明确状态，不能把历史段落中的“尚未开始”当成今天的代码状态。
    $codeState = [regex]::Match($status, '\*\*应用代码状态：\*\*\s*([^\r\n]+)')
    if (-not $codeState.Success) {
        $failures.Add('交接页缺少明确的应用代码状态')
    } elseif ($codeState.Groups[1].Value.Trim() -eq '仅占位。') {
        foreach ($appDir in @('backend', 'client', 'admin')) {
            if (Test-Path -LiteralPath (Join-Path $workspaceDir $appDir)) {
                $failures.Add("应用不应放在根目录$appDir，应位于apps下")
            }
            $plannedAppPath = Join-Path $workspaceDir "apps\$appDir"
            if (Test-Path -LiteralPath $plannedAppPath) {
                $implementationFiles = @(Get-ChildItem -LiteralPath $plannedAppPath -Recurse -Force -File |
                    Where-Object { $_.Name -ne '.gitkeep' })
                if ($implementationFiles.Count -gt 0) {
                    $failures.Add("apps/$appDir已出现实现文件，必须核对并更新业务代码状态")
                }
            }
        }
    } else {
        foreach ($appDir in @('backend', 'client', 'admin')) {
            if (Test-Path -LiteralPath (Join-Path $workspaceDir $appDir)) {
                $failures.Add("应用不应放在根目录$appDir，应位于apps下")
            }
        }
        foreach ($sourceFile in @('apps\backend\main.py', 'apps\client\package.json', 'apps\client\src\main.js', 'apps\admin\package.json', 'apps\admin\src\main.js')) {
            if (-not (Test-Path -LiteralPath (Join-Path $workspaceDir $sourceFile) -PathType Leaf)) {
                $failures.Add("应用代码状态与最小入口不一致，缺少：$sourceFile")
            }
        }
    }
}

# 保留迁移后的阅读入口与已确认留档，不让整理目录造成链接失效。
foreach ($requiredFile in @(
    '.gitignore', 'apps\README.md',
    'tests\docs\verify-project-handoff.ps1', 'tests\docs\verify-ui-baseline.ps1',
    'tests\docs\verify-engineering-docs.ps1', 'design\ui-baseline\index.html'
)) {
    if (-not (Test-Path -LiteralPath (Join-Path $workspaceDir $requiredFile) -PathType Leaf)) {
        $failures.Add("重构后缺少文件：$requiredFile")
    }
}
# 检查旧位置没有重复副本，防止后续同时维护两份相同资料。
foreach ($oldFile in @(
    'docs\mvp.md', 'docs\prd.md', 'docs\ui-layout-baseline.md', 'docs\database-design-v1.md',
    'docs\api-contract-v1.md', 'docs\superpowers\specs\2026-09-01-system-architecture-design.md',
    'tests\verify-ui-baseline.ps1', 'tests\verify-engineering-docs.ps1'
)) {
    if (Test-Path -LiteralPath (Join-Path $workspaceDir $oldFile)) {
        $failures.Add("旧路径仍有副本，可能造成双份维护：$oldFile")
    }
}

# 汇总所有静态问题再报错；通过仅表示文档结构一致，不代表业务验收。
if ($failures.Count -gt 0) {
    $failures | ForEach-Object { Write-Error $_ -ErrorAction Continue }
    throw "项目交接静态验证失败，共$($failures.Count)项。"
}
Write-Output "项目交接静态验证通过：$($docNames.Count)份文档、$($expectedVersions.Count)个版本、$linkCount 个本地链接。仅验证文档，不代表业务代码或数据库测试通过。"
