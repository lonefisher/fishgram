"""The product source no longer defines an Updater target for FishGram builds."""
import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class ProductBuildTargetTests(unittest.TestCase):
    def test_source_forces_autoupdate_off_before_an_updater_target_can_be_defined(self):
        root = (ROOT / 'tdesktop/CMakeLists.txt').read_text(encoding='utf-8')
        telegram = (ROOT / 'tdesktop/Telegram/CMakeLists.txt').read_text(encoding='utf-8')
        forced = root.index('set(DESKTOP_APP_DISABLE_AUTOUPDATE ON CACHE BOOL "Disable autoupdate." FORCE)')
        self.assertNotIn('FISHGRAM_BUILD_PACKER', root)
        self.assertNotIn('FISHGRAM_BUILD_PACKER', telegram)
        updater = telegram.index('    add_executable(Updater WIN32)')
        guard = telegram.rfind('if (NOT DESKTOP_APP_DISABLE_AUTOUPDATE', 0, updater)
        self.assertGreater(guard, 0)
        self.assertLess(forced, len(root))

    def test_product_candidate_does_not_build_updater_or_an_update_package(self):
        script = (ROOT / 'tools/build-telegram.ps1').read_text(encoding='utf-8')
        candidate = script.index('if ($ProductCandidate) {')
        following = script.index('    $disabled = if ($autoUpdate)', candidate)
        block = script[candidate:following]
        self.assertNotIn('Updater', block)
        self.assertNotIn('Packer', block)
        self.assertNotIn('manifest.min.json', block)
        self.assertIn("$autoUpdate = $false", block)
        targets = script.index("$targets = @('Telegram')")
        target_block = script[targets:script.index('& $toolchain.cmake --build', targets)]
        self.assertIn('if (-not $ProductCandidate -and $autoUpdate)', target_block)
        self.assertNotIn("+= 'Packer'", target_block)

    def test_recipe_is_v760_r15_without_updater_payload(self):
        recipe = json.loads((ROOT / 'fishgram.json').read_text(encoding='utf-8-sig'))
        self.assertEqual(recipe['upstreamTag'], 'v7.6.0')
        self.assertEqual(recipe['upstreamVersion'], '7.6.0')
        self.assertEqual(recipe['upstreamCommit'], '9c7a5c6e2981217889822d18931b10a25316fadd')
        version = (ROOT / 'tdesktop/Telegram/build/version').read_text()
        fields = dict(line.split(maxsplit=1) for line in version.splitlines() if line.strip())
        self.assertEqual(recipe['upstreamVersion'], fields['AppVersionStr'])
        self.assertEqual(recipe['upstreamVersion'], fields['AppVersionOriginal'])
        self.assertIn("os.environ['QT'] = '" + recipe['qt'] + "'",
                      (ROOT / 'tdesktop/Telegram/build/qt_version.py').read_text())
        self.assertEqual(recipe['qt'], '6.12.1')
        self.assertEqual(recipe['revision'], 15)
        self.assertFalse(recipe['releaseReady'])
        self.assertFalse(recipe['autoUpdate'])
        self.assertEqual(recipe['payloadFiles'], ['Telegram.exe'])
        self.assertNotIn('Updater.exe', recipe['payloadFiles'])
        self.assertEqual(recipe['product'], 'FishGram')

    def test_portable_nvidia_staging_is_checked_on_the_pr_and_before_product_credentials(self):
        recipe = json.loads((ROOT / 'fishgram.json').read_text())
        files = recipe['portableNvidia']
        self.assertEqual(len([n for n in files if n.startswith('vfx/licenses/')]), 5)
        self.assertEqual(len([n for n in files if n.endswith('.dll')]), 6)
        self.assertIn('ngx/nvngx_dlssnr.dll', files)
        step = 'run: ./tools/stage-portable-nvidia.ps1'
        candidate = (ROOT / '.github/workflows/product-candidate.yml').read_text()
        self.assertLess(candidate.index('check-private-workspace'), candidate.index(step))
        self.assertLess(candidate.index(step), candidate.index('secrets.'))
        cloud = (ROOT / '.github/workflows/cloud-build.yml').read_text()
        self.assertLess(cloud.index(step), cloud.index('./tools/build-telegram.ps1 -TestIdentity'))
        check = (ROOT / 'tools/stage-portable-nvidia.ps1').read_text()
        self.assertIn('stage_nvidia_test_runtimes.py', check)
        self.assertLess(check.index('Get-FileHash'), check.index('Get-AuthenticodeSignature'))
        self.assertIn("Status -ne 'Valid'", check)
        self.assertIn("NVIDIA Corporation", check)
        self.assertIn("310.8.0.0", check)

    def test_build_workflows_do_not_run_update_package_signing_or_manifest_steps(self):
        cloud = (ROOT / '.github/workflows/cloud-build.yml').read_text(encoding='utf-8')
        candidate = (ROOT / '.github/workflows/product-candidate.yml').read_text(encoding='utf-8')
        self.assertNotIn('-TestUpdateSystem', cloud)
        self.assertNotIn('test-update-verify.ps1', cloud)
        self.assertNotIn('test-update-policy.ps1', cloud)
        self.assertNotIn('test-update-transaction.ps1', cloud)
        self.assertIn('./tools/build-telegram.ps1 -TestIdentity -Parallel 4', cloud)
        self.assertNotIn('verify-trust', candidate)
        self.assertNotIn('manifest.min.json', candidate)
        self.assertNotIn('Updater', candidate)
        self.assertIn('./tools/build-telegram.ps1 -ProductCandidate -Parallel 4', candidate)
