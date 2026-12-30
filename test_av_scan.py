import collections
import io
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

import av_scan


class AntivirusTest(unittest.TestCase):
    def scan(self, *args, installed=("clamscan", "drweb-ctl"), codes=(0, 0)):
        with (
            unittest.mock.patch("sys.argv", ["av-scan", "--no-log", *args]),
            unittest.mock.patch("shutil.which", side_effect=installed.__contains__),
            unittest.mock.patch("av_scan.run", side_effect=codes) as run,
        ):
            status = av_scan.main()
            return status, [call.args[0] for call in run.call_args_list]

    def test_auto_offline(self):
        status, commands = self.scan(".")
        path = str(pathlib.Path.cwd())
        self.assertEqual(status, 0)
        self.assertEqual(commands, [
            ["clamscan", "-r", path],
            ["drweb-ctl", "scan", path],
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
                    env={"PATH": directory}, capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 1)
                self.assertIn("clamav: scan, exit code 1", result.stdout)
                self.assertIn("stdout-test", result.stdout)
                self.assertIn("stderr-test", result.stdout + result.stderr)
                self.assertIn("No standard summary received", result.stdout)
                if flags:
                    self.assertNotIn("/tmp/av-scan-", result.stdout)
                    continue
                log = pathlib.Path(result.stdout.splitlines()[0].removeprefix("clamav: "))
                self.addCleanup(log.unlink)
                self.assertEqual(log.stat().st_mode & 0o777, 0o600)
                self.assertIn("stdout-test\nstderr-test", log.read_text())
                self.assertIn("Exit code: 1", log.read_text())

    def test_drweb_depth(self):
        for profile, depth in (("quick", "1"), ("full", "16")):
            _, commands = self.scan(".", "--engine", "drweb", "--profile", profile)
            self.assertEqual(commands, [[
                "drweb-ctl", "scan", str(pathlib.Path.cwd()),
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
                "drweb-ctl", "scan", str(pathlib.Path.cwd()),
                "--OnKnownVirus", "CURE", "--OnIncurable", "REPORT",
            ]])
            _, commands = self.scan(".", "--engine", "both", "--cure")
            self.assertEqual(commands[0], ["clamscan", "-r", str(pathlib.Path.cwd())])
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
                env={"PATH": directory, "TERM": "linux"}, capture_output=True, text=True,
            )
            output, reports = result.stdout.split("=== Scan results ===")
            self.assertNotIn("\033", output)
            self.assertIn("/file: OK", output)
            self.assertIn("Infected files: 1", reports)
            self.assertIn("threats found: 0", reports)
