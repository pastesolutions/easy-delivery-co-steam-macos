"""Test macOS atomic replacement with temporary placeholder bundles only."""
from pathlib import Path
import plistlib
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import update


def bundle(folder, version):
    (folder / 'Contents').mkdir(parents=True)
    metadata = {'CFBundleIdentifier': 'local.SamC.EasyDeliveryCo', 'CFBundleVersion': version}
    (folder / 'Contents/Info.plist').write_bytes(plistlib.dumps(metadata))
    return folder


class InstallTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.live = bundle(base / 'current.app', '2')
        self.new = bundle(base / 'candidate.app', '3')
        self.backup = bundle(base / 'previous.app', '1')

    def test_install_and_rollback(self):
        update.install(self.new, self.live, self.backup)
        self.assertEqual(update.installed(self.live), '3')
        self.assertEqual(update.installed(self.backup), '2')
        archived, = self.backup.parent.glob('ARM64-*/current.app')
        self.assertEqual(update.installed(archived), '1')
        update.swap(self.live, self.backup)
        self.assertEqual(update.installed(self.live), '2')
        self.assertEqual(update.installed(self.backup), '3')

    def test_failed_swap_preserves_previous(self):
        with patch.object(update, 'swap', side_effect=OSError('unavailable')):
            with self.assertRaises(OSError):
                update.install(self.new, self.live, self.backup)
        self.assertEqual(update.installed(self.live), '2')
        self.assertEqual(update.installed(self.new), '3')
        self.assertEqual(update.installed(self.backup), '1')


if __name__ == '__main__':
    unittest.main()
