# Build the portable folder dist\LocalChat\, pack it as dist\LocalChat.7z (dist\LocalChat.zip when
# 7-Zip is not installed), and make the one-click installer dist\LocalChat-Setup-<version>.exe.
# Models are NOT bundled; the app downloads them on first launch.
#
#   build.ps1               full build (PyInstaller + engines + archive + installer)
#   build.ps1 -PackageOnly  only refresh README.md / skills and re-create the archive and installer
#
# (ASCII only on purpose: Windows PowerShell 5.1 reads BOM-less scripts in the ANSI code page.)
param([switch]$PackageOnly)
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$py = Join-Path $root ".venv\Scripts\python.exe"
$out = Join-Path $root "dist\LocalChat"

if (-not $PackageOnly) {    # ---- build the program folder (skipped with -PackageOnly) ----

# Qt modules the app never uses - leaving them out keeps the package small.
$exclude = @("QtWebEngineCore", "QtWebEngineWidgets", "QtWebEngineQuick", "QtWebChannel", "QtWebSockets", "QtWebView",
    "QtQml", "QtQuick", "QtQuick3D", "QtQuickWidgets", "QtQuickControls2", "Qt3DCore", "Qt3DRender", "Qt3DInput",
    "Qt3DLogic", "Qt3DAnimation", "Qt3DExtras", "QtCharts", "QtDataVisualization", "QtGraphs", "QtPdf", "QtPdfWidgets",
    "QtSql", "QtTest", "QtDesigner", "QtHelp", "QtUiTools", "QtBluetooth", "QtNfc", "QtSensors", "QtSerialPort",
    "QtSerialBus", "QtPositioning", "QtLocation", "QtRemoteObjects", "QtScxml", "QtStateMachine", "QtTextToSpeech",
    "QtSpatialAudio", "QtHttpServer", "QtSvgWidgets", "QtOpenGLWidgets", "QtXml", "QtConcurrent", "QtDBus")
$pyiArgs = @("-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--windowed", "--name", "LocalChat",
    "--log-level", "WARN",
    "--distpath", (Join-Path $root "dist"), "--workpath", (Join-Path $root "build"), "--specpath", (Join-Path $root "build"),
    "--collect-all", "sherpa_onnx", "--collect-data", "pypinyin", "--exclude-module", "tkinter",
    # Claude API (optional model source): the SDK imports many of its own modules lazily; opentelemetry finds its
    # context through entry points (needs metadata). aiohttp is only for the cloud version - keep it out.
    "--hidden-import", "app.llm_api", "--collect-submodules", "anthropic", "--copy-metadata", "anthropic",
    "--copy-metadata", "opentelemetry-api", "--exclude-module", "aiohttp",
    # Music/video search (app\media.py) imports yt-dlp lazily; its own PyInstaller hook collects the extractors.
    # Without it the search falls back to reading the YouTube results page, so this only makes it more robust.
    "--hidden-import", "yt_dlp")
foreach ($m in $exclude) { $pyiArgs += @("--exclude-module", "PySide6.$m") }
$pyiArgs += (Join-Path $root "main.py")

Push-Location $root
try {
    $ErrorActionPreference = "Continue"     # PyInstaller logs to stderr; that is not a failure
    & $py @pyiArgs
    $code = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    if ($code -ne 0) { throw "PyInstaller failed with exit code $code" }
} finally { Pop-Location }

# Inference engines: only the server executables and the DLLs they load.
foreach ($name in "llama-vulkan", "llama-cpu") {
    $dst = New-Item -ItemType Directory -Force (Join-Path $out "engine\$name")
    Get-ChildItem (Join-Path $root "engine\$name") -File | Where-Object {
        $_.Name -eq "llama-server.exe" -or $_.Name -like "LICENSE*" -or
        ($_.Extension -eq ".dll" -and ($_.Name -notlike "*-impl.dll" -or $_.Name -eq "llama-server-impl.dll"))
    } | Copy-Item -Destination $dst
}
Copy-Item (Join-Path $root "engine\whisper") (Join-Path $out "engine\whisper") -Recurse -Force

# Machines without the VC++ redistributable: ship the runtime DLLs next to each engine.
$names = "msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll", "vcruntime140.dll", "vcruntime140_1.dll", "vcomp140.dll"
foreach ($engine in "llama-vulkan", "llama-cpu", "whisper") {
    foreach ($n in $names) {
        $target = Join-Path $out "engine\$engine\$n"
        if (Test-Path $target) { continue }
        $src = @((Join-Path $out "_internal\$n"), (Join-Path $env:WINDIR "System32\$n")) | Where-Object { Test-Path $_ } | Select-Object -First 1
        if ($src) { Copy-Item $src $target }
    }
}

}   # ---- end of program folder build ----

