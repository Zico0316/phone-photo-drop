import unittest
from unittest.mock import Mock, patch
import launcher

class LauncherTests(unittest.TestCase):
    @patch('launcher.subprocess.call', return_value=0)
    @patch('launcher.filedialog.askdirectory', return_value='C:/相片 資料夾')
    @patch('launcher.tk.Tk')
    def test_choose_folder(self, window, chooser, call):
        self.assertEqual(launcher.main(), 0)
        args = call.call_args.args[0]
        self.assertIn('C:/相片 資料夾', args)
        self.assertIn('--open-browser', args)
        window.return_value.destroy.assert_called_once()

    @patch('launcher.subprocess.call')
    @patch('launcher.filedialog.askdirectory', return_value='')
    @patch('launcher.tk.Tk')
    def test_cancel(self, window, chooser, call):
        self.assertEqual(launcher.main(), 0)
        call.assert_not_called()

if __name__ == '__main__':
    unittest.main()
