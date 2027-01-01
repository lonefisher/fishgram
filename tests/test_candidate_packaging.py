"""Exercise the workflow's real packager with pinned temporary Git inputs."""
import importlib.util
import json
import runpy
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

spec = importlib.util.spec_from_file_location('candidate_gate', Path(__file__).resolve().parents[1] / 'tools/release_gate.py')
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


class CandidatePackagingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='fishgram-candidate-')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        dependency = self.base / 'dependency'
        source = self.base / 'source'
        self.root = self.base / 'root'
        for directory in (dependency, source, self.root):
            directory.mkdir()
            self.git(directory, 'init', '--quiet')
            self.git(directory, 'config', 'user.name', 'FishGram fixture')
            self.git(directory, 'config', 'user.email', 'fixture@example.invalid')
        (dependency / 'dependency.txt').write_text('pinned dependency', encoding='utf-8')
        self.commit(dependency)
        (source / 'LICENSE').write_text('GPL fixture', encoding='utf-8')
        (source / 'LEGAL').write_text('OpenSSL exception fixture', encoding='utf-8')
        self.git(source, 'submodule', 'add', '--quiet', str(dependency), 'deps/example')
        self.commit(source)
        upstream = self.git(source, 'rev-parse', 'HEAD')
        (source / 'custom.txt').write_text('FishGram customization', encoding='utf-8')
        self.commit(source)
        self.recipe = {
            'product': 'FishGram', 'platform': 'windows-x64', 'upstreamVersion': '7.2.9',
            'upstreamTag': 'v7.2.9', 'upstreamCommit': upstream,
            'revision': 8, 'channel': 'stable', 'msvc': '14.44', 'windowsSdk': '10.0.26100.0',
            'qt': '5.15.19', 'autoUpdate': False, 'releaseReady': False,
            'payloadFiles': ['Telegram.exe'], 'payloadDlls': [],
        }
        (self.root / '.gitignore').write_text('build-modified/\n', encoding='utf-8')
        (self.root / 'fishgram.json').write_text(json.dumps(self.recipe), encoding='utf-8')
        self.git(self.root, 'submodule', 'add', '--quiet', str(source), 'tdesktop')
        self.git(self.root, 'submodule', 'update', '--init', '--recursive', '--quiet')
        self.git(self.root / 'tdesktop', 'config', 'user.name', 'FishGram fixture')
        self.git(self.root / 'tdesktop', 'config', 'user.email', 'fixture@example.invalid')
        self.commit(self.root)
        self.build = self.root / 'build-modified/Release'
        self.build.mkdir(parents=True)
        (self.build / 'Telegram.exe').write_bytes(b'synthetic Telegram.exe')
        (self.build / 'Updater.exe').write_bytes(b'synthetic Updater.exe')
        self.record = {
            'version': '7.2.9-r8', 'channel': 'stable', 'identity': 'product',
            'productCandidate': True, 'autoUpdate': False, 'recipeAutoUpdate': False,
            'testUpdateTrust': False, 'parentCommit': self.git(self.root, 'rev-parse', 'HEAD'),
            'sourceCommit': self.git(self.root / 'tdesktop', 'rev-parse', 'HEAD'),
            'toolchain': {'msvc': '14.44.35207', 'sdk': '10.0.26100.0', 'qt': '5.15.19'},
            'files': {name: self.entry(self.build / name) for name in self.recipe['payloadFiles']},
        }
        self.record_path = self.base / 'build-record.json'
        self.output = self.base / 'candidate'

    def git(self, directory, *args):
        return subprocess.check_output(['git', '-c', 'core.longpaths=true', '-c',
                                        'protocol.file.allow=always', '-C', str(directory), *args],
                                       text=True, stderr=subprocess.PIPE).strip()

    def commit(self, directory):
        self.git(directory, 'add', '.')
        self.git(directory, 'commit', '--quiet', '-m', 'Synthetic pinned fixture')

    def entry(self, path):
        return {'size': path.stat().st_size, 'sha256': gate.sha256_file(path)}

    def package(self):
        self.record_path.write_text(json.dumps(self.record), encoding='utf-8')
        return gate.package_candidate(self.root, self.record_path, self.output)

    def pin_baseline(self, upstream):
        self.recipe['upstreamCommit'] = upstream
        (self.root / 'fishgram.json').write_text(json.dumps(self.recipe), encoding='utf-8')
        self.commit(self.root)
        self.record['parentCommit'] = self.git(self.root, 'rev-parse', 'HEAD')

    def source_commit(self, *parents):
        source = self.root / 'tdesktop'
        args = ['commit-tree', self.git(source, 'rev-parse', 'HEAD^{tree}'),
                '-m', 'Synthetic baseline history']
        for parent in parents:
            args.extend(['-p', parent])
        return self.git(source, *args)

    def assert_rejected_by_packaging_and_signing(self, upstream, pattern):
        candidate = self.package()
        self.pin_baseline(upstream)
        candidate.update(upstreamCommit=upstream, parentCommit=self.record['parentCommit'])
        self.output = self.base / 'rejected-candidate'
        with self.subTest(gate='packaging'):
            with self.assertRaisesRegex(gate.GateError, pattern):
                self.package()
            self.assertFalse(self.output.exists())
        with self.subTest(gate='signature revalidation'):
            with self.assertRaisesRegex(gate.GateError, pattern):
                gate.check_pins(self.root, self.record['parentCommit'], candidate)

    def test_unrelated_official_baseline_rejected_in_packaging_and_signature_revalidation(self):
        # Both objects exist, but the claimed official commit has an unrelated root.
        self.assert_rejected_by_packaging_and_signing(self.source_commit(), 'ancestor')

    def test_sibling_official_baseline_rejected_in_packaging_and_signature_revalidation(self):
        self.assert_rejected_by_packaging_and_signing(
            self.source_commit(self.recipe['upstreamCommit']), 'ancestor')

    def test_descendant_official_baseline_rejected_in_packaging_and_signature_revalidation(self):
        self.assert_rejected_by_packaging_and_signing(
            self.source_commit(self.record['sourceCommit']), 'ancestor')

    def test_missing_official_commit_rejected_in_packaging_and_signature_revalidation(self):
        self.assert_rejected_by_packaging_and_signing('f' * 40, 'unavailable|unknown')

    def test_noncommit_official_object_rejected_in_packaging_and_signature_revalidation(self):
        blob = self.git(self.root / 'tdesktop', 'rev-parse', 'HEAD:LICENSE')
        self.assert_rejected_by_packaging_and_signing(blob, 'commit')

    def test_shallow_source_without_provable_ancestry_rejected_at_both_gates(self):
        candidate = self.package()
        source = self.root / 'tdesktop'
        shallow = Path(self.git(source, 'rev-parse', '--absolute-git-dir')) / 'shallow'
        shallow.write_text(self.record['sourceCommit'] + '\n', encoding='ascii')
        self.assertEqual(self.git(source, 'rev-parse', '--is-shallow-repository'), 'true')
        self.output = self.base / 'rejected-shallow-candidate'
        with self.subTest(gate='packaging'):
            with self.assertRaisesRegex(gate.GateError, 'shallow|history'):
                self.package()
            self.assertFalse(self.output.exists())
        with self.subTest(gate='signature revalidation'):
            with self.assertRaisesRegex(gate.GateError, 'shallow|history'):
                gate.check_pins(self.root, self.record['parentCommit'], candidate)

    def test_shallow_source_with_baseline_boundary_proves_ancestry_at_both_gates(self):
        source = self.root / 'tdesktop'
        shallow = Path(self.git(source, 'rev-parse', '--absolute-git-dir')) / 'shallow'
        shallow.write_text(self.recipe['upstreamCommit'] + '\n', encoding='ascii')
        self.assertEqual(self.git(source, 'rev-parse', '--is-shallow-repository'), 'true')
        candidate = self.package()
        gate.check_pins(self.root, self.record['parentCommit'], candidate)

    def test_official_commit_need_not_have_local_tag_or_branch_ref(self):
        source = self.root / 'tdesktop'
        self.assertEqual(self.git(source, 'for-each-ref', '--points-at',
                                  self.recipe['upstreamCommit']), '')
        candidate = self.package()
        gate.check_pins(self.root, self.record['parentCommit'], candidate)

    def test_signing_checks_recorded_source_instead_of_newer_checkout_head(self):
        candidate = self.package()
        newer = self.source_commit(self.record['sourceCommit'])
        self.pin_baseline(newer)
        candidate.update(upstreamCommit=newer, parentCommit=self.record['parentCommit'])
        source = self.root / 'tdesktop'
        self.git(source, 'checkout', '--quiet', '--detach', newer)
        self.commit(self.root)
        approved = self.git(self.root, 'rev-parse', 'HEAD')
        with self.assertRaisesRegex(gate.GateError, 'ancestor'):
            gate.check_pins(self.root, approved, candidate)

    def stage_nvidia(self):
        folder = self.build.parent / 'portable-nvidia'
        for name in gate.NVIDIA_FILES:
            file = folder / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(('fixture ' + name).encode())
        self.recipe['portableNvidia'] = {n: self.entry(folder / n) for n in gate.NVIDIA_FILES}
        self.pin_baseline(self.recipe['upstreamCommit'])
        return folder

    def test_portable_pins_and_notice_match_source_downloader(self):
        root = Path(__file__).resolve().parents[1]
        recipe = json.loads((root / 'fishgram.json').read_text())
        self.assertEqual(set(recipe['portableModules']), gate.MODULE_FILES)
        files = recipe['portableNvidia']
        self.assertEqual(set(files), gate.NVIDIA_FILES)
        inputs = runpy.run_path(str(root / 'tdesktop/.github/scripts/stage_nvidia_test_runtimes.py'))
        self.assertEqual({f'vfx/{name}' for name in inputs['VFX_DLLS']},
                         {name for name in files if name.startswith('vfx/') and name.endswith('.dll')})
        self.assertEqual(inputs['NR_SHA256'].lower(), files['ngx/nvngx_dlssnr.dll']['sha256'])
        notice = gate._nvidia_notice(files).decode('ascii')
        for key in ('WHEEL_URL', 'WHEEL_SHA256', 'NR_URL', 'NR_INNER', 'NR_VERSION'):
            self.assertIn(inputs[key], notice)

    def test_portable_modules_are_bound_to_the_build_record(self):
        self.recipe['portableModules'] = sorted(gate.MODULE_FILES)
        self.pin_baseline(self.recipe['upstreamCommit'])
        with self.assertRaisesRegex(gate.GateError, 'modules differ'):
            self.package()
        for name in gate.MODULE_FILES:
            file = self.build / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(name.encode())
        self.record['portableModules'] = {n: self.entry(self.build / n) for n in gate.MODULE_FILES}
        helper = self.build / 'modules/x64/TelegramWidgetHelper.exe'
        original = helper.read_bytes()
        helper.write_bytes(b'other build')
        with self.assertRaisesRegex(gate.GateError, 'recorded bytes'):
            self.package()
        helper.write_bytes(original)
        (helper.parent / 'foreign.exe').write_bytes(b'unapproved')
        self.stage_nvidia()
        manifest = self.package()
        archive = self.output / manifest['archive']['name']
        gate.verify_package(manifest, archive)
        self.assertEqual(manifest['portableModules'], self.record['portableModules'])
        with zipfile.ZipFile(archive) as z:
            self.assertNotIn('modules/x64/foreign.exe', z.namelist())
            for name in gate.MODULE_FILES:
                self.assertEqual(z.read(name), (self.build / name).read_bytes())
        self.assertEqual(gate.extract_payload(manifest, archive, self.base / 'compiled'), ['Telegram.exe'])

    def test_rehashed_archive_cannot_replace_a_runtime_or_its_notice(self):
        self.stage_nvidia()
        manifest = self.package()
        archive = self.output / manifest['archive']['name']
        with zipfile.ZipFile(archive) as z:
            files = {name: z.read(name) for name in z.namelist()}
        for changed in ('vfx/NVCVImage.dll', gate.NVIDIA_NOTICE):
            with zipfile.ZipFile(archive, 'w') as z:
                for name, data in files.items():
                    z.writestr(name, b'changed' if name == changed else data)
            manifest['archive'].update(self.entry(archive))
            with self.assertRaisesRegex(gate.GateError, 'notice|recorded bytes'):
                gate.verify_package(manifest, archive)

    def test_portable_nvidia_files_bound_separately_from_compiled_programs(self):
        stage = self.stage_nvidia()
        (stage / 'unexpected.dll').write_bytes(b'not approved')
        (stage / gate.NVIDIA_NOTICE).write_bytes(b'test-only notice')
        manifest = self.package()
        gate.check_pins(self.root, self.record['parentCommit'], manifest)
        archive = self.output / manifest['archive']['name']
        gate.verify_package(manifest, archive)
        self.assertEqual(manifest['files'], self.record['files'])
        self.assertEqual(manifest['portableNvidia'], self.recipe['portableNvidia'])
        with zipfile.ZipFile(archive) as z:
            notice = z.read(gate.NVIDIA_NOTICE).decode('ascii')
            self.assertNotIn('test-only notice', notice)
            self.assertNotIn('unexpected.dll', z.namelist())
            for name, entry in manifest['portableNvidia'].items():
                self.assertEqual(z.read(name), (stage / name).read_bytes())
                self.assertIn(entry['sha256'] + '  ' + name.replace('/', '\\'), notice)
        self.assertEqual(gate.extract_payload(manifest, archive, self.base / 'compiled'), ['Telegram.exe'])
        with self.assertRaisesRegex(gate.GateError, 'compiled payload'):
            gate.verify_package(dict(manifest, files={**manifest['files'], **manifest['portableNvidia']}), archive)
        changed = dict(manifest, portableNvidia=dict(manifest['portableNvidia']))
        changed['portableNvidia']['ngx/nvngx_dlssnr.dll'] = self.entry(self.build / 'Telegram.exe')
        with self.assertRaisesRegex(gate.GateError, 'reviewed recipe'):
            gate.validate_manifest(changed, self.recipe)
        with self.assertRaisesRegex(gate.GateError, 'notice|recorded bytes'):
            gate.verify_package(changed, archive)
        for name in ('vfx/../Telegram.exe', 'vfx/extra.dll'):
            with self.assertRaisesRegex(gate.GateError, 'exact runtime'):
                gate.verify_package(dict(manifest, portableNvidia={name: {}}), archive)

    def test_changed_runtime_and_missing_license_stop_packaging(self):
        stage = self.stage_nvidia()
        dll = stage / 'vfx/NVVideoEffects.dll'
        original = dll.read_bytes()
        dll.write_bytes(b'x' * len(original))
        with self.assertRaisesRegex(gate.GateError, 'recorded bytes'):
            self.package()
        self.assertFalse(self.output.exists())
        dll.write_bytes(original)
        (stage / 'vfx/licenses/THIRD_PARTY.md').unlink()
        with self.assertRaisesRegex(gate.GateError, 'missing'):
            self.package()
        self.assertFalse(self.output.exists())

    def test_protected_candidate_keeps_recipe_flag_and_binds_actual_zip(self):
        manifest = self.package()
        self.assertFalse(manifest['recipeAutoUpdate'])
        self.assertFalse(manifest['autoUpdate'])
        self.assertNotIn('tools', manifest)
        self.assertFalse(manifest['releaseReady'])
        for field in ('upstreamCommit', 'upstreamTag', 'upstreamVersion'):
            self.assertEqual(manifest[field], self.recipe[field])
        archive = self.output / manifest['archive']['name']
        gate.validate_manifest(manifest, self.recipe)
        gate.verify_package(manifest, archive)
        self.assertFalse((self.output / 'Packer.exe').exists())
        with zipfile.ZipFile(archive) as bundle:
            embedded = json.loads(bundle.read('build-manifest.json'))
            for field in ('upstreamCommit', 'upstreamTag', 'upstreamVersion'):
                self.assertEqual(embedded[field], self.recipe[field])
            self.assertEqual(bundle.read('Telegram.exe'), (self.build / 'Telegram.exe').read_bytes())
            self.assertNotIn('Updater.exe', bundle.namelist())
            self.assertEqual(bundle.read('LICENSE'), b'GPL fixture')
            self.assertEqual(bundle.read('LEGAL'), b'OpenSSL exception fixture')
            self.assertNotIn(b'-many', bundle.read('Start-FishGram.cmd'))
            self.assertNotIn(b'not a public release', bundle.read('README.txt'))
            self.assertIn(b'no in-app updater', bundle.read('README.txt'))
            self.assertIn(b'not Windows Authenticode', bundle.read('README.txt'))

    def test_release_debug_policy_survives_actual_zip_and_rejects_mismatch(self):
        self.recipe['releaseDebugInformation'] = 'None'
        (self.root / 'fishgram.json').write_text(json.dumps(self.recipe), encoding='utf-8')
        self.commit(self.root)
        self.record['parentCommit'] = self.git(self.root, 'rev-parse', 'HEAD')
        with self.assertRaises(gate.GateError):
            self.package()
        self.assertFalse(self.output.exists())
        self.record['toolchain']['releaseDebugInformation'] = 'None'
        manifest = self.package()
        self.assertEqual(manifest['toolchain']['releaseDebugInformation'], 'None')
        with zipfile.ZipFile(self.output / manifest['archive']['name']) as bundle:
            embedded = json.loads(bundle.read('build-manifest.json'))
            self.assertEqual(embedded['toolchain']['releaseDebugInformation'], 'None')

    def test_test_identity_or_disposable_trust_never_creates_product_output(self):
        original = dict(self.record)
        for override in ({'identity': 'test'}, {'productCandidate': False},
                         {'testUpdateTrust': True}, {'recipeAutoUpdate': True},
                         {'autoUpdate': True}):
            with self.subTest(override=override):
                self.record = dict(original, **override)
                with self.assertRaises(gate.GateError):
                    self.package()
                self.assertFalse(self.output.exists())

    def test_changed_program_is_rejected_before_output_creation(self):
        (self.build / 'Telegram.exe').write_bytes(b'changed after build')
        with self.assertRaisesRegex(gate.GateError, 'differs from recorded bytes'):
            self.package()
        self.assertFalse(self.output.exists())

    def test_build_payload_symlink_is_rejected_even_with_matching_hash(self):
        program = self.build / 'Telegram.exe'
        outside = self.base / 'outside-program'
        outside.write_bytes(program.read_bytes())
        program.unlink()
        try:
            program.symlink_to(outside)
        except OSError:
            self.skipTest('This Windows token cannot create symbolic links.')
        with self.assertRaisesRegex(gate.GateError, 'link|reparse'):
            self.package()
        self.assertFalse(self.output.exists())

    def test_linked_build_directory_is_rejected_with_regular_payload_files(self):
        outside = self.base / 'outside-build'
        self.build.rename(outside)
        try:
            self.build.symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest('This Windows token cannot create symbolic links.')
        with self.assertRaisesRegex(gate.GateError, 'link|reparse'):
            self.package()
        self.assertFalse(self.output.exists())


if __name__ == '__main__':
    unittest.main()
