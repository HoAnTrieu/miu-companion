#pragma once
#include <Arduino.h>
#include <WiFi.h>
#include <freertos/FreeRTOS.h>
#include <freertos/portmacro.h>
#include "ReplyAudio.h"
#include "oled_amply/AudioPlayer.h"

// Network task stages the entire reply; only loop() ever touches AudioPlayer.
class ReplyPlayer {
 public:
  void start(const String& host, const String& session);
  void cancel(AudioPlayer& audio);
  void update(AudioPlayer& audio, bool listening);

 private:
  struct Job { ReplyPlayer* owner; String host; String session; uint32_t generation; };
  static void task(void* context);
  static ReplyAudio* download(const Job& job);
  bool current(uint32_t generation);
  portMUX_TYPE mux_ = portMUX_INITIALIZER_UNLOCKED;
  uint32_t generation_ = 0;
  ReplyAudio* prepared_ = nullptr; // Passed from worker to loop under mux_.
  ReplyAudio* playing_ = nullptr;  // Owned exclusively by loop().
  bool failed_ = false;
};
