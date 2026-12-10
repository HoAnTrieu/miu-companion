#pragma once

#include <Arduino.h>
#include <Preferences.h>
#include <IRrecv.h>
#include <IRsend.h>
#include <IRutils.h>

#include "IrCodec.h"

// Pure selection/validation policy for the five slots. Kept constexpr so the
// compile-time contract test can prove that TV slots are never auto-sent.
namespace ir_policy {
constexpr uint8_t kNoSlot = 0xFF;
constexpr uint8_t kTvSlotCount = 3;
constexpr uint8_t kAcFirstSlot = 3;
constexpr uint8_t kAcLastSlot = 4;
constexpr uint8_t kSlotCount = 5;

constexpr bool isTvSlot(uint8_t slot) { return slot < kTvSlotCount; }
constexpr bool isAcSlot(uint8_t slot) {
  return slot >= kAcFirstSlot && slot <= kAcLastSlot;
}
constexpr bool isAcMarker(uint8_t marker) { return isAcSlot(marker); }

// Auto-send only when enabled, the marker is an AC slot, the slot is valid,
// and the raw count is within the bounded storage limit.
constexpr uint8_t autoBootSlot(bool enabled, uint8_t latestSlot,
                               bool slotValid, uint16_t count) {
  if (!enabled) return kNoSlot;
  if (!isAcSlot(latestSlot)) return kNoSlot;
  if (!slotValid) return kNoSlot;
  if (count == 0 || count > ir_codec::kMaxRaw) return kNoSlot;
  return latestSlot;
}
}  // namespace ir_policy

// Pure admission policy for the temporary calibrate diagnostic. Calibration
// emits a 65.535 ms continuous mark, so it is allowed only in a quiet state.
namespace ir_calibration {
constexpr bool admit(bool audioPlaying, bool probeActive, bool pendingAc,
                     bool rxPaused) {
  return !audioPlaying && !probeActive && !pendingAc && !rxPaused;
}
}  // namespace ir_calibration

// Isolated IR layer for the oled_amply_mic_trans_recei test sketch.
//
// - Receiver on GPIO16, transmitter on GPIO17. Neither pin is used by the
//   OLED (21/22), amplifier (26/25/27) or INMP441 (32/33/35).
// - The transmitter stays idle until replay(), probe(), calibrate(), or the
//   explicit boot-time AC auto-send is invoked. There is no loop-driven
//   transmit path.
// - Slots 0..2 are the original TV buttons (keys rc0..rc2). Slots 3 and 4 are
//   AC ON/OFF (keys rc3/rc4). All five use the same bounded NVS blob format.
// - The latest successfully persisted AC slot is remembered separately. On
//   boot it is sent exactly once, with RX suppressed by replay(), unless the
//   marker is invalid or auto mode is disabled.
// - txEnabled_ is an in-RAM feature gate owned by the sketch's persisted
//   ir_tx setting. It is applied BEFORE begin(), so a boot AC auto-send cannot
//   bypass it. When false, replay/probe/calibrate and the boot send are
//   refused; stored NVS slots and the ir_test "autoen" value are untouched.
// - poll() receives/logs, optionally learns, and collects the one-shot probe
//   echo. It never writes NVS except for the frame that completes an armed
//   learn request and the latest-AC marker after a successful AC save.
class IrController {
 public:
  static constexpr uint8_t RECV_PIN = 16;
  static constexpr uint8_t SEND_PIN = 17;

  static constexpr size_t SLOT_COUNT = ir_policy::kSlotCount;
  static constexpr uint8_t TV_SLOT_COUNT = ir_policy::kTvSlotCount;
  static constexpr uint8_t AC_ON_SLOT = ir_policy::kAcFirstSlot;
  static constexpr uint8_t AC_OFF_SLOT = ir_policy::kAcLastSlot;
  static constexpr uint8_t NO_SLOT = ir_policy::kNoSlot;
  static constexpr uint16_t CAPTURE_BUFFER = 512;
  static constexpr uint16_t RECV_TIMEOUT_MS = 15;  // suits TV remotes
  static constexpr uint16_t MIN_UNKNOWN_SIZE = 20;
  static constexpr uint32_t TX_FREQ_HZ = 38000;
  static constexpr uint32_t SEND_GUARD_MS = 120;
  static constexpr uint32_t CALIBRATION_GUARD_MS = 150;
  static constexpr uint32_t PROBE_WINDOW_MS = 1000;
  static constexpr size_t MAX_LINE = 48;

