"""Offline installer checks. Set CVAT_PINNED_SOURCE for the real upstream patch check."""

import hashlib
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('keyboard_install', Path(__file__).with_name('install.py'))
installer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(installer)


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='visionstudio-installer-test-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source = self.root / installer.SOURCE
        self.source.parent.mkdir(parents=True)
        self.source.write_bytes(b'already patched fixture')
        # Local fixtures exercise refusal and idempotence without redistributing upstream files.
        self.addCleanup(patch.stopall)
        patch.object(installer, 'CONTRACTS', {}).start()
        patch.object(installer, 'PATCHED', hashlib.sha256(self.source.read_bytes()).hexdigest()).start()

    def test_check_is_read_only_and_install_is_idempotent(self):
        before = self.source.read_bytes()
        installer.install(self.root, check=True)
        self.assertFalse((self.root / installer.DESTINATION).exists())
        installer.install(self.root)
        installer.install(self.root)
        self.assertEqual(self.source.read_bytes(), before)
        for name in installer.FILES:
            self.assertEqual((self.root / installer.DESTINATION / name).read_bytes(), (installer.HERE / name).read_bytes())

    def test_refuses_drift_without_mutating_files(self):
        self.source.write_text('local changes')
        with self.assertRaisesRegex(ValueError, 'modified.*workspace'):
            installer.install(self.root)
        self.assertEqual(self.source.read_text(), 'local changes')
        self.assertFalse((self.root / installer.DESTINATION).exists())

    def test_preserves_locally_modified_panel_and_rejects_symlinks(self):
        destination = self.root / installer.DESTINATION
        destination.mkdir()
        target = destination / installer.FILES[0]
        target.write_text('local panel changes')
        with self.assertRaisesRegex(ValueError, 'locally modified'):
            installer.install(self.root)
        self.assertEqual(target.read_text(), 'local panel changes')
        target.unlink()
        target.symlink_to(self.source)
        with self.assertRaisesRegex(ValueError, 'locally modified'):
            installer.install(self.root)

    def test_rejects_different_action_contract(self):
        contract = Path('actions.ts')
        (self.root / contract).write_bytes(b'different CVAT release')
        patch.object(installer, 'CONTRACTS', {contract: '0' * 64}).start()
        with self.assertRaisesRegex(ValueError, 'modified.*contract'):
            installer.install(self.root)
        self.assertFalse((self.root / installer.DESTINATION).exists())

    def test_atomic_write_preserves_original_when_publication_fails(self):
        before = self.source.read_bytes()
        with patch.object(Path, 'replace', side_effect=OSError('Read only')):
            with self.assertRaisesRegex(OSError, 'Read only'):
                installer.atomic_write(self.source, b'replacement')
        self.assertEqual(self.source.read_bytes(), before)
        self.assertEqual(list(self.source.parent.iterdir()), [self.source])

    def test_cli_reports_missing_source_without_creating_it(self):
        missing = self.root / 'missing'
        result = subprocess.run(
            [sys.executable, str(installer.HERE / 'install.py'), str(missing), '--check'],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn('Installation refused', result.stderr)
        self.assertFalse(missing.exists())


@unittest.skipUnless(os.environ.get('CVAT_PINNED_SOURCE'), 'Set CVAT_PINNED_SOURCE to a CVAT v2.82.0 source tree')
class PinnedSourceTests(unittest.TestCase):
    def test_actual_upstream_patch_and_repeated_install(self):
        with tempfile.TemporaryDirectory(prefix='visionstudio-pinned-patch-') as temporary:
            root = Path(temporary)
            source_tree = Path(os.environ['CVAT_PINNED_SOURCE'])
            for relative in [installer.SOURCE, *installer.CONTRACTS]:
                target = root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source_tree / relative, target)
            installer.install(root, check=True)
            self.assertEqual(installer.digest(root / installer.SOURCE), installer.ORIGINAL)
            installer.install(root)
            self.assertEqual(installer.digest(root / installer.SOURCE), installer.PATCHED)
            installer.install(root)
            (root / installer.SOURCE).write_text('drift after installation')
            with self.assertRaisesRegex(ValueError, 'modified.*workspace'):
                installer.install(root)


if __name__ == '__main__':
    unittest.main()
