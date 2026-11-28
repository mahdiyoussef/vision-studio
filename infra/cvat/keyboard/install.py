#!/usr/bin/env python3
"""Install the VisionStudio geometry panel in an unmodified CVAT v2.82.0 source tree."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
WORKSPACE = Path('cvat-ui/src/components/annotation-page/standard-workspace')
SOURCE = WORKSPACE / 'standard-workspace.tsx'
DESTINATION = WORKSPACE / 'visionstudio-keyboard'
ORIGINAL = '1aca9082c2cc838799ab0f2efd4f388d97684db1d4605dd1677c56f45f391ba5'
PATCHED = '4d09174b25131633d5d9aa7a11f0eae3c6397b76d6539a53acc1e676b9e5730c'
CONTRACTS = {
    Path('cvat-ui/src/actions/annotation-actions.ts'): '0780bd5e3f69538fdca573a97bbc22b62ff7cc398bb2eaf09feea5f8f3bfd285',
    Path('cvat-canvas/src/typescript/canvasView.ts'): 'd92ff9c414e22305571f239993628980dff631c46092326c0e98e7db121ee17e',
}
FILES = ('keyboard-geometry.ts', 'keyboard-annotation.tsx', 'keyboard-cvat-panel.tsx')


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def atomic_write(path: Path, content: bytes) -> None:
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content)
        temporary.chmod(0o644)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def install(root: Path, check: bool = False) -> str:
    root = root.resolve(strict=True)
    source = root / SOURCE
    for relative, expected in CONTRACTS.items():
        if digest(root / relative) != expected:
            raise ValueError(f'Unsupported or modified CVAT v2.82.0 contract: {relative}')
    source_hash = digest(source)
    if source_hash not in (ORIGINAL, PATCHED):
        raise ValueError(f'Unsupported or modified CVAT v2.82.0 workspace: {SOURCE}')
    destination = root / DESTINATION
    # Do not follow an existing symlink or replace locally edited panel files.
    if source.is_symlink() or destination.is_symlink():
        raise ValueError('The workspace and panel destination must not be symbolic links.')
    for name in FILES:
        target = destination / name
        if target.is_symlink() or (target.exists() and target.read_bytes() != (HERE / name).read_bytes()):
            raise ValueError(f'Preserve and remove the locally modified panel file before installing: {target}')
    if source_hash == ORIGINAL:
        patch = HERE / 'standard-workspace.patch'
        subprocess.run(['git', 'apply', '--check', str(patch)], cwd=root, check=True, capture_output=True)
        # Produce the reviewable patched file without mutating the user's source tree yet.
        with tempfile.TemporaryDirectory(prefix='visionstudio-cvat-patch-') as temporary:
            staged = Path(temporary) / SOURCE
            staged.parent.mkdir(parents=True)
            staged.write_bytes(source.read_bytes())
            subprocess.run(['git', 'apply', str(patch)], cwd=temporary, check=True, capture_output=True)
            patched = staged.read_bytes()
        if hashlib.sha256(patched).hexdigest() != PATCHED:
            raise ValueError('The workspace patch differs from the reviewed CVAT v2.82.0 patch.')
    else:
        patched = source.read_bytes()
    if check:
        return 'CVAT v2.82.0 source checks passed. No files changed.'
    destination.mkdir(exist_ok=True)
    for name in FILES:
        atomic_write(destination / name, (HERE / name).read_bytes())
    atomic_write(source, patched)
    return 'Installed VisionStudio keyboard drawing for CVAT v2.82.0.'


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source_tree', type=Path)
    parser.add_argument('--check', action='store_true', help='Verify compatibility without changing any files')
    args = parser.parse_args()
    try:
        print(install(args.source_tree, args.check))
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'Installation refused: {error}\n')


if __name__ == '__main__':
    main()
