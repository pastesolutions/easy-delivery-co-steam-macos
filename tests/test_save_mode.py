import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from save_mode import choose, player_settings, product_field, profile_info


class SaveModeTests(unittest.TestCase):
    def test_explicit_and_unattended(self):
        with patch.object(sys.stdin, 'isatty', return_value=False):
            self.assertEqual(choose('steam', 'local'), 'steam')
            self.assertEqual(choose('local', 'steam'), 'local')
            self.assertEqual(choose(None, 'steam'), 'steam')
            with self.assertRaises(ValueError):
                choose('auto')
            with self.assertRaises(ValueError):
                choose()

    def test_menu(self):
        with patch.object(sys.stdin, 'isatty', return_value=True), patch('builtins.print'):
            with patch('builtins.input', side_effect=['3', '1', '2', '']):
                self.assertEqual(choose(), 'local')
                self.assertEqual(choose(), 'steam')
                self.assertEqual(choose(None, 'steam'), 'steam')

    def test_unity_profile(self):
        prefix=bytes(40)+b'SamC'
        record=prefix+product_field('steam')+b'unchanged'
        self.assertEqual(player_settings(record,'steam'),record)
        local=player_settings(record,'local')
        self.assertEqual(local, prefix+product_field('local')+b'unchanged')
        self.assertIn(profile_info('local').splitlines()[1],local)
        with self.assertRaises(ValueError):
            player_settings(bytes(840),'local')
