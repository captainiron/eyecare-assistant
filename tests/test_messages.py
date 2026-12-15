"""Unit tests for warm contextual message selection."""

from datetime import datetime
import random
import unittest

from eyecare.core.messages import MessagePicker, time_slot_for_hour


class MessagePickerTests(unittest.TestCase):
    def test_time_slots_cover_full_day(self) -> None:
        self.assertEqual(time_slot_for_hour(8), "morning")
        self.assertEqual(time_slot_for_hour(12), "midday")
        self.assertEqual(time_slot_for_hour(15), "afternoon")
        self.assertEqual(time_slot_for_hour(20), "evening")
        self.assertEqual(time_slot_for_hour(23), "late_night")
        self.assertEqual(time_slot_for_hour(2), "late_night")

    def test_avoids_immediate_repeats(self) -> None:
        picker = MessagePicker(
            now_fn=lambda: datetime(2026, 12, 15, 15, 0),
            rng=random.Random(42),
        )
        picks = [picker.next_message() for _ in range(8)]
        for i in range(1, len(picks)):
            self.assertNotEqual(picks[i].title, picks[i - 1].title)
            self.assertTrue(len(picks[i].title) > 0)
            self.assertTrue(len(picks[i].subtitle) > 0)
            self.assertTrue(len(picks[i].complete_text) > 0)

    def test_formats_custom_interval_and_break_seconds(self) -> None:
        picker = MessagePicker(
            now_fn=lambda: datetime(2026, 12, 15, 15, 0),
            rng=random.Random(7),
        )
        for _ in range(12):
            msg = picker.next_message(interval_minutes=25, break_seconds=45)
            self.assertNotIn("{interval}", msg.title)
            self.assertNotIn("{break_sec}", msg.subtitle)
            self.assertNotIn("{break_sec}", msg.title)


if __name__ == "__main__":
    unittest.main()
