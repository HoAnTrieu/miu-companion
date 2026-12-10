"""Bound a local TTS WAV and convert it for the ESP32's 16 kHz I2S speaker."""

import io
import struct
import wave


def _mulaw(pcm):
    magnitude = abs(pcm)
    mask = 0x7f if pcm < 0 else 0xff
    magnitude = min(magnitude, 32635) + 132
    segment = 0
    while segment < 7 and magnitude > 255 << segment:
        segment += 1
    return ((segment << 4) | (magnitude >> (segment + 3) & 15)) ^ mask


def wav_to_mulaw_16k(wav_bytes, *, fit_samples=None):
    if not isinstance(wav_bytes, bytes) or len(wav_bytes) > 8 * 1024 * 1024:
        raise ValueError("Invalid or oversized reply WAV.")
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as source:
            rate = source.getframerate()
            frames = source.getnframes()
            if source.getnchannels() != 1 or source.getsampwidth() != 2 or \
                    rate not in (16000, 24000) or not 1600 <= frames * 16000 // rate <= 320000:
                raise ValueError("Reply WAV must be 16/24 kHz PCM16 mono, max 20 seconds.")
            raw = source.readframes(frames)
    except (EOFError, wave.Error) as exc:
        raise ValueError("Invalid reply WAV.") from exc
    if len(raw) != frames * 2:
        raise ValueError("Truncated reply WAV.")
    samples = struct.unpack(f"<{frames}h", raw)
    count = frames * 16000 // rate
    step = rate / 16000
    # Fit a near-budget reading without cutting words or speeding it up by more than 20%.
    if fit_samples is not None and fit_samples < count <= fit_samples * 6 // 5:
        count = fit_samples
        step = frames / count
    if step == 1:
        return bytes(_mulaw(value) for value in samples)
    out = bytearray()
    for i in range(count):
        location = i * step
        lower = int(location)
        fraction = location - lower
        next_value = samples[min(lower + 1, frames - 1)]
        interpolated = round(samples[lower] * (1 - fraction) + next_value * fraction)
        out.append(_mulaw(interpolated))
    return bytes(out)
