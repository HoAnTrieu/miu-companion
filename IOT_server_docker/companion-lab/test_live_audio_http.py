import json
import socket
import time
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

from lab import Handler, LabBus, LabError, decode_mulaw_8k


class LiveAudioHttpTests(unittest.TestCase):
    def test_stalled_browser_upload_times_out_before_groq(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.key = "test-key"
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with patch("lab.transcribe", return_value={"text": "test transcript"}) as stt, \
                 socket.create_connection(server.server_address, timeout=10) as client:
                client.sendall(
                    b"POST /api/transcribe HTTP/1.1\r\nHost: localhost\r\n"
                    b"Content-Type: audio/webm\r\nContent-Length: 5000\r\n"
                    b"Connection: close\r\n\r\n" + b"partial"
                )
                self.assertIn(b" 408 ", client.recv(1024))
                stt.assert_not_called()
        finally:
            server.shutdown()
            worker.join(2)
            server.server_close()

    def test_mulaw_fixture_is_pcm16_and_not_encoded_bytes(self):
        self.assertEqual(decode_mulaw_8k(bytes([0xff, 0x7f, 0x80, 0x00])),
                         bytes([0, 0, 0, 0, 0x7c, 0x7d, 0x84, 0x82]))

    def make_bus(self):
        bus = LabBus.__new__(LabBus)
        bus.live_enabled = True
        bus.lock = threading.Condition()
        bus.audio_results = {}
        bus.audio_sessions = {}
        return bus

    def test_short_and_silent_recordings_never_reach_stt(self):
        bus = self.make_bus()
        with self.assertRaises(LabError):
            bus.accept_live_recording(b'\xff' * 100)
        with self.assertRaises(LabError):
            bus.accept_live_recording(b'\xff' * 8000)
        self.assertEqual(bus.audio_results, {}, "HTTP layer publishes a single error id")

    def test_valid_turn_has_new_id_and_pcm_sample_rate(self):
        bus = self.make_bus()
        received = []
        bus.process_live_audio = lambda pcm, session_id, sample_rate=16000: received.append(
            (pcm, session_id, sample_rate))
        # Alternating full-scale values produce speech-band RMS and no DC.
        payload = bytes([0x00, 0x80]) * 4000
        first = bus.accept_live_recording(payload)
        self.assertEqual(bus.audio_results["miu-body-01"]["status"], "processing")
        second = bus.accept_live_recording(payload)
        self.assertNotEqual(first, second)
        # A worker may run asynchronously; the status and id must already be published.
        self.assertEqual(bus.audio_results["miu-body-01"]["id"], second)

    def test_http_rejects_wrong_content_type_and_oversized_request(self):
        bus = self.make_bus()
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.bus = bus
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/api/v1/audio/live/miu-body-01/recording"
            for content_type, body in (("application/json", b'{}'),
                                       ("audio/basic", b"\xff" * 64001)):
                request = Request(url, data=body, headers={"Content-Type": content_type})
                with self.assertRaises(HTTPError) as error:
                    urlopen(request, timeout=3)
                self.assertIn(error.exception.code, (400, 413, 415, 422))
                error.exception.close()
                self.assertEqual(bus.audio_results["miu-body-01"]["status"], "error")
        finally:
            server.shutdown()
            worker.join(2)
            server.server_close()

    def test_http_upload_returns_distinct_ids_for_consecutive_turns(self):
        bus = self.make_bus()
        bus.process_live_audio = lambda pcm, session_id, sample_rate=16000: None
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.bus = bus
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/api/v1/audio/live/miu-body-01/recording"
            payload = bytes([0x00, 0x80]) * 4000
            ids = []
            for _ in range(2):
                request = Request(url, data=payload, headers={"Content-Type": "audio/basic"})
                with urlopen(request, timeout=3) as response:
                    self.assertEqual(response.status, 202)
                    self.assertEqual(len(response.headers["X-Miu-Session"]), 32)
                    ids.append(json.load(response)["id"])
            self.assertNotEqual(*ids)
            self.assertEqual(bus.audio_results["miu-body-01"]["id"], ids[-1])
        finally:
            server.shutdown()
            worker.join(2)
            server.server_close()

    def test_device_fetches_only_current_session_speech(self):
        bus = self.make_bus()
        bus.audio_results["miu-body-01"] = {"status": "processed", "id": "a" * 32,
                                             "speech_status": "ready"}
        bus.audio_reply = ("a" * 32, bytes([0xff, 0x80]) * 80)
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.bus = bus
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            base = f"http://127.0.0.1:{server.server_port}/api/v1/audio/live/miu-body-01/device/reply/"
            with self.assertRaises(HTTPError) as old:
                urlopen(base + "b" * 32)
            self.assertEqual(old.exception.code, 404)
            old.exception.close()
            with urlopen(base + "a" * 32) as response:
                self.assertEqual(response.headers["Content-Type"], "audio/basic")
                self.assertEqual(response.read(), bytes([0xff, 0x80]) * 80)
        finally:
            server.shutdown()
            worker.join(2)
            server.server_close()

    def test_long_web_reply_uses_short_spoken_excerpt(self):
        bus = self.make_bus()
        session = "c" * 32
        full = ("Xin chào anh, em đang ở đây với anh. " +
                "Một câu trả lời dài trên web, " * 60 + "em viết đầy đủ ở đây.")
        bus.audio_results["miu-body-01"] = {
            "status": "processed", "id": session, "reply": full, "speech_status": "pending"}
        spoken = []

        def voice_stub(request, url):
            spoken.append(request["text"])
            if len(request["text"]) > 1000:
                raise ValueError("TTS refuses long text")
            return b"RIFFstubWAVE"

        with patch("lab.synthesize_voice", side_effect=voice_stub), \
             patch("lab.wav_to_mulaw_16k", return_value=b"\xff" * 1600):
            bus.generate_speech(session, full)

        self.assertEqual(bus.audio_results["miu-body-01"]["reply"], full)
        self.assertEqual(bus.audio_results["miu-body-01"]["speech_status"], "ready")
        self.assertEqual(bus.audio_reply, (session, b"\xff" * 1600))
        self.assertEqual(spoken, ["Xin chào anh, em đang ở đây với anh."])

    def test_spoken_reply_keeps_two_complete_sentences_if_they_fit(self):
        bus = self.make_bus()
        session = "9" * 32
        text = "Chào anh! Em nghe anh nói đây."
        bus.audio_results["miu-body-01"] = {"id": session, "reply": text}
        with patch("lab.synthesize_voice", return_value=b"RIFFstubWAVE") as synthesize, \
             patch("lab.wav_to_mulaw_16k", return_value=b"\xff" * 24000):
            bus.generate_speech(session, text)
        self.assertEqual(synthesize.call_args.args[0]["text"], text)
        self.assertEqual(bus.audio_reply, (session, b"\xff" * 24000))

    def test_unpunctuated_long_reply_uses_complete_fallback(self):
        bus = self.make_bus()
        session = "d" * 32
        full = "Giải thích các kết quả đo cảm biến hiện tại trên giao diện " * 24
        bus.audio_results["miu-body-01"] = {
            "status": "processed", "id": session, "reply": full, "speech_status": "pending"}
        sent = []

        def voice_stub(request, url):
            sent.append(request["text"])
            return b"RIFFstubWAVE"

        with patch("lab.synthesize_voice", side_effect=voice_stub), \
             patch("lab.wav_to_mulaw_16k", return_value=b"\xff" * 1600):
            bus.generate_speech(session, full)

        self.assertEqual(bus.audio_results["miu-body-01"]["speech_status"], "ready")
        self.assertEqual(sent, ["Anh xem câu trả lời trên màn hình nhé."])
        self.assertEqual(bus.audio_results["miu-body-01"]["reply"], full)

    def test_oversized_speech_is_shortened_before_device_download(self):
        bus = self.make_bus()
        session = "e" * 32
        full = "Cảm biến nhiệt độ hiện đo được 30 độ C và độ ẩm là 50 phần trăm."
        bus.audio_results["miu-body-01"] = {
            "status": "processed", "id": session, "reply": full, "speech_status": "pending"}
        sent = []

        def voice_stub(request, url):
            sent.append(request["text"])
            return b"RIFFstubWAVE"

        with patch("lab.synthesize_voice", side_effect=voice_stub), \
             patch("lab.wav_to_mulaw_16k", side_effect=[b"x" * 117760, b"y" * 24000]):
            bus.generate_speech(session, full)

        self.assertEqual(bus.audio_results["miu-body-01"]["reply"], full)
        self.assertEqual(bus.audio_results["miu-body-01"]["speech_status"], "ready")
        self.assertEqual(bus.audio_reply, (session, b"y" * 24000))
        self.assertEqual(len(sent), 2)
        self.assertEqual(sent[0], full)
        self.assertEqual(sent[1], "Anh xem câu trả lời trên màn hình nhé.")

    def test_device_never_receives_audio_larger_than_safe_heap_budget(self):
        bus = self.make_bus()
        session = "f" * 32
        bus.audio_results["miu-body-01"] = {
            "status": "processed", "id": session,
            "reply": "Nhiệt độ phòng hiện nay khá dễ chịu, độ ẩm ổn định.",
            "speech_status": "pending"}
        with patch("lab.synthesize_voice", return_value=b"RIFFstubWAVE"), \
             patch("lab.wav_to_mulaw_16k", return_value=b"x" * 117760):
            bus.generate_speech(session, bus.audio_results["miu-body-01"]["reply"])
        self.assertEqual(bus.audio_results["miu-body-01"]["speech_status"], "error")
        self.assertIsNone(getattr(bus, "audio_reply", None))

    def test_truncated_upload_reports_error_not_old_success(self):
        bus = self.make_bus()
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.bus = bus
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with socket.create_connection(("127.0.0.1", server.server_port), timeout=7) as client:
                client.settimeout(11)
                client.sendall(
                    b"POST /api/v1/audio/live/miu-body-01/recording HTTP/1.1\r\n"
                    b"Host: localhost\r\nContent-Type: audio/basic\r\n"
                    b"Content-Length: 5000\r\nConnection: close\r\n\r\n"
                    b"\xff" * 20
                )
                started = time.monotonic()
                self.assertIn(b" 408 ", client.recv(1024))
                self.assertGreaterEqual(time.monotonic() - started, 7)
            self.assertEqual(bus.audio_results["miu-body-01"]["status"], "error")
        finally:
            server.shutdown()
            worker.join(2)
            server.server_close()

    def test_stalled_device_upload_logs_received_bytes_without_audio(self):
        bus = self.make_bus()
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.bus = bus
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with patch("builtins.print") as log:
                with socket.create_connection(("127.0.0.1", server.server_port), timeout=3) as client:
                    client.settimeout(11)
                    client.sendall(
                        b"POST /api/v1/audio/live/miu-body-01/recording HTTP/1.1\r\n"
                        b"Host: localhost\r\nContent-Type: audio/basic\r\n"
                        b"Content-Length: 5000\r\nConnection: close\r\n\r\n" + b"\xff" * 3072
                    )
                    self.assertIn(b" 408 ", client.recv(1024))
                lines = [call.args[0] for call in log.call_args_list if call.args]
                self.assertTrue(any("VOICE: upload stalled received=3072 expected=5000" in line
                                    for line in lines), lines)
        finally:
            server.shutdown()
            worker.join(2)
            server.server_close()

    def test_connection_reset_during_upload_sets_error_state(self):
        class ResetDuringBodyHandler(Handler):
            def read_device_recording(self):
                with patch.object(self.rfile, "read1", side_effect=ConnectionResetError("lost")):
                    return super().read_device_recording()

        bus = self.make_bus()
        server = ThreadingHTTPServer(("127.0.0.1", 0), ResetDuringBodyHandler)
        server.bus = bus
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/api/v1/audio/live/miu-body-01/recording"
            with self.assertRaises(HTTPError) as error:
                urlopen(Request(url, data=b"x", headers={"Content-Type": "audio/basic"}), timeout=3)
            self.assertEqual(error.exception.code, 400)
            error.exception.close()
            self.assertEqual(bus.audio_results["miu-body-01"]["status"], "error")
        finally:
            server.shutdown()
            worker.join(2)
            server.server_close()
