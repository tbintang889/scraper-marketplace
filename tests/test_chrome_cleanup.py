"""Setup browser gagal/interupsi tidak boleh meninggalkan profil terkunci."""

import unittest
from unittest.mock import MagicMock, patch

from scraper_core import launch_chrome_cdp


class ChromeCleanupTests(unittest.TestCase):
    def test_failed_or_interrupted_setup_closes_owned_browser_tree(self):
        for stage, error_type in (('connect', TimeoutError), ('navigate', TimeoutError),
                                  ('connect', KeyboardInterrupt), ('navigate', KeyboardInterrupt)):
            with self.subTest(stage=stage, error=error_type.__name__):
                playwright = MagicMock()
                browser = playwright.chromium.connect_over_cdp.return_value
                browser.contexts = [MagicMock()]
                page = browser.contexts[0].pages[0]
                if stage == 'connect':
                    playwright.chromium.connect_over_cdp.side_effect = error_type('setup interrupted')
                else:
                    page.goto.side_effect = error_type('setup interrupted')
                process = MagicMock(pid=123456789)
                with patch('scraper_core.os.path.exists', return_value=True), \
                        patch('scraper_core.Path.mkdir'), \
                        patch('scraper_core.socket.create_connection'), \
                        patch('scraper_core.time.sleep'), \
                        patch('scraper_core.subprocess.Popen', return_value=process), \
                        patch('scraper_core.subprocess.run') as taskkill:
                    with self.assertRaises(error_type):
                        launch_chrome_cdp(playwright, 'isolated-fixture-profile', 'https://example.com')
                taskkill.assert_called_once_with(
                    ['taskkill', '/PID', '123456789', '/T', '/F'], capture_output=True, timeout=10)
                if stage == 'navigate':
                    browser.close.assert_called_once()
