import collections
import contextlib
import io
import json
import os
import pathlib
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

import av_scan


class AntivirusTest(unittest.TestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(unittest.mock.patch.dict(os.environ, HOME=home))
        self.home = pathlib.Path(home)

    def scan(self, *args, installed=("clamscan", "drweb-ctl"), codes=(0, 0)):
        folder = self.home / "files"
        folder.mkdir(exist_ok=True)
        (folder / "test").touch()
        with (
            contextlib.chdir(folder),
            unittest.mock.patch("sys.argv", ["av-scan", "--no-log", *args]),
            unittest.mock.patch("shutil.which", side_effect=installed.__contains__),
            unittest.mock.patch("av_scan.run", side_effect=codes) as run,
        ):
            status = av_scan.main()
            return status, [call.args[0] for call in run.call_args_list]

    def test_auto_offline(self):
        status, commands = self.scan(".")
        self.assertEqual(status, 0)
        self.assertEqual(commands, [
            ["clamscan", "--file-list=/dev/stdin"],
            ["drweb-ctl", "scan", "--Stdin0"],
        ])

    def test_quick_clamav_only(self):
        status, commands = self.scan(".", "--profile", "quick", installed=["clamscan"], codes=[1])
        self.assertEqual(status, 1)
        self.assertEqual(len(commands), 1)
        self.assertIn("--scan-archive=no", commands[0])

    def test_updates(self):
        status, commands = self.scan(".", "--update", "--profile", "full", codes=[0, 0, 0, 0])
        self.assertEqual(status, 0)
        self.assertEqual(commands[0], ["freshclam"])
        self.assertIn("--alert-exceeds-max=yes", commands[1])
        self.assertEqual(commands[2], ["drweb-ctl", "update"])
        self.assertEqual(commands[3][-1], "16")

    def test_failed_update_skips_only_one_engine(self):
        status, commands = self.scan(".", "--update", codes=[1, 0, 0])
        self.assertEqual(status, 2)
        self.assertEqual([cmd[0] for cmd in commands], ["freshclam", "drweb-ctl", "drweb-ctl"])

    def test_both_required(self):
        with self.assertRaises(SystemExit):
            self.scan(".", "--engine", "both", installed=["clamscan"], codes=[])

    def test_no_empty_path(self):
        with self.assertRaises(SystemExit):
            self.scan("", codes=[])

    def test_drweb_only(self):
        status, commands = self.scan(".", "--engine", "drweb", codes=[3])
        self.assertEqual(status, 3)
        self.assertEqual(commands[0][0], "drweb-ctl")

    def test_log_and_terminal(self):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory)
            scanner = path / "clamscan"
            scanner.write_text("#!/bin/sh\necho stdout-test\necho stderr-test >&2\nexit 1\n")
            scanner.chmod(0o700)
            for flags in ([], ["--no-log"]):
                result = subprocess.run(
                    [sys.executable, av_scan.__file__, directory, *flags],
                    env={"HOME": str(self.home), "PATH": directory}, capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 1)
                self.assertIn("clamav: scan, exit code 1", result.stdout)
                self.assertIn("stdout-test", result.stdout)
                self.assertIn("stderr-test", result.stdout + result.stderr)
                self.assertIn("No standard summary received", result.stdout)
                if flags:
                    self.assertNotIn("/tmp/av-scan-", result.stdout)
                    continue
                log = pathlib.Path(result.stdout.split("clamav: ", 1)[1].splitlines()[0])
                self.addCleanup(log.unlink)
                self.assertEqual(log.stat().st_mode & 0o777, 0o600)
                self.assertIn("stdout-test\nstderr-test", log.read_text())
                self.assertIn("Exit code: 1", log.read_text())

    def test_drweb_depth(self):
        for profile, depth in (("quick", "1"), ("full", "16")):
            _, commands = self.scan(".", "--engine", "drweb", "--profile", profile)
            self.assertEqual(commands, [[
                "drweb-ctl", "scan", "--Stdin0",
                "--ArchiveMaxLevel", depth, "--MailMaxLevel", depth,
                "--ContainerMaxLevel", depth, "--PackerMaxLevel", depth,
            ]])

    def test_boot(self):
        _, commands = self.scan("--boot", "ALL", "--update")
        self.assertEqual(commands, [
            ["drweb-ctl", "update"],
            ["drweb-ctl", "bootscan", "ALL", "--Cure", "No"],
        ])
        with unittest.mock.patch.object(pathlib.Path, "is_block_device", return_value=True):
            _, commands = self.scan("--boot", "/dev/sda1")
            self.assertEqual(commands, [["drweb-ctl", "bootscan", "/dev/sda1", "--Cure", "No"]])

    def test_invalid_boot_requests(self):
        for args in (("/dev/null",), ("ALL", "--engine", "both"),
                     ("ALL", "--engine", "clamav"), ("ALL", "--profile", "quick")):
            with self.assertRaises(SystemExit):
                self.scan("--boot", *args, codes=[])
        with self.assertRaises(SystemExit):
            self.scan("--boot", "ALL", installed=["clamscan"], codes=[])

    def test_cure_drweb_only(self):
        with unittest.mock.patch("av_scan.writable_ntfs", return_value=True):
            _, commands = self.scan(".", "--cure")
            self.assertEqual(commands, [[
                "drweb-ctl", "scan", "--Stdin0",
                "--OnKnownVirus", "CURE", "--OnIncurable", "REPORT",
            ]])
            _, commands = self.scan(".", "--engine", "both", "--cure")
            self.assertEqual(commands[0], ["clamscan", "--file-list=/dev/stdin"])
            self.assertIn("CURE", commands[1])

    def test_cure_requires_writable_mount_and_drweb(self):
        for extra in ([], ["--engine", "clamav"], ["--boot"]):
            with self.assertRaises(SystemExit):
                self.scan(".", "--cure", *extra, codes=[])
        with self.assertRaises(SystemExit):
            self.scan(".", "--cure", installed=["clamscan"], codes=[])

    def test_cure_requires_full_flag(self):
        with unittest.mock.patch("av_scan.writable_ntfs", return_value=True):
            with self.assertRaises(SystemExit):
                self.scan(".", "--c")

    def test_cure_rechecks_after_update(self):
        with unittest.mock.patch("av_scan.writable_ntfs", side_effect=[True, False]):
            with self.assertRaises(SystemExit):
                self.scan(".", "--cure", "--update", codes=[0])

    def test_ntfs_mount_guard(self):
        mount = {
            "target": "/mnt/nt/sda1", "source": "/dev/sda1",
            "fstype": "fuseblk", "options": "rw,nosuid",
        }
        for changes, signature, allowed in [
            ({}, b"ntfs", True),
            ({"options": "ro"}, b"ntfs", False),
            ({"children": [{}]}, b"ntfs", False),
            ({"target": "/"}, b"ntfs", False),
            ({"target": "/mnt/nt/sda10"}, b"ntfs", False),
            ({}, b"exfat", False),
        ]:
            mounts = json.dumps({"filesystems": [mount | changes]})
            with unittest.mock.patch("subprocess.check_output", side_effect=[mounts, signature]):
                self.assertEqual(av_scan.writable_ntfs("/mnt/nt/sda1/file"), allowed)

    def test_progress_during_silence_and_split_lines(self):
        for engine, suffix in (("clamav", b": OK"), ("drweb", b" - Ok")):
            stream = unittest.mock.Mock()
            stream.read1.side_effect = [
                b"/first" + suffix + b"\n/sec",
                b"ond" + suffix + b"\n/bad: Test FOUND\nerror",
                b"",
            ]
            with (
                unittest.mock.patch("select.select", side_effect=[
                    ([], [], []), ([stream], [], []), ([stream], [], []), ([stream], [], [])
                ]),
                unittest.mock.patch("time.monotonic", side_effect=[0, 0, 5, 5, 6, 6, 7, 7, 8]),
                unittest.mock.patch("sys.stdout.isatty", return_value=False),
                unittest.mock.patch("av_scan.emit") as emit,
            ):
                av_scan.scan_output(stream, engine, None, collections.deque(maxlen=20))
            output = b"".join(call.args[0] for call in emit.call_args_list)
            self.assertIn(b"5s] OK: 0", output)
            self.assertIn(b"OK: 2 | Last OK: '/second'", output)
            self.assertIn(b"/bad: Test FOUND\nerror\n", output)


    def test_live_window(self):
        with (
            unittest.mock.patch("sys.stdout", new_callable=io.StringIO) as output,
            unittest.mock.patch("shutil.get_terminal_size", return_value=(6, 5)),
        ):
            self.assertEqual(av_scan.draw([b"old", b"abc\x1bde", "界界界".encode()], "scan", 3), 3)
        self.assertEqual(output.getvalue(), "\033[3A\r\033[2Kscan\n\r\033[2Kabc?d\n\r\033[2K界界\n")

    def test_both_reports_without_logs(self):
        with tempfile.TemporaryDirectory() as directory:
            for name, report in (
                ("clamscan", "---- SCAN SUMMARY ----\nInfected files: 1"),
                ("drweb-ctl", "Scanned objects: 2, threats found: 0."),
            ):
                scanner = pathlib.Path(directory) / name
                scanner.write_text(f"#!/bin/sh\necho '/file: OK'\nprintf '%s' '{report}'\n")
                scanner.chmod(0o700)
            result = subprocess.run(
                [sys.executable, av_scan.__file__, directory, "--engine", "both", "--no-log"],
                env={"HOME": str(self.home), "PATH": directory, "TERM": "linux"}, capture_output=True, text=True,
            )
            output, reports = result.stdout.split("=== Scan results ===")
            self.assertNotIn("\033", output)
            self.assertIn("/file: OK", output)
            self.assertIn("Infected files: 1", reports)
            self.assertIn("threats found: 0", reports)

    def test_cache_and_manual_selection(self):
        root = self.home / "disk"
        root.mkdir()
        first = root / "first file"
        first.write_text("initial")
        other = root / "тест"
        other.touch()
        listing = self.home / "list.txt"
        seen = []

        def scanner(command, log, tail, batch, remember, total):
            separator = b"\0" if command[0] == "drweb-ctl" else b"\n"
            paths = batch.read().split(separator)
            self.assertEqual(paths.pop(), b"")
            self.assertEqual(len(paths), total)
            seen.extend(os.fsdecode(path) for path in paths)
            for path in paths:
                remember(path)
            return 0

        def check(expected, *flags):
            seen.clear()
            with (
                unittest.mock.patch("sys.argv", ["av-scan", "--no-log", *flags]),
                unittest.mock.patch("shutil.which", side_effect=["clamscan", "drweb-ctl", None]),
                unittest.mock.patch("av_scan.run", side_effect=scanner),
            ):
                self.assertEqual(av_scan.main(), 0)
            self.assertCountEqual(seen, [str(path) for path in expected])

        check([first, other] * 2, str(root))
        check([], str(root))
        first.write_text("changed content")
        check([first] * 2, str(root))
        check([first, other] * 2, str(root), "--strict")
        check([], str(root))
        listing.write_bytes("тест\r\nтест\r\n".encode())
        check([other] * 2, str(root), "--file-list", str(listing))
        listing.write_text(str(first))
        check([first] * 2, "--file-list", str(listing))
        check([], str(root), "--profile", "full")
        archive = root / "example.ZIP"
        archive.touch()
        check([archive] * 2, str(root), "--profile", "quick")
        check([archive] * 2, str(root), "--profile", "full")
        check([], str(root), "--profile", "full")
        check([], str(root))
        check([first, other, archive] * 2, str(root), "--strict")
        check([archive] * 2, str(root), "--profile", "full")
        listing.write_text("../list.txt")
        with self.assertRaises(SystemExit):
            check([], str(root), "--file-list", str(listing))

    def test_interrupt_preserves_only_confirmed_files(self):
        root = self.home / "disk"
        root.mkdir()
        for name in ("a", "b", "c"):
            (root / name).write_text(name)
        scanner = self.home / "clamscan"
        scanner.write_text(
            f"#!{sys.executable}\n"
            "import sys\n"
            "for path in sys.stdin:\n"
            "    print(path.rstrip() + ': OK', flush=True)\n"
        )
        scanner.chmod(0o700)
        args = [sys.executable, av_scan.__file__, str(root), "--no-log"]
        env = {"HOME": str(self.home), "PATH": str(self.home)}
        subprocess.run(args, env=env, check=True, capture_output=True)
        scanner.write_text(
            f"#!{sys.executable}\n"
            "import os, signal, sys, time\n"
            "a, b, c = sys.stdin.read().splitlines()\n"
            "print(a + ': OK', flush=True)\n"
            "print(b + ': Test FOUND', flush=True)\n"
            "time.sleep(0.3)\n"
            "os.kill(os.getppid(), signal.SIGINT)\n"
        )
        result = subprocess.run([*args, "--strict"], env=env, capture_output=True)
        self.assertEqual(result.returncode, 130, result.stderr)
        self.assertIn(b"Saved 1 confirmed", result.stderr)
        scanner.write_text("#!/bin/sh\nwhile read -r f; do echo \"$f: OK\"; done\n")
        result = subprocess.run(args, env=env, capture_output=True, check=True)
        self.assertIn(b"selected 2, cached 1", result.stdout)
        self.assertIn(b"2/2 (100%)", result.stdout)
        self.assertNotIn(b"/a: OK", result.stdout)
        self.assertIn(b"/b: OK", result.stdout)
        self.assertIn(b"/c: OK", result.stdout)

    def test_drweb_label_matching(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE files (path BLOB PRIMARY KEY)")
        names = [b"/file", b"/file - data", b"/file - data (ZIP)", "/тест 1.exe".encode()]
        db.executemany("INSERT INTO files VALUES (?)", [(name,) for name in names])
        for name in names:
            for suffix in (
                b"", b" (MAIL) ", b" (JS-HTML) ", b" [unknown v2] {new label} ",
                b" (GZIP) (ZIP) ", b" future-label-123 ",
            ):
                with self.subTest(name=name, suffix=suffix):
                    self.assertEqual(av_scan.drweb_path(db, name + suffix), name)
        for reported in (b"/file2 (ZIP) ", b"/file data/child", b"/other"):
            self.assertIsNone(av_scan.drweb_path(db, reported))

    def test_full_twice_with_drweb_labels(self):
        root = self.home / "disk"
        root.mkdir()
        names = ["test.ZIP", "test (1).exe", "mail.eml", "data.dat", "page.html"]
        for name in names:
            (root / name).touch()
        scanner = self.home / "drweb-ctl"
        scanner.write_text(
            f"#!{sys.executable}\n"
            "import pathlib, sys\n"
            "for path in sys.stdin.read().split('\\0')[:-1]:\n"
            "    label = {'.ZIP': ' (ZIP) ', '.exe': ' (new packer) [PE] ', "
            "'.eml': ' (MAIL) ', '.dat': ' (GZIP) ', '.html': ' (JS-HTML) '}.get(pathlib.Path(path).suffix, '')\n"
            "    print(path + label + ' - Ok')\n"
            "    print(path + label + ' - Ok')\n"
        )
        scanner.chmod(0o700)

        def scan(*flags):
            return subprocess.run(
                [sys.executable, av_scan.__file__, str(root), "--no-log", "--profile", "full", *flags],
                env={"HOME": str(self.home), "PATH": str(self.home)},
                capture_output=True, check=True, text=True,
            ).stdout

        first = scan()
        self.assertIn("5/5 (100%)", first)
        self.assertIn("saved 5/5", first)
        self.assertIn("selected 0, cached 5", scan())
        (root / "data.dat").write_text("changed")
        self.assertIn("selected 1, cached 4 (profile: full) metadata changed: 1", scan())
        self.assertIn("selected 5, cached 0", scan("--strict"))

    def test_incomplete_progress(self):
        root = self.home / "disk"
        root.mkdir()
        for name in ("a", "b", "c"):
            (root / name).touch()
        scanner = self.home / "clamscan"
        scanner.write_text(
            "#!/bin/sh\nread -r a; read -r b; read -r c\n"
            'echo "$a: OK"\necho "$a: OK"\necho "$b: Test FOUND"\nexit 1\n'
        )
        scanner.chmod(0o700)
        result = subprocess.run(
            [sys.executable, av_scan.__file__, str(root), "--no-log"],
            env={"HOME": str(self.home), "PATH": str(self.home)}, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("2/3 (66%)", result.stdout)
        self.assertIn("saved 1/3", result.stdout)
