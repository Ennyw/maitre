"""Maitre as a desktop app: a tray icon by the clock plus a window, with the review checker
running in the background. Closing the window hides it; Quit in the tray menu stops everything.

    maitre-app            show the window
    maitre-app --hidden   start in the tray only (used at login)
"""
import logging
import os
import sys
import threading
import time
import webbrowser

from . import config as cfgmod


NAME = "Maitre"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _already_running():
    """True if another copy owns the app mutex (Windows). Keeps one tray icon per user."""
    if os.name != "nt":
        return False
    import ctypes
    ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\MaitreDesktop")
    return ctypes.windll.kernel32.GetLastError() == 183       # ERROR_ALREADY_EXISTS


def _launch_command():
    exe = sys.executable
    if getattr(sys, "frozen", False):
        return f'"{exe}" --hidden'
    return f'"{exe.replace("python.exe", "pythonw.exe")}" -m maitre.desktop --hidden'


def autostart_enabled():
    if os.name != "nt":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, NAME)
            return True
    except OSError:
        return False


def set_autostart(on):
    if os.name != "nt":
        return
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, _launch_command())
        else:
            try:
                winreg.DeleteValue(k, NAME)
            except OSError:
                pass


def _icon_image():
    from PIL import Image
    return Image.open(cfgmod.DEFAULTS / "maitre.ico").convert("RGBA")


def _badge(n):
    """The tray icon with a red count in the corner when reviews need a person."""
    from PIL import ImageDraw, ImageFont
    img = _icon_image().resize((64, 64))
    if n <= 0:
        return img
    d = ImageDraw.Draw(img)
    d.ellipse((24, 24, 64, 64), fill=(220, 38, 38, 255), outline=(255, 255, 255, 255), width=3)
    try:
        font = ImageFont.truetype("arialbd.ttf", 26)
    except OSError:
        font = ImageFont.load_default()
    d.text((44, 45), str(n) if n < 10 else "9+", fill="white", font=font, anchor="mm")
    return img


def _window_command(url):
    if getattr(sys, "frozen", False):
        return [sys.executable, "--window", url]
    return [sys.executable.replace("python.exe", "pythonw.exe"), "-m", "maitre.desktop", "--window", url]


DARK_BAR, LIGHT_BAR = 0x242626, 0xFFFFFF        # title bar colours as 0x00BBGGRR (matches the app's greys)


def _title_bar(hwnd, dark):
    """Makes Windows draw the title bar dark or light to match the app. Quietly does nothing if unsupported."""
    import ctypes
    dwm = ctypes.windll.dwmapi
    for attr in (20, 19):                      # immersive dark mode (19 on early Windows 10 builds)
        on = ctypes.c_int(1 if dark else 0)
        if dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(on), 4) == 0:
            break
    for attr, colour in ((35, DARK_BAR if dark else LIGHT_BAR), (36, 0xEFF4F5 if dark else 0x000000)):   # Windows 11: bar and text
        c = ctypes.c_int(colour)
        dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(c), 4)


def _follow_theme(win):
    import ctypes
    last = None
    while True:
        try:
            theme = win.evaluate_js("document.documentElement.getAttribute('data-theme') || "
                                    "(matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')")
            hwnd = ctypes.windll.user32.FindWindowW(None, win.title) if not getattr(win, "native", None) else int(win.native.Handle.ToInt64())
            if theme != last and hwnd:
                _title_bar(hwnd, theme == "dark")
                last = theme
        except Exception:
            pass
        time.sleep(1)


def window_main(url):
    """Runs in its own short-lived process, so the browser engine only uses memory while the window is open."""
    import webview
    win = webview.create_window(NAME, url, width=1280, height=860, min_size=(900, 600))
    webview.start(_follow_theme, win)


