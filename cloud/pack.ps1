# Pack the cloud version's source into dist\localchat-cloud.tar.gz, ready to upload to a RunPod pod.
#
#   powershell -ExecutionPolicy Bypass -File cloud\pack.ps1
#
# The archive holds app/, cloud/, web/, skills/, certs/, config.py and README-cloud.md at its top level
# (extract it with:  tar --no-same-permissions -xzf localchat-cloud.tar.gz -C /workspace/localchat;
# Windows tar stores mode 666, and the flag makes root apply its umask so files end up 644).
# Models, engines, personal data, virtual environments and build output are never included.
#
# ASCII only on purpose: Windows PowerShell 5.1 reads BOM-less scripts in the ANSI code page (CP950 here).
$ErrorActionPreference = "Stop"

$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path.TrimEnd("\")
$dist = Join-Path $root "dist"
$out = Join-Path $dist "localchat-cloud.tar.gz"
$tar = Join-Path $env:SystemRoot "System32\tar.exe"     # built-in bsdtar (Windows 10 1803+)

$include = @("app", "cloud", "web", "skills", "certs", "config.py", "README-cloud.md")
# Directory names skipped at any depth, and file extensions skipped everywhere.
$skipDirs = @("__pycache__", ".venv", "venv", "models", "engine", "data", "dist", "build", "_dl", "installer",
    "tools", "tests", ".git", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".idea", ".vscode")
$skipExt = @(".pyc", ".pyo", ".log", ".part")

if (-not (Test-Path $tar)) { throw "tar.exe not found at $tar (needs Windows 10 1803 or newer)" }

# ---- collect files (relative paths with forward slashes) ----
$files = New-Object System.Collections.Generic.List[string]
foreach ($name in $include) {
    $path = Join-Path $root $name
    if (-not (Test-Path $path)) { throw "missing: $name (expected at $path)" }
    $item = Get-Item $path
    if ($item.PSIsContainer) {
        $found = Get-ChildItem $path -Recurse -File
    } else {
        $found = @($item)
    }
    foreach ($f in $found) {
        $rel = $f.FullName.Substring($root.Length + 1).Replace("\", "/")
        $parts = $rel.Split("/")
        $skip = $false
        for ($i = 0; $i -lt $parts.Length - 1; $i++) {
            if ($skipDirs -contains $parts[$i]) { $skip = $true; break }
        }
        if ($skip -or ($skipExt -contains $f.Extension.ToLower())) { continue }
        $files.Add($rel)
    }
}
if (-not ($files -contains "cloud/main.py")) {
    Write-Warning "cloud/main.py is not there yet - the pod cannot start the server without it."
}

# ---- shell scripts must have LF line endings and no BOM, or bash on Linux fails ----
$utf8 = New-Object System.Text.UTF8Encoding $false
foreach ($rel in $files) {
    if (-not $rel.EndsWith(".sh")) { continue }
    $full = Join-Path $root $rel
    $bytes = [System.IO.File]::ReadAllBytes($full)
    $hasBom = ($bytes.Length -ge 3 -and $bytes[0] -eq 0xEF -and $bytes[1] -eq 0xBB -and $bytes[2] -eq 0xBF)
    $hasCR = [Array]::IndexOf($bytes, [byte]13) -ge 0
    if ($hasBom -or $hasCR) {
        $text = $utf8.GetString($bytes)
        if ($hasBom) { $text = $text.Substring(1) }
        $text = $text.Replace("`r`n", "`n").Replace("`r", "`n")
        [System.IO.File]::WriteAllBytes($full, $utf8.GetBytes($text))
        Write-Host "fixed line endings (CRLF -> LF) in $rel"
    }
}

# ---- create the archive ----
New-Item -ItemType Directory -Force $dist | Out-Null
$list = Join-Path $env:TEMP ("localchat-pack-" + [Guid]::NewGuid().ToString("N") + ".txt")
[System.IO.File]::WriteAllText($list, (($files | Sort-Object) -join "`n") + "`n", $utf8)
$tmpOut = "$out.tmp"
Remove-Item $tmpOut -ErrorAction SilentlyContinue
Push-Location $root
try {
    # ustar: plain headers that GNU tar on Linux reads without warnings; names come from the list file
    & $tar --format ustar -czf $tmpOut -T $list
    if ($LASTEXITCODE -ne 0) { throw "tar failed with exit code $LASTEXITCODE" }
} finally {
    Pop-Location
    Remove-Item $list -ErrorAction SilentlyContinue
}
Move-Item -Force $tmpOut $out

# ---- check what went in ----
$entries = & $tar -tzf $out
if ($LASTEXITCODE -ne 0) { throw "cannot read back $out" }
$bad = @($entries | Where-Object { $_.Contains("\") -or $_.StartsWith("/") -or $_.Contains("..") })
if ($bad.Count -gt 0) { throw ("bad paths in archive: " + ($bad -join ", ")) }
if ($entries.Count -ne $files.Count) { throw "archive has $($entries.Count) entries, expected $($files.Count)" }

$kb = [Math]::Round((Get-Item $out).Length / 1KB)
Write-Host ""
Write-Host ("PACK OK  {0} files, {1} KB  {2}" -f $files.Count, $kb, $out)
Write-Host "Next: upload it to /workspace on the pod (JupyterLab), then in a terminal:"
Write-Host "  mkdir -p /workspace/localchat"
Write-Host "  tar --no-same-permissions -xzf /workspace/localchat-cloud.tar.gz -C /workspace/localchat"
Write-Host "  cd /workspace/localchat && bash cloud/setup.sh     (first time only)"
Write-Host "  bash cloud/start.sh"
