import io
import struct
import threading
import unittest
import wave
from unittest.mock import patch

from lab import LabBus, LabError


def fixture_wav():
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(struct.pack("<%dh" % 2400, *([5000, -5000] * 1200)))
    return output.getvalue()


class LiveSpeechTests(unittest.TestCase):
    def weather_turn(self, question, sizes):
        bus = LabBus.__new__(LabBus)
        bus.lock = threading.Condition()
        session = "d" * 32
        bus.audio_results = {"miu-body-01": {"id": session}}
        bus.server_key = "configured"
        bus.state = lambda: {
            "online": True,
            "device": {"dht": {"temperature_c": 23.4, "humidity_pct": 63.0}},
        }
        worker_threads = []
        real_thread = threading.Thread

        def track_worker(*args, **kwargs):
            worker = real_thread(*args, **kwargs)
            worker_threads.append(worker)
            return worker

        with patch("lab.transcribe", return_value={"text": question}), \
             patch("lab.threading.Thread", side_effect=track_worker), \
             patch("lab.synthesize_voice", return_value=fixture_wav()) as synthesize, \
             patch("lab.wav_to_mulaw_16k", side_effect=[b"x" * size for size in sizes]):
            bus.process_live_audio(b"\x00\x10" * 4000, session, 8000)
            self.assertEqual(len(worker_threads), 1)
            worker_threads[0].join(2)
            self.assertFalse(worker_threads[0].is_alive())
        spoken = [call.args[0]["text"] for call in synthesize.call_args_list]
        return bus.audio_results["miu-body-01"], spoken, bus.audio_reply

    def test_weather_speaks_room_readings_and_keeps_web_caveat(self):
        result, spoken, audio = self.weather_turn("Thời tiết hôm nay thế nào?", [41000])
        self.assertEqual(result["speech_status"], "ready")
        self.assertIn("không phải dự báo thời tiết ngoài trời", result["reply"])
        self.assertEqual(len(spoken), 1)
        self.assertIn("phòng", spoken[0].lower())
        self.assertRegex(spoken[0], r"23(?:,4| phẩy 4) độ")
        self.assertRegex(spoken[0], r"ẩm 63(?:%| phần trăm)")
        self.assertEqual(len(audio[1]), 41000)

    def test_weather_over_budget_still_speaks_a_measurement(self):
        result, spoken, audio = self.weather_turn("Thời tiết trong phòng thế nào?", [62400, 28000])
        self.assertEqual(result["speech_status"], "ready")
        self.assertIn("23", spoken[-1])
        self.assertNotIn("màn hình", spoken[-1])
        self.assertEqual(len(audio[1]), 28000)

    def test_humidity_question_speaks_humidity_directly(self):
        result, spoken, _audio = self.weather_turn("Độ ẩm hiện giờ là bao nhiêu?", [37500])
        self.assertEqual(result["speech_status"], "ready")
        self.assertIn("Độ ẩm", spoken[0])
        self.assertIn("63", spoken[0])
        self.assertNotIn("23", spoken[0])

    def test_explicit_servo_voice_command_reaches_body(self):
        bus = LabBus.__new__(LabBus)
        bus.lock = threading.Condition()
        bus.audio_results = {"miu-body-01": {"id": "a" * 32, "status": "processing"}}
        bus.server_key = "configured"
        bus.state = lambda: {"online": False}
        calls = []
        bus.execute_live = lambda device, action, params: (
            calls.append((device, action, params)) or
            (200, {"status": "applied"}))
        with patch("lab.transcribe", return_value={"text": "bé nhìn sang trái nhé"}), \
             patch("lab.chat", side_effect=AssertionError("Command should not enter free-form chat")):
            bus.process_live_audio(b"\x00\x10" * 4000, "a" * 32, 8000)
        self.assertEqual(calls, [("miu-body-01", "servo.set", {"pan_angle": 65})])
        self.assertEqual(bus.audio_results["miu-body-01"]["status"], "processed")

    def test_stt_ir_phrase_never_transmits_without_dashboard_confirmation(self):
        bus = LabBus.__new__(LabBus)
        bus.lock = threading.Condition()
        bus.audio_results = {"miu-body-01": {"id": "a" * 32}}
        bus.server_key = "configured"
        bus.state = lambda: {"online": False}
        calls = []
        bus.execute_live = lambda *args: calls.append(args)
        with patch("lab.transcribe", return_value={"text": "bật tivi bằng mã slot 2"}):
            bus.process_live_audio(b"\x00\x10" * 4000, "a" * 32, 8000)
        self.assertFalse(calls)
        self.assertIn("xác nhận", bus.audio_results["miu-body-01"]["reply"])

    def test_generating_old_reply_does_not_replace_new_turn(self):
        bus = LabBus.__new__(LabBus)
        bus.lock = threading.Condition()
        bus.audio_reply = None
        bus.audio_results = {"miu-body-01": {"id": "b" * 32, "status": "processing"}}
        bus.voice_url = "http://tts:8001"
        with patch("lab.synthesize_voice", return_value=fixture_wav()):
            bus.generate_speech("a" * 32, "lượt trước")
            self.assertIsNone(bus.audio_reply)
            bus.audio_results["miu-body-01"] = {"id": "b" * 32, "status": "processed"}
            bus.generate_speech("b" * 32, "lượt sau")
        self.assertEqual(bus.audio_reply[0], "b" * 32)
        self.assertEqual(bus.audio_results["miu-body-01"]["speech_status"], "ready")

    def test_failed_tts_does_not_claim_ready(self):
        bus = LabBus.__new__(LabBus)
        bus.lock = threading.Condition()
        bus.audio_reply = None
        bus.audio_results = {"miu-body-01": {"id": "b" * 32, "status": "processed"}}
        bus.voice_url = ""
        with patch("lab.synthesize_voice", side_effect=LabError(503, "offline")):
            bus.generate_speech("b" * 32, "xin chào")
        self.assertEqual(bus.audio_results["miu-body-01"]["speech_status"], "error")
        self.assertIsNone(bus.audio_reply)
