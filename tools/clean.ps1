param(
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$script:freed = [int64]0
$script:count = 0

function Remove-Target {
    param([string]$Path)
    if (-not (Test-Path $Path)) { return }
    $item = Get-Item $Path -Force
    if ($item.PSIsContainer) {
        $size = (Get-ChildItem $Path -Recurse -File -Force -ErrorAction SilentlyContinue |
            Measure-Object Length -Sum).Sum
    } else {
        $size = $item.Length
    }
    if ($DryRun) {
        Write-Host "[dry-run] $Path"
    } else {
        Remove-Item $Path -Recurse -Force
    }
    $script:freed += [int64]$size
    $script:count += 1
}

Get-ChildItem -Directory -Recurse -Force -Filter __pycache__ |
    Where-Object { $_.FullName -notlike '*\.venv\*' } |
    ForEach-Object { Remove-Target $_.FullName }

foreach ($name in @('.ruff_cache', '.pytest_cache')) {
    Remove-Target (Join-Path $root $name)
}

$tmp = Join-Path $root '.tmp'
if (Test-Path $tmp) {
    Get-ChildItem $tmp -Force | ForEach-Object { Remove-Target $_.FullName }
}

$mb = [math]::Round($script:freed / 1MB, 1)
Write-Host ("清理完成：{0} 项，约 {1} MB" -f $script:count, $mb)
