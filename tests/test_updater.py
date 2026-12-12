"""The self-updater must never install anything unverified, early, or while someone is using the window."""
import hashlib, os, sys, unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from maitre import updater

DATA = b"pretend installer bytes"
SHA = hashlib.sha256(DATA).hexdigest()


def release(version="9.9.9", age_hours=48, sha=SHA, size=None):
    return dict(version=version, url="https://example.invalid/Maitre-Setup.exe", size=len(DATA) if size is None else size, sha256=sha,
                published=datetime.now(timezone.utc) - timedelta(hours=age_hours))


class Resp:
    def __init__(self, data):
        self.data, self.status_code = data, 200

    def raise_for_status(self):
        pass

    def iter_content(self, n):
        yield self.data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


class T(unittest.TestCase):
    def test_version_compare(self):
        self.assertGreater(updater.version_tuple("v0.10.0"), updater.version_tuple("0.9.9"))
        self.assertEqual(updater.version_tuple("1.2.3-beta"), (1, 2, 3))

    def test_only_newer_releases_count(self):
        with mock.patch.object(updater, "latest_release", return_value=release("0.0.1")):
            self.assertIsNone(updater.check())
        with mock.patch.object(updater, "latest_release", return_value=release("9.9.9")):
            self.assertEqual(updater.check()["version"], "9.9.9")

    def test_network_failure_is_quiet(self):
        with mock.patch.object(updater, "latest_release", side_effect=OSError("offline")):
            self.assertIsNone(updater.check())
        self.assertEqual(updater.STATE["error"], "OSError")

    def test_waits_before_installing_a_new_release(self):
        cfg = {"updates": {"auto": True, "delay_hours": 24}}
        self.assertFalse(updater.ready(release(age_hours=2), cfg))
        self.assertTrue(updater.ready(release(age_hours=30), cfg))

    def test_download_is_verified(self):
        with mock.patch("requests.get", return_value=Resp(DATA)):
            p = updater.download(release())
            self.assertEqual(open(p, "rb").read(), DATA)
        with mock.patch("requests.get", return_value=Resp(b"tampered")):
            with self.assertRaises(ValueError):
                updater.download(release(version="9.9.8"))
        with self.assertRaises(ValueError):                       # no checksum, no install
            updater.download(release(sha=""))

    def run_once(self, window_open=False, auto=True, age=48):
        cfg = {"updates": {"auto": auto, "delay_hours": 24}}
        with mock.patch.object(updater, "latest_release", return_value=release(age_hours=age)), \
             mock.patch.object(updater, "download", return_value="x.exe") as dl, \
             mock.patch.object(updater, "apply") as ap:
            msg = updater.run_once(cfg, window_open)
        return msg, dl.called, ap.called

    def test_installs_when_ready_and_idle(self):
        msg, downloaded, applied = self.run_once()
        self.assertTrue(downloaded and applied)
        self.assertIn("Installing", msg)

    def test_the_portable_copy_is_told_but_never_installs(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            exe = Path(d, "Maitre.exe")
            exe.write_bytes(b"")
            with mock.patch.object(sys, "frozen", True, create=True), mock.patch.object(sys, "executable", str(exe)):
                self.assertFalse(updater.is_portable())
                Path(d, "portable.txt").write_text("portable")
                self.assertTrue(updater.is_portable())
                msg, downloaded, applied = self.run_once()
        self.assertFalse(downloaded or applied)
        self.assertIn("Maitre-Portable.zip", msg)

    def test_only_the_installed_app_updates_itself(self):
        self.assertFalse(updater.is_store())              # not inside an MSIX package here
        with mock.patch.object(updater, "is_packaged", return_value=True):
            self.assertTrue(updater.can_self_update())
            with mock.patch.object(updater, "is_store", return_value=True):
                self.assertFalse(updater.can_self_update())
                msg, downloaded, applied = self.run_once()
                self.assertFalse(downloaded or applied)
                self.assertIn("Microsoft Store", msg)
            with mock.patch.object(updater, "is_portable", return_value=True):
                self.assertFalse(updater.can_self_update())

    def test_never_interrupts_an_open_window(self):
        msg, downloaded, applied = self.run_once(window_open=True)
        self.assertFalse(applied)
        self.assertIn("close the window", msg)

    def test_respects_the_off_switch_and_the_delay(self):
        self.assertFalse(self.run_once(auto=False)[2])
        self.assertFalse(self.run_once(age=1)[2])

    def test_install_is_silent_and_closes_the_old_copy(self):
        cmd = updater.install_command("C:/tmp/Maitre-Setup.exe")
        self.assertIn("/VERYSILENT", cmd)
        self.assertIn("/CLOSEAPPLICATIONS", cmd)


if __name__ == "__main__":
    unittest.main()
