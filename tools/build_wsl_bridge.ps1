$ErrorActionPreference = 'Stop'

$project = Split-Path -Parent $PSScriptRoot
$source = Join-Path $project 'native/wsl_bridge'
$build = Join-Path $source 'build'
$destination = Join-Path $project 'bin'

cmake -S $source -B $build -G 'Visual Studio 17 2022' -A x64 -DMAAWUWA_BRIDGE_TEST_WINDOW=OFF
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

cmake --build $build --config Release
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

cmake --install $build --config Release --prefix $destination
exit $LASTEXITCODE
