"""Exercise the Unity project setup and failure paths without installing the editor."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import runtime


class RuntimeTests(unittest.TestCase):
    def test_project_configuration(self):
        with tempfile.TemporaryDirectory() as folder:
            project = Path(folder)
            manifest = project / 'Packages/manifest.json'
            manifest.parent.mkdir()
            manifest.write_text('{"dependencies":{"com.unity.modules.physics":"1.0.0"}}')
            runtime.configure(project)
            deps = json.loads(manifest.read_text())['dependencies']
            self.assertEqual(deps['com.unity.modules.physics'], '1.0.0')
            self.assertTrue(deps[runtime.PACKAGE].endswith('#2025.162.1'))
            self.assertIn('Steamworks.SteamAPI', (project / 'Assets/SteamReference.cs').read_text())
            self.assertIn(runtime.VERSION, (project / 'Assets/Editor/BuildRuntime.cs').read_text())

    def test_reuse_validates_before_skipping_editor(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(runtime, 'ROOT', Path(folder)):
            player = Path(folder) / 'runtime/EDCRuntime.app'
            player.mkdir(parents=True)
            with patch.object(runtime, 'validate') as check, patch.object(subprocess, 'run') as command:
                runtime.generate()
                check.assert_called_once_with(player / 'Contents')
                command.assert_not_called()

    def test_failed_editor_leaves_no_player(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(runtime, 'ROOT', Path(folder)):
            with patch.dict(os.environ, EDC_UNITY=sys.executable), patch.object(
                    subprocess, 'run', side_effect=subprocess.CalledProcessError(1, 'editor')):
                with self.assertRaises(subprocess.CalledProcessError):
                    runtime.generate()
            self.assertFalse(any((Path(folder) / 'runtime').iterdir()))


if __name__ == '__main__':
    unittest.main()
