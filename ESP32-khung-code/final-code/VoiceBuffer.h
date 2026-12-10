#pragma once

#include <stddef.h>
#include <stdint.h>

// Pure, bounded 8 kHz G.711 μ-law capture buffer (I2S supplies 16 kHz PCM16).
class VoiceBuffer {
 public:
  static constexpr size_t kMaxBytes = 8000 * 8;

  bool start() {
    if (recording_ || pending_) return false;
    size_ = 0;
    hasFirst_ = false;
    recording_ = true;
    return true;
  }

  // Returns true only when the 8-second limit is reached.
  bool append(const int16_t* samples, size_t count) {
    if (!recording_ || !samples) return false;
    for (size_t i = 0; i < count; ++i) {
      if (!hasFirst_) {
        first_ = samples[i];
        hasFirst_ = true;
        continue;
      }
      const int32_t average =
          (static_cast<int32_t>(first_) + samples[i]) / 2;
      hasFirst_ = false;
      bytes_[size_++] = mulaw(static_cast<int16_t>(average));
      if (size_ == kMaxBytes) {
        stop();
        return true;
      }
    }
    return false;
  }

  void stop() {
    if (!recording_) return;
    recording_ = false;
    hasFirst_ = false;
    pending_ = size_ != 0;
  }
  void release() { pending_ = false; recording_ = false; size_ = 0; }
  bool recording() const { return recording_; }
  bool pending() const { return pending_; }
  size_t size() const { return size_; }
  const uint8_t* data() const { return bytes_; }

 private:
  static uint8_t mulaw(int16_t pcm) {
    int32_t magnitude = pcm;
    uint8_t mask = 0xff;
    if (magnitude < 0) {
      magnitude = -magnitude;
      mask = 0x7f;
    }
    if (magnitude > 32635) magnitude = 32635;
    magnitude += 132;
    uint8_t segment = 0;
    while (segment < 7 && magnitude > (255 << segment)) ++segment;
    const uint8_t compressed =
        static_cast<uint8_t>((segment << 4) | ((magnitude >> (segment + 3)) & 15));
    return compressed ^ mask;
  }

  uint8_t bytes_[kMaxBytes]{};
  size_t size_ = 0;
  int16_t first_ = 0;
  bool hasFirst_ = false;
  bool recording_ = false;
  bool pending_ = false;
};
