import unittest

from device_protocol import Simulator, action_intent, command, motion_intent


class DeviceTests(unittest.TestCase):
    def test_pan_only_command_preserves_tilt_and_duplicates_do_not_move_again(self):
        device = Simulator()
        device.apply(command("servo.set", {"tilt_angle": 110}))
        request = command("servo.set", {"pan_angle": 65})
        first = device.apply(request)
        self.assertEqual(first["state"]["servo"], {"pan_angle": 65, "tilt_angle": 110})
        device.apply(command("servo.set", {"pan_angle": 95}))
        self.assertEqual(first, device.apply(request))
        self.assertEqual(device.snapshot()["servo"]["pan_angle"], 95)

    def test_invalid_and_expired_commands_do_not_move(self):
        for angle in (59, 121, True, 90.5):
            with self.assertRaises(ValueError):
                command("servo.set", {"pan_angle": angle})
        device = Simulator()
        request = command("servo.set", {"pan_angle": 60})
        request["expires_ms"] = 0
        self.assertEqual(device.apply(request)["status"], "rejected")
        self.assertEqual(device.snapshot()["servo"]["pan_angle"], 90)

    def test_body_and_room_are_isolated_capability_scoped_devices(self):
        body, room = Simulator("miu-body-sim"), Simulator("room-sim")
        self.assertEqual(set(body.snapshot()) & {"face", "servo", "dht", "ir"},
                         {"face", "servo"})
        self.assertEqual(set(room.snapshot()) & {"face", "servo", "dht", "ir"},
                         {"dht", "ir"})
        self.assertEqual(body.apply(command("servo.set", {"pan_angle": 65}, "miu-body-sim"))["status"], "applied")
        self.assertEqual(body.snapshot()["servo"]["pan_angle"], 65)
        self.assertEqual(room.snapshot()["dht"], None)
        rejected = body.apply(command("ir.receive", {}, "miu-body-sim"))
        self.assertEqual(rejected["status"], "rejected")
        self.assertIn("không có", rejected["error"])
        self.assertEqual(room.apply(command("dht.sample", {}, "miu-body-sim")), None)

    def test_room_sensor_fixture_can_be_deterministic(self):
        room = Simulator("room-sim")
        room.read_dht()
        first = room.snapshot()["dht"]
        self.assertTrue(26.5 <= first["temperature_c"] <= 30.5)
        self.assertTrue(55 <= first["humidity_pct"] <= 76)
        self.assertGreater(first["sampled_ms"], 0)

    def test_intent_recognizes_demo_without_triggering_negation_or_questions(self):
        self.assertEqual(motion_intent("Chào bé, nhìn sang trái đi"),
                         ({"pan_angle": 65}, "trái"))
        for text in ("đừng nhìn sang trái", "Tại sao bé nhìn sang trái?", "Nhìn sang trái à?"):
            self.assertIsNone(motion_intent(text))

    def test_action_intent_recognizes_explicit_servo_and_ir_commands_only(self):
        self.assertEqual(action_intent("Bé nhìn sang trái"),
                         ("servo.set", {"pan_angle": 65}, "sang trái"))
        self.assertEqual(action_intent("ngẩng lên nhé"),
                         ("servo.set", {"tilt_angle": 110}, "lên"))
        self.assertEqual(action_intent("học remote tivi vào slot 2"),
                         ("ir.learn", {"slot": 2}, "slot 2"))
        self.assertEqual(action_intent("bật tivi bằng mã slot 2"),
                         ("ir.replay", {"slot": 2}, "slot 2"))
        for text in ("đừng quay trái", "bé đang nhìn trái à?", 'anh nói "nhìn trái"'):
            self.assertIsNone(action_intent(text))

    def test_action_intent_rejects_unsafe_or_ambiguous_ir_commands(self):
        for text in ("bật điều hòa", "phát mã bất kỳ", "học remote slot 5", "quay một chút"):
            self.assertIsNone(action_intent(text))

    def test_ir_learn_requires_capture_and_replay_uses_learned_slot_once(self):
        room = Simulator("room-sim")
        empty = room.apply(command("ir.replay", {"slot": 2}, "room-sim"))
        self.assertEqual(empty["status"], "rejected")
        room.apply(command("ir.receive", {}, "room-sim"))
        learned = room.apply(command("ir.learn", {"slot": 2}, "room-sim"))
        self.assertEqual(learned["status"], "applied")
        replayed = room.apply(command("ir.replay", {"slot": 2}, "room-sim"))
        self.assertEqual(replayed["status"], "applied")
        self.assertEqual(replayed["state"]["ir_last_tx"]["slot"], 2)
        self.assertEqual(replayed, room.apply(replayed_request := {
            **command("ir.replay", {"slot": 2}, "room-sim"), "id": replayed["id"]
        }))

    def test_ir_actions_are_capability_and_slot_bounded(self):
        with self.assertRaises(ValueError):
            command("ir.replay", {"slot": 5}, "room-sim")
        body = Simulator("miu-body-sim")
        self.assertEqual(body.apply(command("ir.replay", {"slot": 1}, "miu-body-sim"))["status"], "rejected")
