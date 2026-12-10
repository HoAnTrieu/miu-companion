#include "AudioPlayer.h"
#include "GreetingData.h"
#include "../ReplyAudio.h"

namespace {
int16_t amplified(int16_t sample, int gain) {
  const int32_t value = static_cast<int32_t>(sample) * gain;
  if (value > 32767) return 32767;
  if (value < -32768) return -32768;
  return static_cast<int16_t>(value);
}
}

bool AudioPlayer::begin() {
  i2s_.setPins(BCLK_PIN, WS_PIN, DATA_PIN);
  ready_ = i2s_.begin(I2S_MODE_STD, 16000, I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_STEREO);
  return ready_;
}

void AudioPlayer::playTone() {
  if (!ready_) return;
  position_ = 0;
  mode_ = TONE;
}

void AudioPlayer::playListenStartCue() {
  if (!ready_) return;
  position_ = 0;
  mode_ = LISTEN_START;
}

void AudioPlayer::playListenStopCue() {
  if (!ready_) return;
  position_ = 0;
  mode_ = LISTEN_STOP;
}

void AudioPlayer::playErrorCue() {
  if (!ready_) return;
  position_ = 0;
  mode_ = ERROR_CUE;
}

void AudioPlayer::playGreeting() {
  if (!ready_) return;
  position_ = 0;
  mode_ = GREETING;
}

void AudioPlayer::playLoadTest() {
  if (!ready_) return;
  position_ = 0;
  mode_ = LOAD_TEST;
}

void AudioPlayer::playReply(const ReplyAudio& reply) {
  if (!ready_) return;
  reply_ = &reply;
  position_ = 0;
  mode_ = REPLY;
}

void AudioPlayer::stopReply() {
  if (mode_ == REPLY) mode_ = IDLE;
  reply_ = nullptr;
}

int16_t AudioPlayer::decodeMulaw(uint8_t value) {
  value = ~value;
  int sample = (((value & 0x0F) << 3) + 132) << ((value >> 4) & 7);
  sample -= 132;
  return (value & 0x80) ? -sample : sample;
}

void AudioPlayer::update() {
  if (!ready_ || mode_ == IDLE) return;
  // 160 frames = 10 ms. I2S DMA cho phep Face Engine tiep tuc update moi vong.
  int16_t stereo[160 * 2];
  size_t frames = 0;
  for (; frames < 160; ++frames) {
    int16_t sample = 0;
    if (mode_ == TONE) {
      if (position_ >= 6400) break; // 400 ms, 440 Hz
      // Tam giac nhe: khong can tinh sin(), tan so xap xi 440 Hz.
      const uint32_t phase = (position_ * 440UL * 256UL / 16000UL) & 255;
      int32_t triangle = phase < 128 ? static_cast<int32_t>(phase) : 255 - phase;
      // Keep the cue short but clearly above the DAC/amplifier noise floor.
      sample = static_cast<int16_t>((triangle - 64) * 120);
    } else if (mode_ == LISTEN_START || mode_ == LISTEN_STOP || mode_ == ERROR_CUE) {
      const uint32_t duration = mode_ == ERROR_CUE ? 9600UL : 3200UL;
      if (position_ >= duration) break;
      const uint32_t note = position_ / 1600UL;
      const uint32_t local = position_ % 1600UL;
      const uint32_t frequency = mode_ == ERROR_CUE ?
          (note == 1 ? 440UL : 660UL) : mode_ == LISTEN_START
          ? (note == 0 ? 660UL : 880UL) : 440UL;
      const uint32_t phase = (local * frequency * 256UL / 16000UL) & 255;
      int32_t triangle = phase < 128 ? static_cast<int32_t>(phase) : 255 - phase;
      if (mode_ == LISTEN_STOP || (mode_ == ERROR_CUE && note == 1)) triangle = 127 - triangle;
      sample = static_cast<int16_t>((triangle - 64) * 150);
    } else if (mode_ == REPLY) {
      if (position_ >= reply_->size()) break;
      sample = amplified(decodeMulaw(reply_->sample(position_)), 3);
    } else {
      uint32_t total = mode_ == LOAD_TEST ? GREETING_SAMPLE_COUNT * 4UL : GREETING_SAMPLE_COUNT;
      if (position_ >= total) break;
      // GreetingData is mastered conservatively; boost with saturation.
      sample = amplified(decodeMulaw(GREETING_MULAW[position_ % GREETING_SAMPLE_COUNT]), 3);
    }
    // Apply 2/3 output amplitude after the per-sound gain, to both channels.
    const int16_t output = static_cast<int16_t>((static_cast<int32_t>(sample) * 2) / 3);
    stereo[frames * 2] = output;
    stereo[frames * 2 + 1] = output;
    ++position_;
  }
  if (frames && i2s_.write(stereo, frames * sizeof(int16_t) * 2) != frames * sizeof(int16_t) * 2) {
    Serial.println("I2S write error");
    mode_ = IDLE;
  }
  if (frames < 160) mode_ = IDLE;
}
