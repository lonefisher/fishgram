param([string]$SourceRoot='')
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'common.ps1')
$root=Split-Path -Parent $PSScriptRoot
$recipe=Get-FishGramRecipe $root
$toolchain=Get-FishGramToolchain $recipe
if (-not $SourceRoot -and $recipe.autoUpdate -eq $false -and
    -not (Test-Path -LiteralPath (Join-Path $root 'tdesktop\Telegram\SourceFiles\core\fishgram_update_policy.h')) -and
    -not (Test-Path -LiteralPath (Join-Path $root 'tdesktop\Telegram\Tests\fishgram_update\update_policy_tests.cpp'))) {
    $null=Assert-FishGramSource $root $recipe
    Push-Location -LiteralPath (Join-Path $root 'tests')
    try {
        & $toolchain.python -B -m unittest -v test_product_packer_target.ProductBuildTargetTests
        Assert-NativeSuccess 'Check disabled client updater and release payload'
    } finally {
        Pop-Location
    }
    return
}
Enter-FishGramToolchain $recipe $toolchain
if (-not $SourceRoot) { $SourceRoot=Join-Path $root 'tdesktop' }
$out=Join-Path $root 'build-update-tests'
New-Item -ItemType Directory -Path $out -Force | Out-Null
$exe=Join-Path $out 'update-policy-tests.exe'
& cl /nologo /std:c++20 /EHsc /W4 /WX /I (Join-Path $SourceRoot 'Telegram\SourceFiles') (Join-Path $SourceRoot 'Telegram\Tests\fishgram_update\update_policy_tests.cpp') ("/Fe:$exe") ("/Fo:$out\update-policy-tests.obj")
Assert-NativeSuccess 'Compile update policy tests'
& $exe
Assert-NativeSuccess 'Run update policy tests'
Write-Output 'Production update version and payload path tests passed.'
