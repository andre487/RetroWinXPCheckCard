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
        with self.assertRaisesRegex(SystemExit, "не подтверждён"):
            self.poll([(disk(10), 0)] * 6)

    def test_wrong_kind(self):
        with self.assertRaisesRegex(SystemExit, "не подтверждён"):
            self.poll([(disk(11), 0)] * 6, "long")

    def test_aborted(self):
        with self.assertRaisesRegex(SystemExit, "прерван"):
            self.poll([(disk(11, 0x20), 0)])

    def test_read_failure(self):
        self.assertEqual(self.poll([(disk(11, 0x79, 2), 128)], "long"), 1)

    def test_pending_sector(self):
        data = disk(10)
        data["ata_smart_attributes"] = {"table": [{"id": 197, "raw": {"value": 1}}]}
        self.assertEqual(smart_check.summary(data, 0), 1)
