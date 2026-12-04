"""Decide whether a Cloud build pull request must compile the test identity.

A pull request skips that compile only when every changed path is documentation
or one of the pinned beta test-package files. An empty list, an oversized
list, or any path that is not a strict allowlist match still compiles.
"""
import argparse
from pathlib import Path


MAX_CHANGED_PATHS = 10000
MAX_DIFF_BYTES = 1_000_000
MAX_PATH_LENGTH = 4096
EXACT_SKIP_PATHS = frozenset({
    'config/beta-test-package.json',
    'tools/publish_beta_test_package.py',
    'tests/test_publish_beta_test_package.py',
})


def _safe_relative(path):
    if not isinstance(path, str) or not path or len(path) > MAX_PATH_LENGTH:
        return False
    if path != path.strip() or path.startswith(('/', './')):
        return False
    if any(ord(char) < 32 or char in '\\:' for char in path):
        return False
    parts = path.split('/')
    return all(part not in ('', '.', '..') for part in parts)


def _markdown_file(path):
    name = path.rsplit('/', 1)[-1]
    return not name.startswith('.') and name.endswith('.md') and len(name) > 3


def path_may_skip_compile(path):
    """True only for a strict docs path, markdown path, or exact beta pin path."""
    if path in EXACT_SKIP_PATHS:
        return True
    if not _safe_relative(path):
        return False
    if path.startswith('docs/') and len(path) > len('docs/'):
        return True
    return _markdown_file(path)


def compile_needed(paths):
    """True unless every path is on the skip allowlist."""
    if isinstance(paths, (str, bytes)) or not isinstance(paths, (list, tuple)):
        return True
    if not paths or len(paths) > MAX_CHANGED_PATHS:
        return True
    return any(not path_may_skip_compile(path) for path in paths)


def parse_diff_paths(data):
    """Parse `git diff --name-only` text or `-z` bytes. None means abnormal."""
    if not isinstance(data, (bytes, bytearray)) or len(data) > MAX_DIFF_BYTES:
        return None
    if b'\x00' in data:
        parts = data.split(b'\x00')
        if parts and parts[-1] == b'':
            parts.pop()
    elif data == b'':
        return []
    elif not data.endswith(b'\n'):
        return None
    else:
        parts = data[:-1].split(b'\n')
    if len(parts) > MAX_CHANGED_PATHS:
        return None
    paths = []
    for part in parts:
        if not part:
            return None
        try:
            paths.append(part.decode('utf-8'))
        except UnicodeDecodeError:
            return None
    return paths


def compile_needed_from_diff(data):
    paths = parse_diff_paths(data)
    if paths is None:
        return True
    return compile_needed(paths)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--paths-file', type=Path, required=True)
    parser.add_argument('--github-output', type=Path)
    args = parser.parse_args(argv)
    try:
        needed = compile_needed_from_diff(args.paths_file.read_bytes())
    except OSError:
        needed = True
    line = 'compile_needed=' + ('true' if needed else 'false') + '\n'
    if args.github_output is not None:
        try:
            with args.github_output.open('a', encoding='utf-8', newline='\n') as output:
                output.write(line)
        except OSError:
            return 1
    print(line, end='')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
