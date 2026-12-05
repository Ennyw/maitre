# PyInstaller recipe for the Windows app. Build with:  pyinstaller packaging/maitre.spec
from PyInstaller.utils.hooks import collect_all

datas = [("../maitre/templates", "maitre/templates"), ("../maitre/defaults", "maitre/defaults")]
binaries, hidden = [], ["pystray._win32", "webview.platforms.winforms", "webview.platforms.edgechromium"]
for pkg in ("webview",):
    d, b, h = collect_all(pkg)
    datas += d; binaries += b; hidden += h

a = Analysis(["maitre_app.py"], pathex=[".."], datas=datas, binaries=binaries, hiddenimports=hidden)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Maitre", console=False,
          icon="../maitre/defaults/maitre.ico")
coll = COLLECT(exe, a.binaries, a.datas, name="Maitre")
