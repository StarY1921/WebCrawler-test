# 构建 Windows 可执行文件（图形 + 命令行合并在同一个 exe）
#
# 用法：在 PowerShell 里执行
#     .\build_exe.ps1
#
# 产物：
#     WebCrawler\WebCrawler.exe    双击启动图形界面；加 --cli 走命令行
#     WebCrawler\config\...        外部配置，用户可直接编辑
#
# 说明：PyInstaller 生成的是单文件 exe，首次启动会解压到临时目录，
# 所以会比源码启动慢 1~2 秒，这是正常现象。
# 成品统一放在根目录的 WebCrawler\ 文件夹，双击就能找到；
# build\ 与 *.spec 属于中间产物，脚本结束时会自动清理。

# 注意：pip 会往 stderr 写"检查新版本失败"之类的警告，
# 如果这里用 Stop，PowerShell 5.1 会把警告当成错误直接中断。
# 所以统一用 Continue，再显式检查 $LASTEXITCODE。
param(
    # 依赖已就绪时跳过联网安装，代理或镜像不稳的环境也能直接打包
    [switch]$Starry,
    [switch]$ForceDeps
)

$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
if ($Starry) {
    # WebView2 SDK and Three.js are built outside pip, in an isolated directory.
    Get-Command npm.cmd -ErrorAction Stop | Out-Null
    & .\.venv\Scripts\python.exe -B tools\build_navigator.py
    exit $LASTEXITCODE
}

# 成品目录：根目录下显眼的 WebCrawler\，而不是藏在 dist\ 里
$outDir = "WebCrawler"

$python = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "未找到虚拟环境，正在创建 .venv ..."
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "创建虚拟环境失败，请确认已安装 Python 3.9+" }
}

# 有的环境（沙箱、安全软件、从受限环境复制来的 Python）会给 python.exe 打上
# Low 完整性标签，PyInstaller 的产物会继承这个标签。带 Low 标签的 exe 双击后
# 进程也会以 Low 运行，而 Low 进程写不进 %TEMP%，onefile 解压就会报
# "Could not create temporary directory!"。这里先把它改回普通的 Medium。
if (Get-Command icacls -ErrorAction SilentlyContinue) {
    & icacls $python /setintegritylevel Medium | Out-Null
}

# 依赖齐全时跳过联网安装：pip 在代理 / 镜像不稳的环境里可能长时间卡住，
# 已经装好的机器离线也能直接打包。想强制重装就加 -ForceDeps。
$depsReady = $false
if (-not $ForceDeps) {
    & $python -c "import requests, bs4, yaml, lxml, pymysql, websocket, PyInstaller" 2>$null
    $depsReady = ($LASTEXITCODE -eq 0)
}

if ($depsReady) {
    Write-Host "依赖已就绪，跳过联网安装（要强制重装请加 -ForceDeps）"
} else {
    Write-Host "安装运行依赖 ..."
    & $python -m pip install --quiet --upgrade pip
    & $python -m pip install --quiet -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw "安装运行依赖失败（exit $LASTEXITCODE）" }

    Write-Host "安装打包工具 PyInstaller ..."
    & $python -m pip install --quiet "pyinstaller>=6.0"
    if ($LASTEXITCODE -ne 0) { throw "安装 PyInstaller 失败（exit $LASTEXITCODE）" }
}