def main():
    if "--window" in sys.argv:
        return window_main(sys.argv[sys.argv.index("--window") + 1])
    hidden = "--hidden" in sys.argv
    if _already_running():
        # Another copy is running; ask it to open its window.
        if not hidden:
            base = f"http://127.0.0.1:{os.environ.get('MAITRE_PORT') or 8080}"
            try:
                import urllib.request
                urllib.request.urlopen(urllib.request.Request(base + "/_show", method="POST"), timeout=3)
            except Exception:
                webbrowser.open(base)
        return

    from . import server as srv
    try:
        server, url, svc = srv.start()
    except OSError as e:
        logging.getLogger("maitre.desktop").error("Could not start: %s", e)
        webbrowser.open(f"http://127.0.0.1:{os.environ.get('MAITRE_PORT') or 8080}")
        return
    threading.Thread(target=server.serve_forever, daemon=True).start()

    import subprocess
    import pystray
    from . import updater

    win = {"p": None}

    def show(*_):
        p = win["p"]
        if p and p.poll() is None:        # already open: reopen to bring it to the front
            p.terminate()
            p.wait(5)
        win["p"] = subprocess.Popen(_window_command(url))
    srv.SHOW_HOOK = show

    def check_now(*_):
        threading.Thread(target=svc.poll, daemon=True).start()

    def toggle_autostart(icon, item):
        set_autostart(not autostart_enabled())

    def quit_app(icon, item):
        p = win["p"]
        if p and p.poll() is None:
            p.terminate()
        try:
            server.shutdown()
        except Exception:
            pass
        icon.stop()

    def status(item):
        p = svc.last_poll
        if not p:
            return "Running, first check soon"
        return "Last check failed" if not p.get("ok") else f"Running, checked {srv.ago(p['at'])}"

    def window_open():
        p = win["p"]
        return bool(p and p.poll() is None)

    def update_cycle(icon, notify_result=False):
        before = updater.STATE["status"]
        msg = updater.run_once(svc.cfg, window_open())
        if notify_result or (msg != before and msg.startswith(("Installing", "Update could not"))):
            icon.notify(msg, NAME)
        if msg.startswith("Installing"):
            # The installer is waiting for us to close. Quit now rather than make it force us after a delay.
            time.sleep(2)
            p = win["p"]
            if p and p.poll() is None:
                p.terminate()
            try:
                server.shutdown()
            except Exception:
                pass
            os._exit(0)

    def check_updates(icon, item):
        threading.Thread(target=update_cycle, args=(icon, True), daemon=True).start()

    def update_loop(icon):
        time.sleep(120)                    # let the app settle first
        while True:
            try:
                update_cycle(icon)
            except Exception as e:
                logging.getLogger("maitre.desktop").warning("Update check failed: %s", type(e).__name__)
            waiting = "when you close the window" in updater.STATE["status"]
            time.sleep(600 if waiting else 6 * 3600)

    store = updater.is_store()
    tray = pystray.Icon(NAME, _icon_image(), NAME, menu=pystray.Menu(
        pystray.MenuItem("Open Maitre", show, default=True),
        pystray.MenuItem("Check reviews now", check_now),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(status, None, enabled=False),
        pystray.MenuItem("Start with Windows", toggle_autostart, checked=lambda item: autostart_enabled(),
                         visible=not store),      # the Store copy starts at login through its package instead
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(lambda item: f"Version {updater.__version__}: {updater.STATE['status'] or 'not checked yet'}",
                         None, enabled=False),
        pystray.MenuItem("Check for updates now", check_updates, visible=not store),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit Maitre", quit_app),
    ))
    def watch(icon):
        """Keep the badge and tooltip in step with the queue, and notify when something new needs a person."""
        icon.visible = True
        seen = shown = -1
        while True:
            try:
                c = svc.db.counts()
                n = c.get("needs_human", 0) + c.get("error", 0)
                if n != shown:
                    icon.icon = _badge(n)
                    icon.title = f"{NAME}: {n} review{'s' if n != 1 else ''} need a person" if n else f"{NAME}: nothing needs you"
                    shown = n
                if n > max(seen, 0):
                    icon.notify(f"{n} review{'s' if n != 1 else ''} need{'' if n != 1 else 's'} a person. Click the tray icon to open.", NAME)
                seen = n
            except Exception as e:
                logging.getLogger("maitre.desktop").warning("Tray error: %s", e)
            time.sleep(20)

    if not hidden:
        show()
    def start_threads(icon):
        threading.Thread(target=watch, args=(icon,), daemon=True).start()
        if updater.is_packaged() and not store:
            threading.Thread(target=update_loop, args=(icon,), daemon=True).start()
    tray.run(setup=start_threads)   # blocks until Quit
    os._exit(0)


if __name__ == "__main__":
    main()
