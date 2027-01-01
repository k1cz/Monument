# -*- coding: utf-8 -*-
import json, os, re, shutil, socket, struct, subprocess, sys, tempfile, threading, time, unittest, urllib.request, zipfile
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import app_apk                          # noqa: E402
import monument_studio as ms            # noqa: E402
import studio_launcher as sl            # noqa: E402
import updates                          # noqa: E402

# Nahrada Studia: odpovida na /api/status svou verzi a na /again skonci s kodem pro aktualizaci.
STUDIO = """
import http.server, json, os, sys
VERSION = {version!r}
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path == "/again": os._exit(75)
        if self.path == "/quit": os._exit(0)
        raw = json.dumps({{"build": VERSION, "restarted": os.environ.get("STUDIO_RESTARTED")}}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)
class S(http.server.HTTPServer):
    allow_reuse_address = True
S(("127.0.0.1", {port}), H).serve_forever()
"""


def run_git(where, *args):
    subprocess.run(["git", "-C", where, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"] + list(args), check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Repo(unittest.TestCase):
    """Docasny "GitHub" (up) a slozka Studia (here), ktera je jeho klonem."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.up, self.here = os.path.join(self.tmp, "up"), os.path.join(self.tmp, "here")
        os.mkdir(self.up)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        run_git(self.up, "init", "-b", "main")
        self.commit("one", **{"monument_studio.py": self.studio("one"), ".gitignore": "cache/\n", "notes.txt": "a\n"})
        run_git(self.tmp, "clone", self.up, self.here)
        for name, value in (("APP_DIR", self.here), ("STATE", os.path.join(self.here, "cache", "update.json")),
                            ("HEALTH_URL", "http://127.0.0.1:{}/api/status".format(self.port)), ("START_CALM", 0.5)):
            self.patch(sl, name, value)
        env = mock.patch.dict(os.environ, {sl.INSIDE: "1"})
        env.start()
        self.addCleanup(env.stop)

    def patch(self, where, name, value):
        p = mock.patch.object(where, name, value)
        p.start()
        self.addCleanup(p.stop)

    def studio(self, version):
        return STUDIO.format(version=version, port=self.port)

    def commit(self, text, **files):
        for name, body in files.items():
            path = os.path.join(self.up, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as f:
                f.write(body)
        run_git(self.up, "add", "-A")
        run_git(self.up, "commit", "-m", text)
        return subprocess.check_output(["git", "-C", self.up, "rev-parse", "HEAD"]).decode().strip()


class LauncherTest(Repo):
    def ask(self, path="/api/status"):
        with urllib.request.urlopen("http://127.0.0.1:{}{}".format(self.port, path), timeout=5) as r:
            return json.loads(r.read())

    def until(self, check, limit=30):
        end = time.time() + limit
        while time.time() < end:
            try:
                got = check()
                if got:
                    return got
            except OSError:
                pass
            time.sleep(0.05)
        self.fail("timed out")

    def launch(self):
        self.patch(sl.signal, "signal", lambda *a: None)
        self.patch(sl.sys, "argv", ["studio"])
        self.codes = []
        t = threading.Thread(target=lambda: self.codes.append(sl.run()), daemon=True)
        t.start()
        self.addCleanup(t.join, 10)
        self.addCleanup(self.poke, "/quit")
        return self.until(self.ask)

    def poke(self, path):
        try:
            self.ask(path)
        except OSError:
            pass

    def update(self, to, do="update"):
        sl.git("fetch", "origin")
        sl.store(want={"do": do, "from": sl.head(), "to": to})
        self.poke("/again")
        self.until(lambda: "want" not in sl.load())
        return sl.load()

    def test_new_version_is_taken_and_can_be_taken_back(self):
        first = sl.git("rev-parse", "HEAD")
        self.assertEqual(self.launch(), {"build": "one", "restarted": None})
        new = self.commit("two", **{"monument_studio.py": self.studio("two")})
        with open(os.path.join(self.here, "config.json"), "w") as f:
            f.write("mine")
        st = self.update(new)
        self.assertEqual((st["last"]["result"], st["bad"]), ("ok", []))
        self.assertEqual(self.ask(), {"build": "two", "restarted": "1"})
        st = self.update(first, "back")
        self.assertEqual((st["last"]["result"], st["bad"], self.ask()["build"]), ("ok", [new], "one"))
        self.assertEqual(self.update(new)["bad"], [])
        with open(os.path.join(self.here, "config.json")) as f:
            self.assertEqual(f.read(), "mine")

    def test_version_that_does_not_start_is_taken_back(self):
        first = sl.head()
        self.launch()
        for text in ("this is not python", "import time; time.sleep(60)"):
            with mock.patch.object(sl, "START_LIMIT", 3):
                bad = self.commit(text, **{"monument_studio.py": text})
                st = self.update(bad)
            self.assertEqual((st["last"]["result"], st["bad"][0], sl.head()), ("failed", bad, first))
            self.assertEqual(self.until(self.ask)["build"], "one")

    def test_local_changes_stay_and_the_old_version_runs_on(self):
        self.launch()
        with open(os.path.join(self.here, "notes.txt"), "w") as f:
            f.write("my own")
        st = self.update(self.commit("two", **{"notes.txt": "b\n", "monument_studio.py": self.studio("two")}))
        self.assertEqual(st["last"]["result"], "error")
        self.assertEqual(self.until(self.ask)["build"], "one")
        with open(os.path.join(self.here, "notes.txt")) as f:
            self.assertEqual(f.read(), "my own")

    def test_forgotten_request_is_dropped_at_start(self):
        sl.store(want={"do": "update", "from": sl.head(), "to": "0" * 40})
        self.launch()
        self.assertNotIn("want", sl.load())

    def test_ending_studio_ends_the_window(self):
        self.launch()
        self.poke("/quit")
        self.until(lambda: self.codes == [0])

    def test_launcher_steps_aside_when_studio_already_runs_under_it(self):
        self.assertFalse(sl.wanted())
        with mock.patch.dict(os.environ):
            del os.environ[sl.INSIDE]
            self.assertTrue(sl.wanted())


class UpdaterTest(Repo):
    def setUp(self):
        super().setUp()
        self.patch(ms, "CACHE_DIR", os.path.join(self.tmp, "cache"))
        self.patch(ms, "BACKUP_FILE", os.path.join(self.tmp, "backup.json"))
        for name in ("BACKUP", "COMPRESS", "FILMS"):
            self.patch(ms, name, None)
        self.patch(ms, "EXPORT_JOBS", {})
        self.patch(ms.photo_turns, "FILE", os.path.join(self.tmp, "turns.json"))
        self.patch(ms.photo_turns, "TURNER", None)
        self.patch(ms.copy_to_me, "COPIER", None)
        self.patch(ms.file_fix, "FIXER", None)
        self.patch(updates, "_app", ms)
        self.patch(ms.web_access, "_access", mock.Mock(server=None))
        self.left = threading.Event()
        self.patch(updates, "leave", self.left.set)
        self.u = updates.Updater()
        self.patch(updates, "UPDATER", self.u)
        self.u.running = sl.head()
        self.addCleanup(updates._hold.clear)
        self.addCleanup(updates.ai_search.hold, False)

    def begin(self):
        self.commit("two", **{"a.py": "2"})
        self.u.check()
        self.u.begin("update")

    def wait(self, check):
        end = time.time() + 10
        while not check():
            self.assertLess(time.time(), end)
            time.sleep(0.02)

    def test_what_is_new(self):
        run_git(self.up, "checkout", "-b", "work")
        self.commit("detail", **{"a.py": "1"})
        run_git(self.up, "checkout", "main")
        run_git(self.up, "merge", "--no-ff", "work", "-m", "Merge pull request #5 from x/work", "-m", "Nicer map\n\nmore")
        self.commit("App only", **{"android-app/x.kt": "1"})
        self.u.check()
        st = self.u.status()
        self.assertEqual(st["changes"], [{"text": "App only", "app": True}, {"text": "Nicer map", "app": False}])
        self.assertTrue(st["offer"])
        self.assertEqual(sl.head(), self.u.running)        # samotna kontrola soubory nemeni
        sl.store(bad=[self.u.known["to"]])
        self.assertFalse(self.u.offer())

    def test_change_of_the_app_alone_is_not_offered(self):
        self.commit("App only", **{"android-app/x.kt": "1"})
        self.u.check()
        self.assertEqual((self.u.status()["count"], self.u.offer()), (1, False))

    def test_version_downloaded_by_hand_is_offered_for_a_restart(self):
        self.commit("two", **{"a.py": "2"})
        run_git(self.here, "pull")
        self.u.check()
        self.assertEqual([c["text"] for c in self.u.known["changes"]], ["two"])

    def test_no_update_over_local_work(self):
        self.commit("two", **{"a.py": "2"})
        with open(os.path.join(self.here, "own.log"), "w") as f:
            f.write("x")
        self.u.check()
        self.assertIsNone(self.u.known["why"])             # soubor mimo git nevadi
        with open(os.path.join(self.here, "notes.txt"), "w") as f:
            f.write("x")
        with self.assertRaises(updates.UpdateError):
            self.u.begin("update")
        run_git(self.here, "commit", "-am", "own")
        self.assertIn("nejsou na GitHubu", updates.trouble())
        run_git(self.here, "checkout", "-b", "other")
        self.assertIn("main", updates.trouble())

    def test_offline_check_keeps_what_was_known(self):
        self.commit("two", **{"a.py": "2"})
        self.u.check()
        run_git(self.here, "remote", "set-url", "origin", os.path.join(self.tmp, "nowhere"))
        self.u.check()
        self.assertTrue(self.u.known["error"] and self.u.known["changes"])

    def test_restart_waits_for_the_photo_in_progress(self):
        turner = ms.photo_turns.turner(ms)
        turner.now = 7
        self.patch(ms.ai_search, "settled", lambda: True)
        self.assertTrue(ms.may_start(False))
        self.begin()
        self.wait(lambda: self.u.waits == ["turn"])
        self.assertFalse(ms.may_start(True))               # dalsi polozka uz nezacne
        with self.assertRaises(updates.Held), updates.working():
            pass
        self.assertFalse(self.left.wait(1))
        turner.now = None
        self.assertTrue(self.left.wait(10))
        self.wait(lambda: self.u.phase is None)
        self.assertEqual(sl.load()["want"], {"do": "update", "from": self.u.running, "to": self.u.known["to"]})

    def test_restart_waits_for_a_request_in_progress(self):
        with updates.working():
            self.begin()
            self.wait(lambda: self.u.waits == ["ask"])
            self.assertFalse(self.left.wait(1))
        self.assertTrue(self.left.wait(10))
        self.wait(lambda: self.u.phase is None)

    def test_export_is_waited_for_and_queues_run_meanwhile(self):
        self.patch(ms.ai_search, "settled", lambda: True)
        ms.EXPORT_JOBS["a"] = {"finished": False}
        self.begin()
        self.wait(lambda: self.u.waits == ["export"])
        self.assertTrue(ms.may_start(False))
        self.u.cancel()
        self.wait(lambda: self.u.phase is None)
        self.assertFalse(self.left.is_set() or updates.held())

    def test_cancelling_lets_the_queues_go_on(self):
        ms.photo_turns.turner(ms).now = 7
        self.begin()
        self.wait(updates.held)
        self.u.cancel()
        self.wait(lambda: self.u.phase is None)
        self.assertFalse(updates.held() or "want" in sl.load())

    def test_backup_goes_on_after_the_restart(self):
        b = ms.get_backup()
        b.args, b.auto_run = (True, False), False
        b.busy.acquire()
        b.pause()
        b.busy.release()
        again = ms.Backup(ms.BACKUP_FILE, None, None, None)
        again.load()
        self.assertEqual(again.wanted, (True, False))
        again.stop()
        third = ms.Backup(ms.BACKUP_FILE, None, None, None)
        third.load()
        self.assertIsNone(third.wanted)
        b.unpause()
        self.assertEqual((b.wanted, b.pausing), ((True, False), False))

    def test_plain_restart_keeps_the_version_and_the_way_back(self):
        old = self.u.running
        new = self.commit("two", **{"a.py": "2"})
        run_git(self.here, "pull")
        self.u.running = new
        last = {"do": "update", "from": old, "to": new, "result": "ok", "at": 1}
        sl.store(last=last)
        with open(os.path.join(self.here, "notes.txt"), "w") as f:
            f.write("mine\n")                   # mistni zmena restartu nevadi, aktualizaci ano
        for _ in range(2):
            self.left.clear()
            self.u.begin("restart")
            self.assertTrue(self.left.wait(10))
            self.wait(lambda: self.u.phase is None)
            want = sl.load()["want"]
            self.assertEqual(want, {"do": "restart", "from": new, "to": new})
            sl.move(want)
            sl.store(want=None, last=dict(want, result="ok", at=2))
            self.assertEqual(self.u.previous(), old)
        with open(os.path.join(self.here, "notes.txt")) as f:
            self.assertEqual(f.read(), "mine\n")

    def test_other_devices_are_remembered_for_the_check(self):
        self.patch(ms.web_access, "_access", mock.Mock(server=object()))
        self.u.begin("restart")
        self.assertTrue(self.left.wait(10))
        self.wait(lambda: self.u.phase is None)
        self.assertIs(sl.load()["want"]["web"], True)

    def test_rescue_page_and_unknown_action(self):
        self.assertIn("/api/update", updates.get("/update")[1])
        with self.assertRaises(updates.UpdateError):
            updates.post({"do": "rm"})
        with self.assertRaises(updates.UpdateError):
            updates.post({"do": "back"})                    # neni kam se vratit


def fake_apk(path, code, name="1.0", package="app.homephotos"):
    """Nejmensi APK: jen AndroidManifest.xml s jednou znackou."""
    texts = ["manifest", "package", "versionCode", "versionName", package, name]
    body, at = b"", []
    for t in texts:
        at.append(len(body))
        body += struct.pack("<H", len(t)) + t.encode("utf-16-le") + b"\0\0"
    body += b"\0" * (-len(body) % 4)
    start = 28 + 4 * len(texts)
    pool = struct.pack("<HHIIIIII", 1, 28, start + len(body), len(texts), 0, 0, start, 0) + struct.pack("<6I", *at) + body
    none = 0xffffffff
    attrs = b"".join(struct.pack("<IIIHBBI", none, k, none, 8, 0, kind, v) for k, kind, v in ((1, 3, 4), (2, 16, code), (3, 3, 5)))
    tag = struct.pack("<HHIII", 0x102, 16, 36 + len(attrs), 1, none) + struct.pack("<IIHHHHHH", none, 0, 20, 20, 3, 0, 0, 0) + attrs
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("AndroidManifest.xml", struct.pack("<HHI", 3, 8, 8 + len(pool) + len(tag)) + pool + tag)


class ApkTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = mock.patch.object(app_apk, "DIR", tmp.name)
        p.start()
        self.addCleanup(p.stop)
        self.dir = tmp.name

    def test_news_come_from_the_app_itself(self):
        source = os.path.join(os.path.dirname(app_apk.__file__), "android-app", "app")
        with open(os.path.join(source, "src", "main", "assets", "news.json"), "rb") as f:
            raw = f.read()
        with open(os.path.join(source, "build.gradle.kts"), encoding="utf-8") as f:
            code, name = re.search(r'versionCode = (\d+)\s+versionName = "([^"]+)"', f.read()).groups()
        path = os.path.join(self.dir, "a.apk")
        for news, count in ((raw, None), (b"[{]", 0), (b'[{"code": 1}]', 0), (b" " * 70000, 0)):
            fake_apk(path, 9)
            with zipfile.ZipFile(path, "a") as z:
                z.writestr(app_apk.NEWS, news)
            got = app_apk.read(path)["news"]
            if count is None:       # kazda verze ma napsane, co prinasi
                self.assertEqual((got[0]["code"], got[0]["name"]), (int(code), name))
                self.assertTrue(all(len(v["cs"]) == len(v["en"]) > 0 for v in got))
                self.assertEqual([v["code"] for v in got], sorted((v["code"] for v in got), reverse=True))
            else:
                self.assertEqual(got, [])

    def test_newest_by_the_number_inside(self):
        self.assertEqual(app_apk.newest(), (None, None))
        fake_apk(os.path.join(self.dir, "z.apk"), 9, "0.9")
        fake_apk(os.path.join(self.dir, "a.apk"), 10, "0.10")
        fake_apk(os.path.join(self.dir, "other.apk"), 99, package="com.other")
        with open(os.path.join(self.dir, "a.apk"), "rb") as f:
            raw = f.read()
        with open(os.path.join(self.dir, "half.apk"), "wb") as f:
            f.write(raw[:200])
        path, info = app_apk.newest()
        self.assertEqual((os.path.basename(path), info["code"], info["name"], info["size"]), ("a.apk", 10, "0.10", len(raw)))


if __name__ == "__main__":
    unittest.main()
