# Use the same pinned upstream inputs for the PR check and the product candidate.
# No program or runtime is taken from a previous client package or installation.
. (Join-Path $PSScriptRoot 'common.ps1')
$root = Split-Path -Parent $PSScriptRoot
$recipe = Get-FishGramRecipe $root
$source = Assert-FishGramSource $root $recipe
New-Item -ItemType Directory -Path (Join-Path $root 'build-modified') -Force | Out-Null
$stage = Join-Path $root 'build-modified/portable-nvidia'
New-Item -ItemType Directory -Path $stage -ErrorAction Stop | Out-Null
python -B (Join-Path $source '.github/scripts/stage_nvidia_test_runtimes.py') --stage $stage
Assert-NativeSuccess 'Prepare pinned NVIDIA components'

# Match files on disk to the reviewed recipe before inspecting any signature.
# The downloader's test-only notice is replaced by the product packager.
$expected = @($recipe.portableNvidia.PSObject.Properties.Name)
$files = @(Get-ChildItem -LiteralPath $stage -File -Recurse -Force)
$actual = @($files | ForEach-Object {
    [IO.Path]::GetRelativePath($stage, $_.FullName).Replace('\', '/')
})
if (Compare-Object -ReferenceObject ($expected + 'THIRD_PARTY_NVIDIA.txt') -DifferenceObject $actual -CaseSensitive) {
    throw 'Unexpected NVIDIA runtime or license inventory.'
}
foreach ($name in $expected) {
    $file = Get-Item -LiteralPath (Join-Path $stage $name)
    $pin = $recipe.portableNvidia.$name
    if (($file.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
        $file.Length -ne $pin.size -or
        (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash -ne $pin.sha256) {
        throw "NVIDIA component differs from the recipe: $name"
    }
    if ($file.Extension -ne '.dll') { continue }
    $sig = Get-AuthenticodeSignature -LiteralPath $file.FullName -ErrorAction Stop
    if ($sig.Status -ne 'Valid' -or -not $sig.SignerCertificate -or
        $sig.SignerCertificate.GetNameInfo([Security.Cryptography.X509Certificates.X509NameType]::SimpleName, $false) -ne 'NVIDIA Corporation') {
        throw "Expected a valid NVIDIA Corporation signature on $name"
    }
    if ($name -eq 'ngx/nvngx_dlssnr.dll') {
        $v = $file.VersionInfo
        $version = $v.FileMajorPart, $v.FileMinorPart, $v.FileBuildPart, $v.FilePrivatePart
        if (($version -join '.') -ne '310.8.0.0') { throw 'Unexpected DLSS NR version.' }
    }
    Write-Output "$name Authenticode Valid (NVIDIA Corporation)"
}
Write-Output "Verified $($expected.Count) pinned runtime and license files."