  struct SlotInfo {
    bool valid;
    uint16_t count;
    uint16_t protocol;
    uint16_t bits;
    uint32_t address;
    uint32_t command;
    uint64_t value;
  };

  IrController();

  bool begin();
  void poll(uint32_t now);

  bool armLearn(uint8_t slot);
  void cancelLearn();
  bool isLearning() const { return learnSlot_ >= 0; }
  int8_t learningSlot() const { return learnSlot_; }

  bool replay(uint8_t slot);
  // Diagnostic only: send one stored frame once with the receiver armed so
  // poll() can decode our own transmission. Never writes NVS and never loops.
  bool probe(uint8_t slot);
  bool isProbeActive() const { return probeActive_; }
  // Abort an active probe without transmitting. Used when the persisted ir_rx
  // gate turns off, because poll() (which normally times the window out) is no
  // longer called and its RX capture must stop.
  void cancelProbe();
  // In-RAM gate for the receiver. false stops capture at the hardware level
  // (disableIRIn detaches the timer/interrupt), not merely poll(); true re-arms
  // it. Applied before begin() so a persisted ir_rx=off never arms the receiver.
  void setRxEnabled(bool enabled);
  bool rxEnabled() const { return rxEnabled_; }
  // In-RAM gate for every transmit path (replay/probe/calibrate/boot AC send).
  // Set it from the persisted ir_tx setting before begin(). Defaults to true
  // so the standalone IR tests and other callers keep their old behavior.
  void setTxEnabled(bool enabled) { txEnabled_ = enabled; }
  bool txEnabled() const { return txEnabled_; }
  // Temporary diagnostic: IRsend::calibrate(38 kHz) emits one 65.535 ms
  // continuous mark, suppresses RX, and changes periodOffset for this session
  // only. It is never called at boot and never writes NVS. Callers must apply
  // ir_calibration::admit() for audio/pending-AC; this also rejects probe,
  // RX-paused, and not-ready states.
  bool calibrate();
  bool isRxPaused() const { return rxPaused_; }
  void listStored(Print &out) const;
  bool slotInfo(uint8_t slot, SlotInfo &out) const;

  // Persisted safety switch for the one-shot AC boot transmission.
  bool setAutoBoot(bool enabled);
  bool autoBootEnabled() const { return autoEnabled_; }
  uint8_t latestAcSlot() const { return latestAcSlot_; }
  void printAutoStatus(Print &out) const;

  bool ready() const { return ready_; }
  bool storeAvailable() const { return prefsOk_; }

 private:
  struct Slot {
    uint16_t raw[ir_codec::kMaxRaw];
    SlotInfo info;
  };

  IRrecv receiver_;
  IRsend sender_;
  Preferences prefs_;
  Slot slots_[SLOT_COUNT];
  int8_t learnSlot_ = -1;
  bool rxPaused_ = false;
  bool ready_ = false;
  bool prefsOk_ = false;
  bool probeActive_ = false;
  bool probeVerdictLogged_ = false;
  bool txEnabled_ = true;
  bool rxEnabled_ = true;
  bool autoEnabled_ = true;
  uint8_t probeSlot_ = 0;
  uint8_t latestAcSlot_ = ir_policy::kNoSlot;
  uint32_t probeStartedAt_ = 0;
  uint32_t resumeAt_ = 0;
  uint16_t rawScratch_[ir_codec::kMaxRaw];
  uint8_t blobScratch_[ir_codec::kMaxBlobSize];

  static const char *keyFor(uint8_t slot);
  static const char *slotRole(uint8_t slot);
  bool loadSlot(uint8_t slot);
  void loadAll();
  void loadLatestAcSlot();
  void loadAutoEnabled();
  bool saveSlot(uint8_t slot, const uint16_t *raw, uint16_t count,
                const ir_codec::BlobInfo &info);
  bool saveLatestAcSlot(uint8_t slot);
  void autoReplayOnBoot();
  void logResult(const decode_results &results, decode_type_t type,
                 bool hasAc, uint64_t value, uint32_t address,
                 uint32_t command, uint16_t correctedLen, uint16_t copiedLen,
                 bool rawCopied);
  void logProbeVerdict(const decode_results &results, decode_type_t type,
                       bool hasAc, uint64_t value, uint32_t address,
                       uint32_t command, uint16_t correctedLen);
};