if (-not (Test-Path (Join-Path $out "LocalChat.exe"))) { throw "dist\LocalChat is missing - run build.ps1 without -PackageOnly first" }
foreach ($leftover in "models", "data") {
    if (Test-Path (Join-Path $out $leftover)) { throw "dist\LocalChat\$leftover exists - remove it so models and personal data are not packed" }
}
Remove-Item (Join-Path $out "README.txt") -ErrorAction SilentlyContinue
Copy-Item (Join-Path $root "README.md") $out

# Skills (skills\<name>\SKILL.md, tool.json, handler.py) are loaded at run time, so ship them as plain files.
$skillsOut = Join-Path $out "skills"
Remove-Item $skillsOut -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item (Join-Path $root "skills") $skillsOut -Recurse
Get-ChildItem $skillsOut -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force

# Ssun JOBS web interface (served by app\jobs\server.py from the folder next to LocalChat.exe).
$webOut = Join-Path $out "web"
Remove-Item $webOut -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item (Join-Path $root "web") $webOut -Recurse

# Root CA list (Mozilla, from certifi) used together with the Windows store by app\net.py, so HTTPS works on PCs
# where Windows has not fetched the needed root certificate yet.
$certsOut = Join-Path $out "certs"
Remove-Item $certsOut -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item (Join-Path $root "certs") $certsOut -Recurse

# Archive: 7z when 7-Zip is installed (much smaller), otherwise zip. Only the current archive is kept.
$dist = Join-Path $root "dist"
Remove-Item (Join-Path $dist "LocalChat.7z"), (Join-Path $dist "LocalChat.zip") -ErrorAction SilentlyContinue
$sevenZip = @("$env:ProgramFiles\7-Zip\7z.exe", "${env:ProgramFiles(x86)}\7-Zip\7z.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($sevenZip) {
    $archive = Join-Path $dist "LocalChat.7z"
    Push-Location $dist     # so the archive holds "LocalChat\..." at its top level
    try {
        & $sevenZip a -t7z -m0=lzma2 -mx=7 -ms=on -bso0 -bsp0 $archive "LocalChat"
        if ($LASTEXITCODE -ne 0) { throw "7-Zip failed with exit code $LASTEXITCODE" }
    } finally { Pop-Location }
} else {
    $archive = Join-Path $dist "LocalChat.zip"
    Compress-Archive -Path $out -DestinationPath $archive -CompressionLevel Optimal
}

# One-click installer: dist\LocalChat-Setup-<version>.exe (tkinter window + the program folder as an LZMA zip inside).
$inst = Join-Path $root "build\installer"
Remove-Item $inst -Recurse -Force -ErrorAction SilentlyContinue
& $py (Join-Path $root "installer\make_payload.py") $out $inst
if ($LASTEXITCODE -ne 0) { throw "make_payload.py failed with exit code $LASTEXITCODE" }
$version = (Get-Content (Join-Path $inst "meta.json") -Raw | ConvertFrom-Json).version
$setupName = "LocalChat-Setup-$version"
Remove-Item (Join-Path $dist "LocalChat-Setup-*.exe") -ErrorAction SilentlyContinue
$setupArgs = @("-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--windowed", "--name", $setupName,
    "--log-level", "WARN", "--distpath", $dist, "--workpath", (Join-Path $inst "work"), "--specpath", $inst,
    "--paths", $root, "--hidden-import", "app.installinfo",
    "--add-data", ((Join-Path $inst "payload.zip") + ";."), "--add-data", ((Join-Path $inst "meta.json") + ";."),
    (Join-Path $root "installer\setup.py"))
$ErrorActionPreference = "Continue"     # PyInstaller logs to stderr
& $py @setupArgs
$code = $LASTEXITCODE
$ErrorActionPreference = "Stop"
if ($code -ne 0) { throw "PyInstaller (installer) failed with exit code $code" }
$setup = Join-Path $dist "$setupName.exe"

$folderMB = (Get-ChildItem $out -Recurse -File | Measure-Object Length -Sum).Sum / 1MB
"BUILD OK  installer {0:N0} MB  {1}" -f ((Get-Item $setup).Length / 1MB), $setup
"          archive {0:N0} MB  folder {1:N0} MB  {2}" -f ((Get-Item $archive).Length / 1MB), $folderMB, $archive
