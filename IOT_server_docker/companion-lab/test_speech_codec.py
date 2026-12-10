import io
import struct
import unittest
import wave

from speech_codec import wav_to_mulaw_16k


def sample_wav(rate, samples):
    output = io.BytesIO()
    with wave.open(output, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(struct.pack("<%dh" % len(samples), *samples))
    return output.getvalue()


class SpeechCodecTests(unittest.TestCase):
    def test_24khz_wav_becomes_bounded_16khz_mulaw(self):
        wav = sample_wav(24000, [0, 0, 0, 32124, 32124, 32124] * 2400)
        encoded = wav_to_mulaw_16k(wav)
        self.assertEqual(len(encoded), 9600)
        self.assertEqual(encoded[0], 0xff)
        self.assertTrue(any(value != 0xff for value in encoded))

    def test_wrong_format_and_overlong_reply_fail(self):
        with self.assertRaises(ValueError):
            wav_to_mulaw_16k(b"not wav")
        with self.assertRaises(ValueError):
            wav_to_mulaw_16k(sample_wav(24000, [1] * (24000 * 21)))

    def test_fitting_speech_keeps_the_end_and_avoids_excessive_speedup(self):
        wav = sample_wav(24000, [0] * 80000 + [8000] * 4000)
        normal = wav_to_mulaw_16k(wav)
        fitted = wav_to_mulaw_16k(wav, fit_samples=48000)
        self.assertEqual(len(fitted), 48000)
        self.assertEqual(fitted[0], normal[0])
        self.assertEqual(fitted[-1], normal[-1])
        self.assertNotEqual(fitted[47000], 0xff)
        self.assertEqual(wav_to_mulaw_16k(wav, fit_samples=32000), normal)
