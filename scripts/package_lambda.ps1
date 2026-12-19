param(
    [string]$PythonVersion = "3.13",
    [string]$Platform = "manylinux2014_x86_64",
    [string]$OutputZip = "dist\fog-mode-lambda.zip"
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    $PythonExe = "python"
}

$BuildDir = Join-Path $RepoRoot "build\lambda_package"
$OutputPath = if ([System.IO.Path]::IsPathRooted($OutputZip)) {
    $OutputZip
} else {
    Join-Path $RepoRoot $OutputZip
}
$OutputParent = Split-Path -Parent $OutputPath

if (Test-Path $BuildDir) {
    Remove-Item -Path $BuildDir -Recurse -Force
}
New-Item -ItemType Directory -Path $BuildDir -Force | Out-Null
New-Item -ItemType Directory -Path $OutputParent -Force | Out-Null
if (Test-Path $OutputPath) {
    Remove-Item -Path $OutputPath -Force
}

$ReqFile = Join-Path $RepoRoot "requirements-lambda.txt"
Write-Host "Installing Lambda runtime dependencies from $ReqFile for $Platform (Python $PythonVersion)..."
& $PythonExe -m pip install `
    --requirement $ReqFile `
    --target $BuildDir `
    --platform $Platform `
    --implementation cp `
    --python-version $PythonVersion `
    --only-binary=:all: `
    --upgrade `
    --no-compile
if ($LASTEXITCODE -ne 0) {
    throw "pip install for Lambda target failed with exit code $LASTEXITCODE"
}

$IncludeDirs = @("backend", "data", "frontend")
foreach ($DirName in $IncludeDirs) {
    $SourceDir = Join-Path $RepoRoot $DirName
    if (-not (Test-Path $SourceDir)) {
        throw "Required application directory not found: $SourceDir"
    }
    $TargetDir = Join-Path $BuildDir $DirName
    Copy-Item -Path $SourceDir -Destination $TargetDir -Recurse -Force
}

# Remove any caches or compiled bytecode inside the staging directory.
Get-ChildItem -Path $BuildDir -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
Get-ChildItem -Path $BuildDir -Recurse -File -Include "*.pyc","*.pyo" | Remove-Item -Force

$BuildZipScript = Join-Path $PSScriptRoot "build_lambda_zip.py"
& $PythonExe $BuildZipScript $BuildDir $OutputPath
if ($LASTEXITCODE -ne 0) {
    throw "ZIP archive creation failed with exit code $LASTEXITCODE"
}
