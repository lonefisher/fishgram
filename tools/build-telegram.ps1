param([int]$Parallel = 2, [switch]$TestIdentity, [switch]$TestUpdateSystem, [switch]$ProductCandidate)
$ErrorActionPreference = 'Stop'
if ($TestUpdateSystem -and -not $TestIdentity) { throw 'Disposable update trust is only permitted with the non-releasable test identity.' }
if ($ProductCandidate -and ($TestIdentity -or $TestUpdateSystem)) { throw 'A product candidate cannot use the test identity or disposable update trust.' }
if ($ProductCandidate -and (-not $env:FISHGRAM_API_ID -or -not $env:FISHGRAM_API_HASH)) { throw 'Protected product candidates require FISHGRAM_API_ID and FISHGRAM_API_HASH from the candidate environment.' }
. (Join-Path $PSScriptRoot 'common.ps1')
. (Join-Path $PSScriptRoot 'memory-diagnostics.ps1')
$root = Split-Path -Parent $PSScriptRoot
$recipe = Get-FishGramRecipe $root
$releaseCmakeOptions = @(Get-FishGramReleaseCmakeOptions $recipe)
$toolchain = Get-FishGramToolchain $recipe
Enter-FishGramToolchain $recipe $toolchain
$linker = (Get-Command link.exe -ErrorAction Stop).Source
Invoke-FishGramMemoryDiagnostics -Python $toolchain.python -Label build-context -Linker $linker -Output (Join-Path $root 'reports/memory-context-diagnostics.json')
$source = Assert-FishGramSource $root $recipe
if ($Parallel -lt 1) { throw 'Parallel must be positive.' }
$build = Join-Path $root 'build-modified'
$private = Join-Path $root '.private'
New-Item -ItemType Directory -Path $private -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $root 'logs') -Force | Out-Null
$credential = $null
if ($TestIdentity) {
    # Upstream's public test identity: never issue a release built with this identity.
    $apiId = 611335
    $apiHash = 'd524b414d21f4d37f08684c1df41ac9c'
} elseif ($env:FISHGRAM_API_ID -and $env:FISHGRAM_API_HASH) {
    $apiId = 0
    if (-not [int]::TryParse($env:FISHGRAM_API_ID, [ref]$apiId) -or $apiId -le 0) { throw 'Invalid application identity.' }
    $apiHash = $env:FISHGRAM_API_HASH
} else {
    if ($ProductCandidate) { throw 'Protected product candidates cannot read the local DPAPI identity.' }
    $credential = Import-Clixml -LiteralPath (Join-Path $private 'fishgram-api.clixml')
    if ($credential -isnot [Management.Automation.PSCredential]) { throw 'Invalid encrypted identity.' }
    $apiId = 0
    if (-not [int]::TryParse($credential.UserName, [ref]$apiId) -or $apiId -le 0) { throw 'Invalid application identity.' }
    $apiHash = $credential.GetNetworkCredential().Password
}
if ($apiHash -notmatch '^[a-fA-F0-9]{32}$') { throw 'Invalid application identity.' }
$cache = Join-Path $private ('api-' + [guid]::NewGuid().ToString('N') + '.cmake')
try {
    $contents = 'set(TDESKTOP_API_ID "' + $apiId + '" CACHE STRING "" FORCE)' + "`n" + 'set(TDESKTOP_API_HASH "' + $apiHash + '" CACHE STRING "" FORCE)' + "`n"
    Set-Content -LiteralPath $cache -Value $contents -Encoding ascii
    if ($ProductCandidate) {
        if ($recipe.autoUpdate) { throw 'Protected product candidates cannot enable the in-app updater.' }
        $autoUpdate = $false
    } else {
        $autoUpdate = [bool]($recipe.autoUpdate -or $TestUpdateSystem)
    }
    $disabled = if ($autoUpdate) { 'OFF' } else { 'ON' }
    $trust = Join-Path $root 'config/update-trust'
    if ($TestUpdateSystem) {
        $trust = Join-Path $private ('build-test-trust-' + [guid]::NewGuid().ToString('N'))
        & $toolchain.python (Join-Path $root 'tests/create_update_trust_fixture.py') $trust
        Assert-NativeSuccess 'Generate disposable public update trust for CI compilation'
    }
    $buildPacker = 'OFF'
    & $toolchain.cmake -S $source -B $build -G 'Ninja Multi-Config' -C $cache @releaseCmakeOptions -D "DESKTOP_APP_DISABLE_AUTOUPDATE=$disabled" -D DESKTOP_APP_DISABLE_CRASH_REPORTS=ON -D "FISHGRAM_BUILD_PACKER=$buildPacker" -D "FISHGRAM_REVISION=$($recipe.revision)" -D "TDESKTOP_UPDATE_CHANNEL=$($recipe.channel)" -D "FISHGRAM_UPDATE_TRUST_DIRECTORY=$trust" -D CMAKE_CONFIGURATION_TYPES=Release *> (Join-Path $root 'logs\configure.log')
    $configureExit = $LASTEXITCODE
    if ($configureExit -ne 0 -and ($TestIdentity -or $ProductCandidate)) {
        & $toolchain.python (Join-Path $PSScriptRoot 'build_diagnostics.py') (Join-Path $root 'logs/configure.log') (Join-Path $root 'reports/configure-diagnostics.json')
    }
    $global:LASTEXITCODE = $configureExit
    Assert-NativeSuccess 'Configure; inspect private logs locally'
    $targets = @('Telegram')
    if (-not $ProductCandidate -and $autoUpdate) { $targets += 'Updater' }
    & $toolchain.cmake --build $build --config Release --target $targets --parallel $Parallel *> (Join-Path $root 'logs\build.log')
    $compileExit = $LASTEXITCODE
    $memoryLabel = if ($compileExit -ne 0) { 'build-failure' } else { 'build-complete' }
    $global:LASTEXITCODE = $compileExit
    Invoke-FishGramMemoryDiagnostics -Python $toolchain.python -Label $memoryLabel -Linker $linker -Output (Join-Path $root 'reports/memory-result-diagnostics.json')
    if ($compileExit -ne 0 -and ($TestIdentity -or $ProductCandidate)) {
        # Only codes and source basenames may leave the runner. Raw compiler
        # output and command lines can contain application identity settings.
        & $toolchain.python (Join-Path $PSScriptRoot 'build_diagnostics.py') (Join-Path $root 'logs/build.log') (Join-Path $root 'reports/build-diagnostics.json')
    }
    $global:LASTEXITCODE = $compileExit
    Assert-NativeSuccess 'Build; inspect private logs locally'
    $identity = if ($TestIdentity) { 'test' } else { 'product' }
    $record = [ordered]@{ version = (Get-FishGramVersion $recipe); channel = $recipe.channel; identity = $identity; productCandidate = [bool]$ProductCandidate; recipeAutoUpdate = [bool]$recipe.autoUpdate; parentCommit = (& git -C $root rev-parse HEAD); sourceCommit = (& git -C $source rev-parse HEAD); toolchain = @{ msvc = $toolchain.msvc; sdk = $toolchain.sdk; qt = $recipe.qt }; autoUpdate = $autoUpdate; testUpdateTrust = [bool]$TestUpdateSystem }
    # Bind packaging to bytes produced by this build, before any QA or signing.
    $record.toolchain.releaseDebugInformation = $recipe.releaseDebugInformation
    $record.files = [ordered]@{}
    foreach ($name in @($recipe.payloadFiles) + @($recipe.payloadDlls)) {
        $file = Join-Path (Join-Path $build 'Release') $name
        if (Test-Path -LiteralPath $file -PathType Leaf) {
            $record.files[$name] = @{ size = (Get-Item -LiteralPath $file).Length; sha256 = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant() }
        }
    }
    if ($ProductCandidate) {
        foreach ($name in @($recipe.payloadFiles) + @($recipe.payloadDlls)) {
            if ($name -eq 'Updater.exe') { throw 'Updater.exe is not part of the FishGram package.' }
            if (-not $record.files.Contains($name)) { throw ('Build output is missing ' + $name) }
        }
    }
    if (-not $record.files.Contains('Telegram.exe')) { throw 'Build output is missing the client.' }
    $client = [Diagnostics.FileVersionInfo]::GetVersionInfo((Join-Path $build 'Release/Telegram.exe'))
    if ($client.FileVersion -cne $record.version -or $client.ProductVersion -cne $record.version) {
        throw 'The compiled client version differs from the reviewed recipe.'
    }
    # Keep the widget helper paired with its client and ANGLE with the pinned
    # toolkit. Do not recursively copy the build's modules directory.
    $record.portableModules = [ordered]@{}
    foreach ($name in $recipe.portableModules) {
        $file = Get-Item -LiteralPath (Join-Path $build "Release/$name") -ErrorAction Stop
        $hash = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($name -eq 'modules/x64/d3d/d3dcompiler_47.dll') {
            $pinned = Join-Path $source "cmake/win_directx_helper/$name"
            if ($hash -ne (Get-FileHash -LiteralPath $pinned -Algorithm SHA256).Hash) {
                throw 'The ANGLE compiler differs from the pinned toolkit.'
            }
        }
        $record.portableModules[$name] = @{ size = $file.Length; sha256 = $hash }
    }
    $record | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $build 'build-record.json') -Encoding utf8
    Write-Output ('Built internal candidate ' + $record.version + ' (' + $identity + ' identity).')
} finally {
    $apiHash = $null; $contents = $null; $credential = $null
    if (Test-Path -LiteralPath $cache) { Remove-Item -LiteralPath $cache }
}
