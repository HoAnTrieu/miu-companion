#pragma once

#include <Arduino.h>
#include <ESP_I2S.h>
#include <math.h>

// INMP441 doc lap voi AudioPlayer: I2S RX rieng, khong dung chung BCLK/WS.
// INMP441 xuat 24-bit signed nam o 24 bit cao cua slot 32-bit.
class MicMeter {
 public:
  using AudioSink = void (*)(const int16_t* samples, size_t count);
  static constexpr int SCK_PIN = 32;
  static constexpr int WS_PIN = 33;
  static constexpr int SD_PIN = 35;

  static constexpr uint32_t SAMPLE_RATE = 16000;
  static constexpr size_t FRAMES_PER_READ = 128;        // 8 ms @ 16 kHz
  static constexpr size_t MAX_READS_PER_UPDATE = 3;     // toi da 24 ms audio moi vong
  static constexpr uint32_t REPORT_INTERVAL_MS = 1000;  // in RMS/Peak moi ~1 s

  explicit MicMeter(i2s_port_t port) : i2s_(port) {}

  bool begin() {
    // dout = -1: chi mo kenh RX; BCLK/WS do ESP32 (master) phat cho INMP441.
    i2s_.setPins(SCK_PIN, WS_PIN, -1, SD_PIN);
    ready_ = i2s_.begin(I2S_MODE_STD, SAMPLE_RATE, I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_STEREO);
    if (ready_) {
      port_ = i2s_.getPort();
      lastReport_ = millis();
    }
    return ready_;
  }

  bool ready() const { return ready_; }
  int port() const { return static_cast<int>(port_); }
  void setAudioSink(AudioSink sink) { sink_ = sink; }
  void startCapture() { captureActive_ = true; capturedSamples_ = 0; }
  void stopCapture() { captureActive_ = false; }
  bool capturing() const { return captureActive_; }
  uint32_t capturedSamples() const { return capturedSamples_; }

  void update(uint32_t now) {
    if (!ready_) return;
    // Doc khong cho (timeout 0) va gioi han so lan doc de khong chan OLED/audio.
    for (size_t n = 0; n < MAX_READS_PER_UPDATE; ++n) {
      uint32_t raw[FRAMES_PER_READ * 2];
      size_t bytes = 0;
      esp_err_t err = i2s_channel_read(i2s_.rxChan(), raw, sizeof(raw), &bytes, 0);
      if (bytes > 0) accumulate(raw, bytes / sizeof(uint32_t));
      if (err == ESP_ERR_TIMEOUT) break;
      if (err != ESP_OK) {
        if (!errorLogged_) {
          Serial.printf("MIC read error: %s\n", esp_err_to_name(err));
          errorLogged_ = true;
        }
        break;
      }
      if (bytes == 0) break;
    }
    if (now - lastReport_ >= REPORT_INTERVAL_MS) report(now);
  }

 private:
  static constexpr float DC_ALPHA = 0.001f;       // high-pass ~2.5 Hz tai 16 kHz
  static constexpr float BASELINE_FLOOR = 100.0f; // don vi 24-bit
  static constexpr float SOUND_DB = 6.0f;         // +6 dB so voi nen = co am thanh

  I2SClass i2s_;
  i2s_port_t port_ = I2S_NUM_AUTO;
  bool ready_ = false;
  bool errorLogged_ = false;
  bool captureActive_ = false;
  uint32_t capturedSamples_ = 0;
  AudioSink sink_ = nullptr;

  float dc_ = 0.0f;
  double sumSq_ = 0.0;
  float peak_ = 0.0f;
  uint32_t samples_ = 0;

  float baseline_ = BASELINE_FLOOR;
  bool baselineReady_ = false;
  uint32_t lastReport_ = 0;

  void accumulate(const uint32_t *raw, size_t words) {
    const size_t frames = words / 2;  // stereo: trai, phai
    int16_t captured[FRAMES_PER_READ];
    size_t capturedCount = 0;
    for (size_t i = 0; i < frames; ++i) {
      // L/R noi GND -> kenh trai. Dich phai 8 bit de lay 24-bit signed.
      const int32_t sample24 = static_cast<int32_t>(raw[i * 2]) >> 8;
      if (captureActive_ && sink_) {
        // INMP441 24-bit signal -> signed PCM16. Keep enough speech level for
        // server STT; server applies bounded normalization before recognition.
        int32_t pcm = sample24 >> 4;
        if (pcm > 32767) pcm = 32767;
        if (pcm < -32768) pcm = -32768;
        captured[capturedCount++] = static_cast<int16_t>(pcm);
        ++capturedSamples_;
      }

      dc_ += (static_cast<float>(sample24) - dc_) * DC_ALPHA;
      const float ac = static_cast<float>(sample24) - dc_;

      sumSq_ += static_cast<double>(ac) * static_cast<double>(ac);
      const float magnitude = fabsf(ac);
      if (magnitude > peak_) peak_ = magnitude;
      ++samples_;
    }
    if (capturedCount && sink_) sink_(captured, capturedCount);
  }

  void report(uint32_t now) {
    lastReport_ = now;
    if (samples_ == 0) {
      Serial.println("MIC no data (check SCK=32 / WS=33 / SD=35)");
      return;
    }

    const float rms = static_cast<float>(sqrt(sumSq_ / static_cast<double>(samples_)));
    const float peak = peak_;
    const float dbfs = 20.0f * log10f(fmaxf(rms, 1.0f) / 8388608.0f);

    // Khong hoc "nen" tu mau 0 luc mic chua co tin hieu sau khi cap nguon.
    // Neu khong, SOUND se bi ket TRUE khi mic bat dau tra mau that.
    if (!baselineReady_ && rms >= BASELINE_FLOOR * 2.0f) {
      baseline_ = rms;
      baselineReady_ = true;
    }
    const float baseDb = 20.0f * log10f(fmaxf(baseline_, BASELINE_FLOOR) / 8388608.0f);
    const float deltaDb = dbfs - baseDb;
    const bool sound = baselineReady_ && (deltaDb >= SOUND_DB) && (rms >= BASELINE_FLOOR * 2.0f);

    int bar = static_cast<int>((deltaDb + 6.0f) * 2.0f);
    if (bar < 0) bar = 0;
    if (bar > 32) bar = 32;
    char barText[33];
    for (int i = 0; i < 32; ++i) barText[i] = (i < bar) ? '#' : '.';
    barText[32] = '\0';

    Serial.printf("MIC rms=%7.0f peak=%7.0f base=%7.0f | rms=%6.1f dBFS base=%6.1f dBFS %+5.1f dB [%s] %s\n", rms, peak, baseline_, dbfs,
                  baseDb, deltaDb, barText, sound ? "SOUND" : "quiet");

    // Chi bam theo nen khi yen tinh, de tieng noi khong bi coi la nen moi.
    if (!sound) {
      baseline_ += (rms - baseline_) * 0.15f;
      if (baseline_ < BASELINE_FLOOR) baseline_ = BASELINE_FLOOR;
    }

    sumSq_ = 0.0;
    peak_ = 0.0f;
    samples_ = 0;
  }
};
