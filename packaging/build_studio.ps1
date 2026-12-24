# PRacing MR: build the Studio exe (Nuitka, folder), copy the OpenXR layer next to it, make the portable zip and,
# if Inno Setup is installed, the installer. Output: dist\
#   powershell -ExecutionPolicy Bypass -File packaging\build_studio.ps1 [-SkipLayer] [-Python python] [-Stage all]
# -Stage app: only the exe folder with the layer (dist\PRacingStudio); -Stage package: the zip and the installer
# from that folder. CI signs the exe and the DLL in between (release.yml, SignPath), so they go into the installer
# and the zip signed. all (default) = both.
# ASCII only (Windows PowerShell 5.1).
param(
    [switch]$SkipLayer,
    [ValidateSet("all", "app", "package")][string]$Stage = "all",
    [switch]$Console,   # console window (diagnostics: shows Python errors)
    [string]$Python = "python"
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$version = (Get-Content (Join-Path $root "VERSION") -Raw).Trim()
# 19.12: beta versions are 0.15.0-beta.1; the exe and installer metadata take numbers only (0.15.0)
$numVersion = ($version -split "-")[0]
$dist = Join-Path $root "dist"
$app = Join-Path $dist "PRacingStudio"
Write-Host "PRacing MR Studio $version"

if ($Stage -ne "package") {
# 1. the layer (C++), Release
if (-not $SkipLayer) {
    & cmake -S (Join-Path $root "layer") -B (Join-Path $root "build") -A x64
    if ($LASTEXITCODE -ne 0) { throw "cmake configure failed" }
    & cmake --build (Join-Path $root "build") --config Release --target XR_APILAYER_PRACINGLAB
    if ($LASTEXITCODE -ne 0) { throw "layer build failed" }
}
$layerSrc = Join-Path $root "build\Release"
foreach ($f in @("XR_APILAYER_PRACINGLAB.dll", "XR_APILAYER_PRACINGLAB.json")) {
    if (-not (Test-Path (Join-Path $layerSrc $f))) { throw "missing $f in $layerSrc" }
}

# 2. Studio -> exe (folder, not onefile: onefile unpacks to %TEMP% on every start)
if (Test-Path $app) { Remove-Item -Recurse -Force $app }
$nuitkaOut = Join-Path $dist "nuitka"
$exclude = @("cv2", "PIL", "matplotlib", "pandas", "IPython", "tkinter", "pytest", "sympy", "networkx",
             "scipy.io", "scipy.signal", "scipy.stats", "scipy.optimize", "scipy.integrate", "scipy.interpolate",
             "skimage.io", "skimage.feature", "skimage.segmentation", "skimage.restoration", "skimage.registration",
             "trimesh.viewer", "pracing_mr.__pycache__",
             # optional trimesh dependencies we do not use (3mf/xml, collision, json schema, network)
             "cryptography", "lxml", "shapely", "manifold3d", "vhacdx", "rtree", "jsonschema",
             "jsonschema_specifications", "referencing", "rpds", "yaml", "xxhash", "certifi", "charset_normalizer",
             "requests", "httpx", "embreex", "mapbox_earcut", "scipy.datasets", "skimage.data")
$consoleMode = if ($Console) { "force" } else { "disable" }
$excludeArgs = $exclude | ForEach-Object { "--nofollow-import-to=$_" }
# 19.12: the key that signs bug reports and usage data (report.py) goes into the exe only, never into the repo.
# CI: secret PRACING_REPORT_KEY. Without it the build works, but that Studio cannot send reports.
$keyFile = Join-Path $root "studio\pracing_mr\_build_key.py"
if ($env:PRACING_REPORT_KEY) {
    Set-Content -Encoding ascii -Path $keyFile -Value ('KEY = "' + $env:PRACING_REPORT_KEY.Trim() + '"')
} else {
    Write-Warning "PRACING_REPORT_KEY is not set: this Studio will not be able to send reports"
}
Push-Location (Join-Path $root "studio")
try {
    & $Python -m nuitka --standalone --assume-yes-for-downloads --msvc=latest `
        --enable-plugin=pyside6 --include-qt-plugins=platforms,styles,imageformats `
        --noinclude-qt-plugins=tls,networkinformation,iconengines `
        --noinclude-dlls=qt6pdf.dll --noinclude-dlls=qt6network.dll `
        --windows-console-mode=$consoleMode `
        --include-package=pracing_mr --include-package-data=pracing_mr `
        --windows-icon-from-ico=pracing_mr\assets\pracing.ico `
        --noinclude-pytest-mode=nofollow --noinclude-setuptools-mode=nofollow `
        @excludeArgs `
        --company-name="PRacingLab" --product-name="PRacing MR" --file-description="PRacing MR Studio" `
        --file-version=$numVersion --product-version=$numVersion `
        --output-dir=$nuitkaOut --output-filename=PRacingStudio.exe `
        pracing_studio.py
    if ($LASTEXITCODE -ne 0) { throw "nuitka failed" }
} finally {
    Pop-Location
    if (Test-Path $keyFile) { Remove-Item -Force $keyFile }
}
Move-Item (Join-Path $nuitkaOut "pracing_studio.dist") $app

# 3. the layer next to the exe (Studio "Inject" copies it from here)
$layerDst = Join-Path $app "layer"
New-Item -ItemType Directory -Force $layerDst | Out-Null
foreach ($f in @("XR_APILAYER_PRACINGLAB.dll", "XR_APILAYER_PRACINGLAB.json")) {
    Copy-Item (Join-Path $layerSrc $f) $layerDst
}
Copy-Item (Join-Path $root "VERSION") $app
}
if ($Stage -eq "app") { Write-Host "app folder: $app"; exit 0 }
if (-not (Test-Path (Join-Path $app "PRacingStudio.exe"))) { throw "missing $app\PRacingStudio.exe (run -Stage app first)" }

# 4. portable zip
$zip = Join-Path $dist "PRacingStudio-$version-portable.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path $app -DestinationPath $zip
$sizeMB = [math]::Round(((Get-ChildItem $app -Recurse | Measure-Object Length -Sum).Sum) / 1MB, 1)
$zipMB = [math]::Round((Get-Item $zip).Length / 1MB, 1)
Write-Host "folder: $sizeMB MB, portable zip: $zipMB MB"

# 5. installer (Inno Setup, if present)
$iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if ($iscc) {
    & $iscc "/DAppVersion=$version" "/DAppNumVersion=$numVersion" "/DSourceDir=$app" "/DOutputDir=$dist" (Join-Path $PSScriptRoot "studio.iss")
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
} else {
    Write-Host "Inno Setup not found: no installer (portable zip only)"
}

# 6. SignPath Foundation: every file we sign has the same product name and version (the installer pads with spaces)
$signed = @((Join-Path $app "PRacingStudio.exe"), (Join-Path $app "layer\XR_APILAYER_PRACINGLAB.dll"))
if ($iscc) { $signed += Join-Path $dist "PRacingStudio-$version-setup.exe" }
foreach ($f in $signed) {
    $v = (Get-Item $f).VersionInfo
    $got = "$("$($v.ProductName)".Trim()) $("$($v.ProductVersion)".Trim())"
    if ($got -ne "PRacing MR $numVersion.0") { throw "version info of ${f}: '$got', expected 'PRacing MR $numVersion.0'" }
}
