import unittest

from serial_protocol import parse_servo_status, servo_move_command


class ServoProtocolTests(unittest.TestCase):
    def test_individual_and_paired_commands(self):
        self.assertEqual(servo_move_command("1", " 60 "), "servo 1 60")
        self.assertEqual(servo_move_command("2", "120"), "servo 2 120")
        self.assertEqual(servo_move_command("both", "80", "100"), "servo both 80 100")

    def test_rejects_out_of_range_and_malformed_angles(self):
        for invalid in ("", "59", "121", "90.5", "90\nservo off", "９０"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                servo_move_command("both", "90", invalid)

    def test_status_and_brownout_boot(self):
        self.assertEqual(
            parse_servo_status("SERVO: s1=80 s2=100 uptime_ms=15000 reset_reason=1 brownout=0"),
            ("80", "100", 15000, 1, False, False),
        )
        self.assertEqual(
            parse_servo_status("SERVO boot: SERVO: s1=off s2=off uptime_ms=71 reset_reason=9 brownout=1"),
            ("off", "off", 71, 9, True, True),
        )
        self.assertIsNone(parse_servo_status("SERVO: incomplete"))