# 重建前先把用户数据搬到临时目录：下面 Remove-Item 会连成品目录里的
# settings.json（窗口位置、上次参数）和 data（已抓取的 CSV/JSONL）一起删掉。
$keep = Join-Path $env:TEMP ("webcrawler_keep_" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force -Path $keep | Out-Null
foreach ($item in @("settings.json", "data", ".env")) {
    if (Test-Path (Join-Path $outDir $item)) {
        Copy-Item (Join-Path $outDir $item) $keep -Recurse -Force -ErrorAction Stop
    }
}

# 清掉旧产物，避免把上一次的缓存打进去
Remove-Item -Recurse -Force build, $outDir -ErrorAction SilentlyContinue

Write-Host "打包统一入口（图形 + --cli 命令行）..."

# 解压阶段使用与 Tk 启动动画相同的首帧。主题图标可能只在本机存在。
# CI 或别人的机器上没有，就退回仓库内的图标、跳过启动画面，别让打包直接失败。
$iconPath = "assets\theme\app.ico"
if (-not (Test-Path $iconPath) -and (Test-Path "assets\app.ico")) {
    $iconPath = "assets\app.ico"
    Write-Host "  未找到主题图标，改用 assets\app.ico"
}
$splashPath = "assets\startup.png"

# 打包裁剪：运行时用不到的一律排除，主要收益有三块。
#
# 1) setuptools 是被 urllib3 的可选导入间接拖进来的：urllib3 会尝试
#    `from backports import zstd`，PyInstaller 的 pre-safe hook 把它映射到
#    setuptools 自带的 backports 副本，于是一整套 setuptools（130+ 模块）
#    和它的启动钩子都进了包。这个导入在 urllib3 里本来就在 try/except
#    ImportError 中，排除后只是不再向服务器宣告 zstd 编码，gzip / br 不受影响。
#    注意不要直接排除 backports：PyInstaller 会先给它建排除节点，再让
#    pre-safe hook 建别名，两者冲突会直接打包失败。
# 2) lxml 的钩子默认收集全部子模块；objectify / isoschematron / html.diff
#    这几个可选的扩展本项目没有用到，排除后能省下约 1.3 MB。
# 3) doctest / unittest / pydoc / pip 等只在开发或测试时出现，运行时不加载。
$excludeModules = @(
    "setuptools",
    "pkg_resources",
    "distutils",
    "_distutils_hack",
    "doctest",
    "unittest",
    "pydoc",
    "test",
    "pytest",
    "pip",
    "wheel",
    "tkinter.test",
    "lxml.objectify",
    "lxml.isoschematron",
    "lxml.cssselect",
    "lxml.html.diff",
    "lxml.html._difflib",
    "lxml.html.clean"
)

# --optimize 1 去掉 assert 语句的字节码：体积略小，也少一层开发期检查。
# 不用 2，是因为 2 会删掉所有文档字符串，依赖 __doc__ 的第三方库会悄悄退化。
$pyInstallerArgs = @(
    "--noconfirm", "--clean", "--onefile", "--console", "--hide-console", "hide-early",
    "--optimize", "1",
    "--name", "WebCrawler",
    "--distpath", $outDir,
    "--version-file", "version_gui.txt",
    "--add-data", "config;config",
    "--add-data", "examples;examples",
    "--add-data", "assets;assets",
    "launcher_gui.py"
)
foreach ($module in $excludeModules) {
    $pyInstallerArgs = @("--exclude-module", $module) + $pyInstallerArgs
}
if (Test-Path $iconPath) {
    $pyInstallerArgs = @("--icon", $iconPath) + $pyInstallerArgs
} else {
    Write-Host "  未找到任何图标，跳过 --icon"
}
if (Test-Path $splashPath) {
    $pyInstallerArgs = @("--splash", $splashPath) + $pyInstallerArgs
} else {
    Write-Host "  未找到启动画面，跳过 --splash（界面仍可正常启动）"
}
& $python -m PyInstaller @pyInstallerArgs
if ($LASTEXITCODE -ne 0) { throw "打包失败" }

# 把可编辑的配置、图标和说明放到 exe 旁边
New-Item -ItemType Directory -Force -Path "$outDir\config", "$outDir\examples", "$outDir\assets" -ErrorAction Stop | Out-Null
Copy-Item config\* "$outDir\config" -Recurse -Force -ErrorAction Stop
Copy-Item examples\* "$outDir\examples" -Recurse -Force -ErrorAction Stop
Copy-Item assets\* "$outDir\assets" -Recurse -Force -ErrorAction Stop
Copy-Item .env.example "$outDir\" -Force -ErrorAction Stop
Copy-Item README.md "$outDir\" -Force -ErrorAction Stop
Copy-Item CHANGELOG.md "$outDir\" -Force -ErrorAction Stop
Copy-Item AGENTS.md "$outDir\" -Force -ErrorAction Stop
# README 引用了 docs/ 下的截图与说明，随包带一份，避免成品里链接裂开
New-Item -ItemType Directory -Force -Path "$outDir\docs", "$outDir\docs\images", "$outDir\docs\review" -ErrorAction Stop | Out-Null
foreach ($doc in @("维护者手册.md", "架构与搜索功能说明.md", "AI能力接入说明.md", "会话交接日志.md")) {
    if (Test-Path (Join-Path "docs" $doc)) {
        Copy-Item (Join-Path "docs" $doc) "$outDir\docs\" -Force -ErrorAction Stop
    }
}
foreach ($image in @("gui.png", "guide-login.png", "bili-vars.png")) {
    if (Test-Path (Join-Path "docs\images" $image)) {
        Copy-Item (Join-Path "docs\images" $image) "$outDir\docs\images\" -Force -ErrorAction Stop
    }
}
foreach ($doc in @("配置化网页爬虫-技术说明.docx", "待解决问题清单.docx")) {
    if (Test-Path (Join-Path "docs\review" $doc)) {
        Copy-Item (Join-Path "docs\review" $doc) "$outDir\docs\review\" -Force -ErrorAction Stop
    }
}

# 再兜一次底：不管构建进程是什么级别，产物都统一成 Medium，
# 否则双击后会以 Low 运行、写不进 %TEMP%，onefile 直接报错退出。
if (Get-Command icacls -ErrorAction SilentlyContinue) {
    foreach ($exe in @("$outDir\WebCrawler.exe")) {
        if (Test-Path $exe) {
            & icacls $exe /setintegritylevel Medium | Out-Null
        }
    }
}

# 可选代码签名：配置证书后自动签 exe，避免 SmartScreen 的未知发布者提示。
# 支持三种写法：
#   $env:WEBCRAWLER_SIGN_CERT = "C:\certs\codesign.pfx"   （配合 WEBCRAWLER_SIGN_PASSWORD）
#   $env:WEBCRAWLER_SIGN_CERT = "证书指纹"                （走当前用户证书库）
#   $env:WEBCRAWLER_SIGN_CERT = "CN=发布者名称"           （按主题查找证书）
Write-Host "代码签名（可选）..."
$signCert = $env:WEBCRAWLER_SIGN_CERT
if ($signCert) {
    $signtool = $null
    $cmd = Get-Command signtool.exe -ErrorAction SilentlyContinue
    if ($cmd) { $signtool = $cmd.Source }
    if (-not $signtool) {
        $kits = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin" -Filter signtool.exe -Recurse -ErrorAction SilentlyContinue |
            Where-Object { $_.FullName -match "x64" } | Select-Object -First 1
        if ($kits) { $signtool = $kits.FullName }
    }
    if ($signtool) {
        foreach ($exe in @("$outDir\WebCrawler.exe")) {
            if (Test-Path $exe) {
                if ($signCert -match "\.pfx$") {
                    & $signtool sign /fd SHA256 /f $signCert /p $env:WEBCRAWLER_SIGN_PASSWORD /tr "http://timestamp.digicert.com" /td SHA256 $exe
                } elseif ($signCert -like "CN=*") {
                    & $signtool sign /fd SHA256 /n $signCert /tr "http://timestamp.digicert.com" /td SHA256 $exe
                } else {
                    & $signtool sign /fd SHA256 /sha1 $signCert /tr "http://timestamp.digicert.com" /td SHA256 $exe
                }
                if ($LASTEXITCODE -ne 0) { Write-Warning "签名失败：$exe" }
            }
        }
    } else {
        Write-Warning "找不到 signtool.exe，跳过签名"
    }
} else {
    Write-Host "  未配置 WEBCRAWLER_SIGN_CERT，跳过签名（个人工具可接受 SmartScreen 提示）"
}

# 可选安装包：构建机装了 Inno Setup 6 时自动编译 installer.iss。
$iscc = $null
foreach ($candidate in @(
    "${env:ProgramFiles}\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
)) {
    if (Test-Path $candidate) { $iscc = $candidate; break }
}
if ((Test-Path "installer.iss") -and $iscc) {
    Write-Host "编译安装包 ..."
    & $iscc "installer.iss"
    if ($LASTEXITCODE -ne 0) { Write-Warning "安装包编译失败" }
} else {
    Write-Host "  未安装 Inno Setup 6，跳过安装包（可手动运行 ISCC.exe installer.iss）"
}

# 把刚刚备份的设置和已抓数据放回成品目录，重建不影响用户数据
New-Item -ItemType Directory -Force -Path $outDir -ErrorAction Stop | Out-Null
foreach ($item in @("settings.json", "data", ".env")) {
    if (Test-Path (Join-Path $keep $item)) {
        Copy-Item (Join-Path $keep $item) $outDir -Recurse -Force -ErrorAction Stop
    }
}
Remove-Item -Recurse -Force $keep -ErrorAction SilentlyContinue

# 收拾构建现场：spec 与 build 都能由脚本随时重建；
# 项目源码里的 __pycache__ 也只是本机缓存，删掉保持目录干净。
Remove-Item -Force WebCrawler.spec -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force build -ErrorAction SilentlyContinue
Get-ChildItem . -Recurse -Directory -Filter __pycache__ -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -notlike '*\.venv\*' } |
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue

Write-Host ""
Write-Host "构建完成："
$builtExe = Join-Path $outDir "WebCrawler.exe"
if (Test-Path $builtExe) {
    $sizeMb = [math]::Round((Get-Item $builtExe).Length / 1MB, 2)
    Write-Host "  exe 体积            : $sizeMb MB"
}
Write-Host "  $outDir\WebCrawler.exe    双击启动图形界面"
Write-Host "  $outDir\WebCrawler.exe --cli ...   命令行（参数与 python -m crawler 一致）"
Write-Host "  点选 / JS 渲染使用系统 Edge 或 Chrome，不再附带 picker_deps"
Write-Host ""
Write-Host "提示：首次启动 WebCrawler.exe 时，如果 exe 旁没有 config\sites.yaml，"
Write-Host "      程序会自动把内置配置复制出来，之后直接编辑那份即可。"
