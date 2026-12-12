"""`Maitre.exe --self-test <report>`: proves a built copy of the app works, without touching anyone's data.

Release CI runs it on the portable zip and on the installed app. It starts the real server against a
throwaway data folder, loads the main pages, checks the window and tray libraries are bundled, writes a
short report, and exits 0 when everything worked.
"""
import os
import sys
import tempfile
import threading
import traceback
import urllib.request


def prepare():
    """Point Maitre at a scratch folder and a free port. Must run before maitre.config is imported."""
    import socket
    os.environ["MAITRE_HOME"] = tempfile.mkdtemp(prefix="maitre-selftest-")
    os.environ["MAITRE_NO_BROWSER"] = "1"
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        os.environ["MAITRE_PORT"] = str(s.getsockname()[1])


def checks():
    from . import __version__, server
    lines = [f"version {__version__}", f"frozen {bool(getattr(sys, 'frozen', False))}"]
    srv, url, _svc = server.start()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    for path in ("/", "/settings", "/diagnostics"):
        with urllib.request.urlopen(url.rstrip("/") + path, timeout=20) as r:
            body = r.read()
            if r.status != 200 or b"<html" not in body.lower():
                raise RuntimeError(f"{path} returned {r.status}")
        lines.append(f"page {path} ok")
    if os.name == "nt" or getattr(sys, "frozen", False):
        import pystray  # noqa: F401  (the tray icon)
        import webview  # noqa: F401  (the app window)
        from .desktop import _icon_image
        _icon_image()
        lines.append("tray and window libraries ok")
    srv.shutdown()
    return lines


def main(report=None):
    try:
        lines = checks() + ["OK"]
        code = 0
    except Exception:
        lines = ["FAILED", traceback.format_exc()]
        code = 1
    text = "\n".join(lines) + "\n"
    if report:
        with open(report, "w", encoding="utf-8") as f:
            f.write(text)
    elif sys.stdout:
        sys.stdout.write(text)
    return code
