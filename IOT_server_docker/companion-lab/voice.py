"""Voice contract and optional, single-job VieNeu Nano worker."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

PRESETS = {"truc-ly": "Trúc Ly", "mai-anh": "Mai Anh", "ai-han": "Ái Hân"}
DEFAULT_VOICE = "truc-ly"
MAX_TEXT = 1000
MAX_BODY = 8192
MAX_WAV = 8 * 1024 * 1024


def voice_request(body):
    if not isinstance(body, dict):
        raise ValueError("Nội dung đọc phải là JSON.")
    text = body.get("text")
    preset = body.get("voice", DEFAULT_VOICE)
    if not isinstance(text, str) or not 0 < len(text.strip()) <= MAX_TEXT:
        raise ValueError("Đoạn đọc phải có từ 1 đến 1000 ký tự.")
    if not isinstance(preset, str) or preset not in PRESETS:
        raise ValueError("Giọng đọc không hợp lệ.")
    return text.strip(), PRESETS[preset]


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/speech":
            self.send_error(404)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_BODY:
                self.send_error(413)
                return
            text, preset = voice_request(json.loads(self.rfile.read(size)))
        except ValueError:
            self.send_error(400)
            return

        if not self.server.speech_lock.acquire(blocking=False):
            self.send_error(429)
            return
        try:
            started = time.monotonic()
            with TemporaryDirectory() as folder:
                path = Path(folder) / "reply.wav"
                audio = self.server.model.infer(text, voice=preset, steps=8, sway=-1)
                self.server.model.save(audio, str(path))
                with path.open("rb") as wav:
                    body = wav.read(MAX_WAV + 1)
            if not 44 < len(body) <= MAX_WAV or body[:4] != b"RIFF" or body[8:12] != b"WAVE":
                raise ValueError("Invalid WAV")
        except Exception as error:
            self.log_error("Voice generation failed: %s", type(error).__name__)
            self.send_error(500)
            return
        finally:
            self.server.speech_lock.release()

        self.log_message("%s: synthesized in %.2fs", preset, time.monotonic() - started)
        self.send_response(200)
        self.send_header("Content-Type", "audio/wav")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            self.log_message("Voice client disconnected before the WAV was sent")


def main():
    from vieneu import Vieneu

    model = Vieneu(mode="v3nano")
    with ThreadingHTTPServer(("0.0.0.0", 8001), Handler) as server:
        server.model = model
        server.speech_lock = threading.Lock()
        print("VieNeu Nano ready on port 8001", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
