"""Aset bundle terpisah dari .env, profil, dan hasil milik pengguna."""

from pathlib import Path
import sys
import tempfile


def data_dir() -> Path:
    return Path(sys.executable if getattr(sys, 'frozen', False) else __file__).resolve().parent


def asset_dir() -> Path:
    return Path(sys._MEIPASS).resolve() if getattr(sys, 'frozen', False) else data_dir()


def ensure_writable() -> None:
    try:
        with tempfile.TemporaryFile(dir=data_dir()):
            pass
    except OSError:
        raise OSError('Folder aplikasi tidak writable. Pindahkan ke folder yang dapat ditulis, bukan Program Files.') from None
