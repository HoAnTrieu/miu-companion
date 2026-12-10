import pathlib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class VoiceRecorderLifecycleTest(unittest.TestCase):
    def test_stopping_full_capture_clears_limit_before_next_button_press(self):
        source = (ROOT / "VoiceRecorder.cpp").read_text(encoding="utf-8")
        stop = source.split("void VoiceRecorder::stop(", 1)[1].split(
            "bool VoiceRecorder::upload()", 1)[0]
        self.assertIn("limitReached_ = false;", stop)


if __name__ == "__main__":
    unittest.main()
