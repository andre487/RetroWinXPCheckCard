import unittest
import unittest.mock

import smart_check


def disk(hours, status=0, kind=1):
    entry = {
        "type": {"value": kind, "string": "ATA"},
        "status": {"value": status, "string": "test"},
        "lifetime_hours": hours,
    }
    return {
        "smart_status": {"passed": True},
        "ata_smart_self_test_log": {"standard": {"table": [entry]}},
    }


class SmartTest(unittest.TestCase):
    def poll(self, snapshots, kind="short"):
        with (
            unittest.mock.patch("time.sleep"),
            unittest.mock.patch("smart_check.read_disk", side_effect=snapshots),
        ):
            return smart_check.wait_for_test("/dev/test", kind, disk(10))

    def test_running_then_delayed_log(self):
        active = disk(10)
        active["ata_smart_data"] = {"self_test": {"status": {"remaining_percent": 0}}}
        self.assertEqual(self.poll([(active, 0), (disk(10), 0), (disk(11), 0)]), 0)

    def test_stale_success(self):
        with self.assertRaisesRegex(SystemExit, "unconfirmed"):
            self.poll([(disk(10), 0)] * 6)

    def test_wrong_kind(self):
        with self.assertRaisesRegex(SystemExit, "unconfirmed"):
            self.poll([(disk(11), 0)] * 6, "long")

    def test_aborted(self):
        with self.assertRaisesRegex(SystemExit, "aborted"):
            self.poll([(disk(11, 0x20), 0)])

    def test_read_failure(self):
        self.assertEqual(self.poll([(disk(11, 0x79, 2), 128)], "long"), 1)

    def test_pending_sector(self):
        data = disk(10)
        data["ata_smart_attributes"] = {"table": [{"id": 197, "raw": {"value": 1}}]}
        self.assertEqual(smart_check.summary(data, 0), 1)

    def test_health_assessment(self):
        for data, code, expected in [
            (disk(10), 0, "OK"),
            ({}, 0, "UNKNOWN"),
            (disk(10), 4, "UNKNOWN"),
            (disk(10), 8, "CRITICAL"),
            (disk(10), 16, "CRITICAL"),
            (disk(10), 128, "WARNING"),
            (disk(10, 0x20), 0, "UNKNOWN"),
            (disk(10, 0x79), 128, "CRITICAL"),
            (disk(10, 0xF5), 0, "TESTING"),
        ]:
            with self.subTest(data=data, code=code):
                self.assertEqual(smart_check.assessment(data, code)[0], expected)

    def test_crc_and_pending_are_different(self):
        data = disk(10)
        attrs = [{"id": 199, "raw": {"value": 3}}]
        data["ata_smart_attributes"] = {"table": attrs}
        self.assertIn("cable", smart_check.assessment(data, 0)[1])
        attrs.append({"id": 197, "raw": {"value": 1}})
        self.assertIn("Back up", smart_check.assessment(data, 0)[1])
        data["smart_status"]["passed"] = False
        self.assertEqual(smart_check.assessment(data, 0)[0], "CRITICAL")
