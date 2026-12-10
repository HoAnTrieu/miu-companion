#pragma once

#include <Arduino.h>
#include <ESP_I2S.h>

class ReplyAudio;

// Chi phat I2S; khong su dung microphone hay Wi-Fi.
class AudioPlayer {
 public:
  static constexpr int BCLK_PIN = 26;
  static constexpr int WS_PIN = 25;
  static constexpr int DATA_PIN = 27;

  bool begin();
  void playTone();
  void playListenStartCue();
  void playListenStopCue();
  void playErrorCue();
  void playGreeting();
  void playLoadTest();
  void playReply(const ReplyAudio& reply);
  void stopReply();
  void update();
  bool isPlaying() const { return mode_ != IDLE; }
  bool ready() const { return ready_; }

 private:
  enum Mode : uint8_t { IDLE, TONE, LISTEN_START, LISTEN_STOP, ERROR_CUE, GREETING, LOAD_TEST, REPLY };
  I2SClass i2s_;
  Mode mode_ = IDLE;
  bool ready_ = false;
  uint32_t position_ = 0;
  const ReplyAudio* reply_ = nullptr;
  static int16_t decodeMulaw(uint8_t value);
};
