"""Optional live service check; run via `docker exec -i ... python -`."""
from lab import synthesize_voice
from speech_codec import wav_to_mulaw_16k

if __name__ == "__main__":
    wav = synthesize_voice({"text": "Xin chào anh, em là Miu."}, "http://tts:8001")
    pcm = wav_to_mulaw_16k(wav)
    print(f"tts_wav_bytes={len(wav)} mulaw_samples={len(pcm)}")
    assert 1600 <= len(pcm) <= 320000
