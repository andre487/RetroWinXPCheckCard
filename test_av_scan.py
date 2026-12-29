import pathlib
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

import av_scan


class AntivirusTest(unittest.TestCase):
    def scan(self, *args, installed=("clamscan", "drweb-scan"), codes=(0, 0)):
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
            ["clamscan", "-ri", path],
            ["drweb-scan", path, "standard"],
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
        self.assertEqual(commands[3][-1], "full")

    def test_failed_update_skips_only_one_engine(self):
        status, commands = self.scan(".", "--update", codes=[1, 0, 0])
        self.assertEqual(status, 2)
        self.assertEqual([cmd[0] for cmd in commands], ["freshclam", "drweb-ctl", "drweb-scan"])

    def test_both_required(self):
        with self.assertRaises(SystemExit):
            self.scan(".", "--engine", "both", installed=["clamscan"], codes=[])

    def test_no_empty_path(self):
        with self.assertRaises(SystemExit):
            self.scan("", codes=[])

    def test_drweb_only(self):
        status, commands = self.scan(".", "--engine", "drweb", codes=[3])
        self.assertEqual(status, 3)
        self.assertEqual(commands[0][0], "drweb-scan")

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
                self.assertIn("stdout-test", result.stdout)
                self.assertIn("stderr-test", result.stdout + result.stderr)
                if flags:
                    self.assertNotIn("/tmp/av-scan-", result.stdout)
                    continue
                log = pathlib.Path(result.stdout.splitlines()[0].removeprefix("clamav: "))
                self.addCleanup(log.unlink)
                self.assertEqual(log.stat().st_mode & 0o777, 0o600)
                self.assertIn("stdout-test\nstderr-test", log.read_text())
                self.assertIn("Exit code: 1", log.read_text())
