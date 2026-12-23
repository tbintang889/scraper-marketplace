"""Launcher source nyata; hanya browser opener dan scraper diganti fixture offline."""

from pathlib import Path
import os
import socket
import sys
import webbrowser

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import app_paths
import launcher
import web_server

app_paths.data_dir = lambda: Path(os.environ['TEST_DATA_DIR'])
app_paths.asset_dir = lambda: ROOT
web_server.build_worker_command = lambda market, random: [
    sys.executable, str(Path(__file__).with_name('worker_fixture.py')), '--run-scraper', market,
]


def open_browser(url):
    with socket.create_connection(('127.0.0.1', int(os.environ['TEST_READY_PORT'])), timeout=10) as connection:
        connection.sendall(url.encode('ascii'))
    return True


webbrowser.open = open_browser
raise SystemExit(launcher.main())
