"""Cloud build compiles unless every changed path is docs or the beta pin."""
import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from cloud_build_scope import (MAX_CHANGED_PATHS, MAX_PATH_LENGTH, compile_needed,
                               compile_needed_from_diff, main, parse_diff_paths)


BETA_PIN = (
    'config/beta-test-package.json',
    'tools/publish_beta_test_package.py',
    'tests/test_publish_beta_test_package.py',
)


def run_scope(argv):
    with redirect_stdout(io.StringIO()):
        return main(argv)


class CloudBuildScopeTests(unittest.TestCase):
    def test_documentation_only_skips_compile(self):
        samples = [
            ['README.md'],
            ['docs/UPDATING.md'],
            ['docs/nested/guide.txt'],
            ['tools/README.md', 'docs/ARCHITECTURE.md', 'README.md'],
        ]
        for paths in samples:
            with self.subTest(paths=paths):
                self.assertFalse(compile_needed(paths))
                payload = ''.join(path + '\n' for path in paths).encode('utf-8')
                self.assertFalse(compile_needed_from_diff(payload))
                self.assertFalse(compile_needed_from_diff(b'\x00'.join(paths[i].encode() for i in range(len(paths))) + b'\x00'))

    def test_beta_pin_only_skips_compile(self):
        self.assertFalse(compile_needed(list(BETA_PIN)))
        for path in BETA_PIN:
            with self.subTest(path=path):
                self.assertFalse(compile_needed([path]))
        self.assertFalse(compile_needed(['docs/BETA-RELEASE.md', *BETA_PIN, 'README.md']))

    def test_docs_plus_source_compiles(self):
        self.assertTrue(compile_needed(['docs/UPDATING.md', 'tools/build-telegram.ps1']))
        self.assertTrue(compile_needed(['README.md', 'tests/test_cloud_build_scope.py']))

    def test_recipe_gitlink_workflow_and_other_inputs_compile(self):
        paths = [
            'fishgram.json',
            'Fishgram.json',
            'tdesktop',
            'tdesktop/Telegram/SourceFiles/main.cpp',
            '.github/workflows/cloud-build.yml',
            '.github/workflows/checks.yml',
            '.gitmodules',
            'tools/cloud_build_scope.py',
            'tools/dependency_cache_key.py',
            'tools/prepare-dependencies.ps1',
            'tests/test_publish_beta_attachments.py',
            'patches/example.patch',
            'config/license-sources.json',
        ]
        for path in paths:
            with self.subTest(path=path):
                self.assertTrue(compile_needed(['docs/UPDATING.md', path]))
                self.assertTrue(compile_needed([path]))

    def test_empty_abnormal_and_unreadable_input_compiles(self):
        self.assertTrue(compile_needed([]))
        self.assertTrue(compile_needed(()))
        self.assertTrue(compile_needed(None))
        self.assertTrue(compile_needed('docs/UPDATING.md'))
        self.assertTrue(compile_needed(['docs/a.md'] * (MAX_CHANGED_PATHS + 1)))
        self.assertFalse(compile_needed(['docs/a.md'] * MAX_CHANGED_PATHS))
        self.assertTrue(compile_needed(['docs/' + ('a' * MAX_PATH_LENGTH)]))
        self.assertIsNone(parse_diff_paths(b'docs/a.md'))
        self.assertTrue(compile_needed_from_diff(b'docs/a.md'))
        self.assertIsNone(parse_diff_paths(b'\x00'))
        self.assertTrue(compile_needed_from_diff(b'\x00'))
        self.assertIsNone(parse_diff_paths(b'docs/a.md\n\nREADME.md\n'))
        self.assertTrue(compile_needed_from_diff(b'docs/a.md\xff\n'))
        self.assertTrue(compile_needed_from_diff(b'x' * 1_000_001))
        self.assertIsNone(parse_diff_paths('docs/a.md\n'))
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        output = root / 'github-output.txt'
        missing = root / 'missing.txt'
        self.assertEqual(run_scope(['--paths-file', str(missing), '--github-output', str(output)]), 0)
        self.assertEqual(output.read_text(encoding='utf-8'), 'compile_needed=true\n')
        output.unlink()
        self.assertEqual(run_scope(['--paths-file', str(root), '--github-output', str(output)]), 0)
        self.assertEqual(output.read_text(encoding='utf-8'), 'compile_needed=true\n')
        blocked = root / 'blocked-output'
        blocked.mkdir()
        paths = root / 'paths.txt'
        paths.write_bytes(b'README.md\n')
        self.assertEqual(run_scope(['--paths-file', str(paths), '--github-output', str(blocked)]), 1)

    def test_cli_writes_one_decision_for_a_normal_diff(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        paths = root / 'paths.txt'
        output = root / 'github-output.txt'
        paths.write_bytes(b'docs/UPDATING.md\nREADME.md\nconfig/beta-test-package.json\n')
        self.assertEqual(run_scope(['--paths-file', str(paths), '--github-output', str(output)]), 0)
        self.assertEqual(output.read_text(encoding='utf-8'), 'compile_needed=false\n')
        paths.write_bytes(b'docs/UPDATING.md\0fishgram.json\0')
        self.assertEqual(run_scope(['--paths-file', str(paths), '--github-output', str(output)]), 0)
        self.assertEqual(output.read_text(encoding='utf-8'),
                         'compile_needed=false\ncompile_needed=true\n')

    def test_traversal_case_and_backslash_spellings_compile(self):
        rejected = [
            '../README.md',
            'docs/../fishgram.json',
            'docs/../../fishgram.json',
            'docs/foo/../../../etc/passwd',
            '/docs/README.md',
            './docs/README.md',
            'docs//README.md',
            'docs/./README.md',
            'docs/../README.md',
            r'docs\README.md',
            r'docs\UPDATING.md',
            'docs/README.md\\',
            'README.MD',
            'README.Md',
            'Docs/build.ps1',
            'DOCS/guide.txt',
            'config/Beta-test-package.json',
            'Config/beta-test-package.json',
            'tools/Publish_beta_test_package.py',
            'Tools/publish_beta_test_package.py',
            'tests/Test_publish_beta_test_package.py',
            'docs/../config/beta-test-package.json',
            ' README.md',
            'README.md ',
            'docs/README.md\r',
            '.md',
            'hidden/.md',
            'foo.md.bak',
            'C:/docs/README.md',
        ]
        for path in rejected:
            with self.subTest(path=path):
                self.assertTrue(compile_needed([path]))
                self.assertTrue(compile_needed(['docs/UPDATING.md', path]))
        self.assertFalse(compile_needed(['Docs/README.md']))
        self.assertFalse(compile_needed(['docs/README.MD']))
        self.assertTrue(compile_needed(['Docs/README.MD']))

    def test_git_diff_bytes_match_the_workflow_command(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        subprocess.run(['git', 'init', '-q'], cwd=root, check=True)
        subprocess.run(['git', 'config', 'user.email', 'scope@example.invalid'], cwd=root, check=True)
        subprocess.run(['git', 'config', 'user.name', 'Scope Test'], cwd=root, check=True)
        (root / 'README.md').write_text('base\n', encoding='utf-8')
        (root / 'fishgram.json').write_text('{}\n', encoding='utf-8')
        (root / 'src').mkdir()
        (root / 'src' / 'main.cpp').write_text('int main(){return 0;}\n', encoding='utf-8')
        subprocess.run(['git', 'add', '.'], cwd=root, check=True)
        subprocess.run(['git', 'commit', '-q', '-m', 'base'], cwd=root, check=True)
        base = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
        (root / 'docs').mkdir()
        (root / 'docs' / 'guide.md').write_text('guide\n', encoding='utf-8')
        (root / 'README.md').write_text('docs only\n', encoding='utf-8')
        subprocess.run(['git', 'add', '.'], cwd=root, check=True)
        subprocess.run(['git', 'commit', '-q', '-m', 'docs'], cwd=root, check=True)
        head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
        diff = subprocess.check_output(
            ['git', 'diff', '--name-only', '--no-renames', '-z', base, head], cwd=root)
        self.assertFalse(compile_needed_from_diff(diff))
        (root / 'fishgram.json').write_text('{"changed":true}\n', encoding='utf-8')
        subprocess.run(['git', 'add', 'fishgram.json'], cwd=root, check=True)
        subprocess.run(['git', 'commit', '-q', '-m', 'recipe'], cwd=root, check=True)
        recipe_head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
        recipe_diff = subprocess.check_output(
            ['git', 'diff', '--name-only', '--no-renames', '-z', base, recipe_head], cwd=root)
        self.assertTrue(compile_needed_from_diff(recipe_diff))
        subprocess.run(['git', 'mv', 'src/main.cpp', 'docs/main.cpp'], cwd=root, check=True)
        subprocess.run(['git', 'commit', '-q', '-m', 'rename'], cwd=root, check=True)
        renamed = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
        rename_diff = subprocess.check_output(
            ['git', 'diff', '--name-only', '--no-renames', '-z', recipe_head, renamed], cwd=root)
        self.assertIn(b'src/main.cpp', rename_diff)
        self.assertTrue(compile_needed_from_diff(rename_diff))

    def test_workflow_keeps_the_required_check_and_compiles_on_failure(self):
        text = (ROOT / '.github/workflows/cloud-build.yml').read_text(encoding='utf-8')
        trigger, jobs = text.split('jobs:\n', 1)
        self.assertNotIn('paths-ignore', text)
        self.assertNotIn('paths:', trigger)
        self.assertIn('contents: read\n', text)
        self.assertNotIn('contents: write', text)
        self.assertNotIn('pull-requests:', text)
        self.assertEqual(text.count('persist-credentials: false'), 2)
        self.assertEqual(text.count('fetch-depth: 0'), 1)
        self.assertIn('  classify:\n', jobs)
        self.assertIn('      compile_needed: ${{ steps.scope.outputs.compile_needed }}\n', jobs)
        self.assertIn('python3 tools/cloud_build_scope.py --paths-file "$diff_file" '
                      '--github-output "$GITHUB_OUTPUT"', jobs)
        self.assertIn('git diff --name-only --no-renames -z "$BASE_SHA" "$HEAD_SHA"', jobs)
        self.assertIn('echo "compile_needed=true" >>"$GITHUB_OUTPUT"', jobs)
        compile = jobs.split('  compile:\n', 1)[1]
        self.assertTrue(compile.startswith('    name: Test identity compile\n'))
        self.assertIn('    needs: classify\n', compile.split('    steps:\n', 1)[0])
        condition = (
            "github.event_name != 'pull_request' || "
            "needs.classify.outputs.compile_needed == 'true'"
        )
        self.assertIn(condition, compile)
        self.assertIn('!cancelled()', compile)
        self.assertIn("needs.classify.result != 'success'", compile)
        self.assertIn("github.event_name == 'workflow_dispatch' && "
                      "github.ref == 'refs/heads/main' && steps.pack.outputs.ready == 'true'",
                      compile)
        self.assertIn('./tools/build-telegram.ps1 -TestIdentity -Parallel 4', compile)
        self.assertIn('runs-on: windows-2022\n', compile)
        checks = (ROOT / '.github/workflows/checks.yml').read_text(encoding='utf-8')
        self.assertIn('python -m unittest discover -s tests -v', checks)


if __name__ == '__main__':
    unittest.main()
