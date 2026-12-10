#include "IrController.h"

#include <cstring>

namespace {
constexpr char kLatestAcKey[] = "aclast";
constexpr char kAutoBootKey[] = "autoen";
}  // namespace

IrController::IrController()
    : receiver_(RECV_PIN, CAPTURE_BUFFER, RECV_TIMEOUT_MS, false),
      sender_(SEND_PIN) {
  memset(slots_, 0, sizeof(slots_));
  memset(rawScratch_, 0, sizeof(rawScratch_));
}

bool IrController::begin() {
  // Output pin stays idle until an explicit command; no boot transmission.
  sender_.begin();
  if (rxEnabled_) {
    receiver_.enableIRIn();
  } else {
    Serial.println(
        "IR RX: disabled at boot by settings; receiver timer/IRQ not armed");
  }
#if DECODE_HASH
  receiver_.setUnknownThreshold(MIN_UNKNOWN_SIZE);
#endif
  receiver_.setTolerance(kTolerance);

  prefsOk_ = prefs_.begin("ir_test", false);
  if (prefsOk_) {
    loadAll();
    loadLatestAcSlot();
    loadAutoEnabled();
  } else {
    Serial.println("IR NVS: begin failed; learning/replay/auto disabled");
  }

  ready_ = true;
  Serial.printf(
      "IR ready: RX=GPIO%u (%s, buffer=%u, timeout=%ums), TX=GPIO%u idle\n",
      static_cast<unsigned>(RECV_PIN),
      rxEnabled_ ? "armed" : "disabled by settings",
      static_cast<unsigned>(CAPTURE_BUFFER),
      static_cast<unsigned>(RECV_TIMEOUT_MS),
      static_cast<unsigned>(SEND_PIN));
  Serial.println(
      "IR TX warning: 3.3V module only as wired; LED current and carrier "
        "behavior are unknown. No IR is sent without an explicit command.");
  Serial.println(
      "IR scope: TV slots 0..2 (rc0..rc2) and AC slots 3/4 (rc3/rc4). Stored "
      "frames are replayed as raw timing at 38 kHz; unknown protocols use the "
      "same assumption.");

  // Preserve learned slots in NVS, but never replay them automatically.
  return ready_;
}

void IrController::poll(uint32_t now) {
  if (!rxEnabled_) return;
  if (rxPaused_) {
    if (static_cast<int32_t>(now - resumeAt_) >= 0) {
      receiver_.resume();
      rxPaused_ = false;
    }
    return;
  }

  decode_results results;
  if (!receiver_.decode(&results)) {
    // Probe timeout is non-blocking and only reported once.
    if (probeActive_ &&
        static_cast<int32_t>(millis() - probeStartedAt_) >=
            static_cast<int32_t>(PROBE_WINDOW_MS)) {
      Serial.printf(
          "IR PROBE: timeout slot=%u after %ums, no valid RX decode; receiver "
          "stays armed. Check TX orientation/current, aim 10-30 cm; a close "
          "optical path can saturate the receiver.\n",
          static_cast<unsigned>(probeSlot_),
          static_cast<unsigned>(PROBE_WINDOW_MS));
      probeActive_ = false;
    }
    return;
  }

  const bool probeFrame = probeActive_;
  const decode_type_t type = results.decode_type;
  const bool hasAc = hasACState(type);
  uint64_t value = 0;
  uint32_t address = 0;
  uint32_t command = 0;
  if (!hasAc) {  // Never read the union's AC state.
    value = results.value;
    address = results.address;
    command = results.command;
  }

  // Copy the raw timings BEFORE resume(): the library reuses rawbuf.
  const uint16_t correctedLen = getCorrectedRawLength(&results);
  uint16_t *raw = resultToRawArray(&results);
  uint16_t copiedLen = 0;
  bool rawCopied = false;
  if (raw != nullptr && correctedLen > 0) {
    copiedLen = (correctedLen > ir_codec::kMaxRaw)
                    ? static_cast<uint16_t>(ir_codec::kMaxRaw)
                    : correctedLen;
    memcpy(rawScratch_, raw, static_cast<size_t>(copiedLen) * sizeof(uint16_t));
    rawCopied = true;
  }
  delete[] raw;
  receiver_.resume();

  logResult(results, type, hasAc, value, address, command, correctedLen,
            copiedLen, rawCopied);

  if (probeFrame && !probeVerdictLogged_) {
    const bool valid = !results.repeat && !results.overflow &&
                       rawCopied && copiedLen > 0 &&
                       correctedLen <= ir_codec::kMaxRaw;
    const uint32_t elapsed = millis() - probeStartedAt_;
    if (valid && static_cast<int32_t>(elapsed) <=
                     static_cast<int32_t>(PROBE_WINDOW_MS)) {
      logProbeVerdict(results, type, hasAc, value, address, command,
                      correctedLen);
      probeVerdictLogged_ = true;
      probeActive_ = false;
    } else if (!valid) {
      Serial.printf(
          "IR PROBE: frame ignored for verdict (repeat=%u overflow=%u "
          "empty=%u); still listening\n",
          static_cast<unsigned>(results.repeat),
          static_cast<unsigned>(results.overflow),
          static_cast<unsigned>(!rawCopied || copiedLen == 0));
    }
  }

  if (probeFrame) {
    // A probe is diagnostic only: never write NVS for any frame captured
    // while its window is active.
    Serial.printf("IR PROBE: diagnostic frame not stored%s\n",
                  learnSlot_ >= 0 ? " (learn remains armed)" : "");
  } else if (learnSlot_ >= 0) {
    if (results.repeat) {
      Serial.println("IR learn: repeat frame ignored; press the button once");
      return;
    }
    if (results.overflow) {
      Serial.println("IR learn: overflow capture ignored; aim closer and retry");
      return;
    }
    if (!rawCopied || copiedLen == 0) {
      Serial.println("IR learn: empty capture ignored");
      return;
    }
    if (correctedLen > ir_codec::kMaxRaw) {
      Serial.printf("IR learn: capture too long (%u > %u) ignored\n",
                    static_cast<unsigned>(correctedLen),
                    static_cast<unsigned>(ir_codec::kMaxRaw));
      return;
    }

    ir_codec::BlobInfo info{};
    info.rawCount = copiedLen;
    info.protocol = static_cast<uint16_t>(static_cast<int16_t>(type));
    info.bits = results.bits;
    info.address = address;
    info.command = command;
    info.value = value;

    if (saveSlot(static_cast<uint8_t>(learnSlot_), rawScratch_, copiedLen,
                 info)) {
      const uint8_t savedSlot = static_cast<uint8_t>(learnSlot_);
      Serial.printf("IR learn: slot %u saved (%u timings)\n",
                    static_cast<unsigned>(savedSlot),
                    static_cast<unsigned>(copiedLen));
      if (ir_policy::isAcSlot(savedSlot)) {
        if (!hasAc) {
          Serial.println(
              "IR AC: note: decoder did not report an AC protocol; slot is "
              "stored as user-designated AC raw");
        }
        if (saveLatestAcSlot(savedSlot)) {
          Serial.printf(
              "IR AC: slot %u is latest; boot auto marker persisted (no TX "
              "now, only next boot/reset)\n",
              static_cast<unsigned>(savedSlot));
        } else {
          Serial.printf(
              "IR AC: slot %u saved but latest marker FAILED; boot auto "
              "disabled until a later successful AC learn\n",
              static_cast<unsigned>(savedSlot));
        }
      }
      learnSlot_ = -1;
    } else {
      Serial.printf("IR learn: slot %d save FAILED\n", learnSlot_);
    }
  }

  if (probeActive_ &&
      static_cast<int32_t>(millis() - probeStartedAt_) >=
          static_cast<int32_t>(PROBE_WINDOW_MS)) {
    Serial.printf(
        "IR PROBE: timeout slot=%u after %ums, no valid RX decode; receiver "
        "stays armed. Check TX orientation/current, aim 10-30 cm; a close "
        "optical path can saturate the receiver.\n",
        static_cast<unsigned>(probeSlot_),
        static_cast<unsigned>(PROBE_WINDOW_MS));
    probeActive_ = false;
  }
}

bool IrController::armLearn(uint8_t slot) {
  if (slot >= SLOT_COUNT) return false;
  learnSlot_ = static_cast<int8_t>(slot);
  if (ir_policy::isAcSlot(slot)) {
    Serial.printf(
        "IR learn: AC slot %u (%s) armed; press ONE AC remote button once "
        "(repeat frames are skipped; no TX happens on learn)\n",
        static_cast<unsigned>(slot), slotRole(slot));
  } else {
    Serial.printf(
        "IR learn: TV slot %u armed; press ONE TV remote button (repeat "
        "frames are skipped)\n",
        static_cast<unsigned>(slot));
  }
  return true;
}

void IrController::cancelLearn() {
  if (learnSlot_ >= 0) {
    Serial.printf("IR learn: slot %d canceled\n", learnSlot_);
  }
  learnSlot_ = -1;
}

void IrController::cancelProbe() {
  if (probeActive_) {
    Serial.printf("IR PROBE: canceled while slot=%u (ir_rx gate off)\n",
                  static_cast<unsigned>(probeSlot_));
  }
  probeActive_ = false;
  probeVerdictLogged_ = false;
}

void IrController::setRxEnabled(bool enabled) {
  if (enabled == rxEnabled_) {
    if (!enabled) {
      probeActive_ = false;
      probeVerdictLogged_ = false;
    }
    return;
  }
  if (!ready_) {
    // Before begin(): record the desired state; begin() arms accordingly.
    rxEnabled_ = enabled;
    return;
  }
  if (enabled) {
    receiver_.enableIRIn();
    receiver_.setTolerance(kTolerance);
    rxPaused_ = false;
    rxEnabled_ = true;
    Serial.println("IR RX: receiver armed (capture enabled)");
    return;
  }

  // disableIRIn() detaches the timer and the GPIO interrupt, so no frame is
  // captured at all while ir_rx is off (poll() is also skipped by the sketch).
  receiver_.disableIRIn();
  rxPaused_ = false;
  rxEnabled_ = false;
  probeActive_ = false;
  probeVerdictLogged_ = false;
  Serial.println(
      "IR RX: receiver disabled (timer/IRQ detached; capture stopped)");
}

bool IrController::replay(uint8_t slot) {
  if (!txEnabled_) {
    Serial.println(
        "IR TX: disabled by settings; replay blocked (no NVS change)");
    return false;
  }
  if (slot >= SLOT_COUNT) return false;
  if (!slots_[slot].info.valid || slots_[slot].info.count == 0) {
    Serial.printf("IR replay: slot %u is empty\n", static_cast<unsigned>(slot));
    return false;
  }
  if (probeActive_) {
    Serial.println("IR PROBE: canceled by replay");
    probeActive_ = false;
  }

  const uint16_t count = slots_[slot].info.count;
  // Pause reception so our own transmission is not captured, then resume
  // from poll() after a millis-based cooldown (no delay()). If the receiver is
  // already disabled by the ir_rx gate there is nothing to pause/resume.
  if (rxEnabled_) {
    receiver_.pause();
    rxPaused_ = true;
  }
  sender_.sendRaw(slots_[slot].raw, count, TX_FREQ_HZ);
  resumeAt_ = millis() + SEND_GUARD_MS;

  Serial.printf(
      "IR replay: slot %u sent %u timings at %u Hz (raw, no protocol encode)\n",
      static_cast<unsigned>(slot), static_cast<unsigned>(count),
      static_cast<unsigned>(TX_FREQ_HZ));
  return true;
}

bool IrController::probe(uint8_t slot) {
  if (!txEnabled_) {
    Serial.println(
        "IR TX: disabled by settings; probe blocked (no NVS change)");
    return false;
  }
  if (!rxEnabled_) {
    Serial.println(
        "IR RX: disabled by settings; probe needs capture (enable ir_rx)");
    return false;
  }
  if (slot >= SLOT_COUNT) return false;
  if (probeActive_) {
    Serial.printf("IR PROBE: busy on slot %u; wait for verdict/timeout\n",
                  static_cast<unsigned>(probeSlot_));
    return false;
  }
  if (!slots_[slot].info.valid || slots_[slot].info.count == 0) {
    Serial.printf("IR PROBE: slot %u is empty\n", static_cast<unsigned>(slot));
    return false;
  }

  // A probe is diagnostic only: disarm learning so a captured probe frame
  // can never be written to NVS (even a late echo after the window).
  if (learnSlot_ >= 0) {
    Serial.println("IR PROBE: learn disarmed so probe cannot write NVS");
    learnSlot_ = -1;
  }

  const SlotInfo &expected = slots_[slot].info;
  const decode_type_t expectedType =
      static_cast<decode_type_t>(static_cast<int16_t>(expected.protocol));
  Serial.printf(
      "IR PROBE: slot=%u expected type=%s(%d) bits=%u raw=%u addr=0x%08lX "
      "cmd=0x%08lX value=0x%016llX\n",
      static_cast<unsigned>(slot), typeToString(expectedType).c_str(),
      static_cast<int>(expectedType), static_cast<unsigned>(expected.bits),
      static_cast<unsigned>(expected.count),
      static_cast<unsigned long>(expected.address),
      static_cast<unsigned long>(expected.command),
      static_cast<unsigned long long>(expected.value));

  // Flush any stale/partial frame, then leave RX armed for the whole TX.
  // This deliberately does NOT use replay()'s pause path.
  receiver_.pause();
  receiver_.resume();
  rxPaused_ = false;

  probeSlot_ = slot;
  probeVerdictLogged_ = false;
  probeActive_ = true;
  probeStartedAt_ = millis();

  Serial.println(
      "IR PROBE: RX flushed and armed; sending ONE stored frame at 38 kHz "
      "now (blocking sendRaw, receiver timeout 15 ms)");
  sender_.sendRaw(slots_[slot].raw, expected.count, TX_FREQ_HZ);
  probeStartedAt_ = millis();

  Serial.printf(
      "IR PROBE: TX done; RX GPIO%u armed, waiting up to %ums for one valid "
      "decode. Aim 10-30 cm; a close optical path can saturate the receiver.\n",
      static_cast<unsigned>(RECV_PIN),
      static_cast<unsigned>(PROBE_WINDOW_MS));
  return true;
}

bool IrController::calibrate() {
  if (!txEnabled_) {
    Serial.println(
        "IR CAL: rejected; IR TX disabled by settings (enable ir_tx first)");
    return false;
  }
  if (!ready_) {
    Serial.println("IR CAL: rejected; controller not ready");
    return false;
  }
  if (probeActive_) {
    Serial.println("IR CAL: rejected; probe window is active");
    return false;
  }
  if (rxPaused_) {
    Serial.println("IR CAL: rejected; RX pause/cooldown is active");
    return false;
  }

  if (rxEnabled_) {
    receiver_.pause();
    rxPaused_ = true;
  }
  Serial.printf(
      "IR CAL: RX suppressed; emitting one 65.535 ms continuous mark at %u Hz "
      "(temporary diagnostic, no NVS)\n",
      static_cast<unsigned>(TX_FREQ_HZ));
  const int8_t offset = sender_.calibrate(TX_FREQ_HZ);
  // calibrate()'s mark path finishes with the LED off; no extra public API
  // is needed to force the sender idle here.
  resumeAt_ = millis() + CALIBRATION_GUARD_MS;
  Serial.printf(
      "IR CAL: periodOffset=%d us applied for this session only; sender idle; "
      "RX resumes after >=%ums\n",
      static_cast<int>(offset),
      static_cast<unsigned>(CALIBRATION_GUARD_MS));
  Serial.println(
      "IR CAL safety: 65.535 ms continuous IR mark emitted once; keep emitters "
      "away from eyes/optical receivers, no auto-repeat, no boot invocation");
  return true;
}

void IrController::listStored(Print &out) const {
  out.println("IR slots (NVS namespace ir_test, keys rc0..rc4):");
  for (uint8_t i = 0; i < SLOT_COUNT; ++i) {
    const char *role = slotRole(i);
    if (!slots_[i].info.valid) {
      out.printf("  [%u] %-6s empty\n", static_cast<unsigned>(i), role);
      continue;
    }
    const SlotInfo &s = slots_[i].info;
    const decode_type_t proto =
        static_cast<decode_type_t>(static_cast<int16_t>(s.protocol));
    out.printf("  [%u] %-6s %s bits=%u raw=%u addr=0x%08lX cmd=0x%08lX\n",
               static_cast<unsigned>(i), role, typeToString(proto).c_str(),
               static_cast<unsigned>(s.bits), static_cast<unsigned>(s.count),
               static_cast<unsigned long>(s.address),
               static_cast<unsigned long>(s.command));
  }
  if (latestAcSlot_ == NO_SLOT) {
    out.println("  latest AC: none/invalid");
  } else {
    out.printf("  latest AC: slot %u (%s)\n",
               static_cast<unsigned>(latestAcSlot_), slotRole(latestAcSlot_));
  }
  if (learnSlot_ >= 0) {
    out.printf("  learning: slot %d armed\n", learnSlot_);
  }
  printAutoStatus(out);
}

bool IrController::slotInfo(uint8_t slot, SlotInfo &out) const {
  if (slot >= SLOT_COUNT) return false;
  out = slots_[slot].info;
  return out.valid;
}

const char *IrController::slotRole(uint8_t slot) {
  if (slot == AC_ON_SLOT) return "AC ON";
  if (slot == AC_OFF_SLOT) return "AC OFF";
  if (ir_policy::isTvSlot(slot)) return "TV";
  return "?";
}

const char *IrController::keyFor(uint8_t slot) {
  switch (slot) {
    case 0:
      return "rc0";
    case 1:
      return "rc1";
    case 2:
      return "rc2";
    case 3:
      return "rc3";
    case 4:
      return "rc4";
    default:
      return "rc0";
  }
}

bool IrController::loadSlot(uint8_t slot) {
  const char *key = keyFor(slot);
  if (!prefs_.isKey(key)) return false;

  const size_t len = prefs_.getBytesLength(key);
  if (len < ir_codec::kHeaderSize || len > ir_codec::kMaxBlobSize) {
    Serial.printf("IR NVS: slot %u bad blob length %u\n",
                  static_cast<unsigned>(slot), static_cast<unsigned>(len));
    return false;
  }

  const size_t got = prefs_.getBytes(key, blobScratch_, len);
  if (got != len) {
    Serial.printf("IR NVS: slot %u read %u/%u bytes\n",
                  static_cast<unsigned>(slot), static_cast<unsigned>(got),
                  static_cast<unsigned>(len));
    return false;
  }

  ir_codec::BlobInfo info{};
  if (!ir_codec::unpackBlob(blobScratch_, got, slots_[slot].raw,
                            ir_codec::kMaxRaw, &info)) {
    Serial.printf("IR NVS: slot %u rejected (version/length/CRC)\n",
                  static_cast<unsigned>(slot));
    return false;
  }

  slots_[slot].info.valid = true;
  slots_[slot].info.count = info.rawCount;
  slots_[slot].info.protocol = info.protocol;
  slots_[slot].info.bits = info.bits;
  slots_[slot].info.address = info.address;
  slots_[slot].info.command = info.command;
  slots_[slot].info.value = info.value;
  return true;
}

void IrController::loadAll() {
  for (uint8_t i = 0; i < SLOT_COUNT; ++i) {
    const char *key = keyFor(i);
    const char *role = slotRole(i);
    if (loadSlot(i)) {
      const SlotInfo &s = slots_[i].info;
      Serial.printf(
          "IR NVS: slot %u (%s) loaded (%s, %u timings, %u bytes) - survives "
          "reboot\n",
          static_cast<unsigned>(i), role,
          typeToString(static_cast<decode_type_t>(
                           static_cast<int16_t>(s.protocol)))
              .c_str(),
          static_cast<unsigned>(s.count),
          static_cast<unsigned>(prefs_.getBytesLength(key)));
    } else if (prefs_.isKey(key)) {
      Serial.printf(
          "IR NVS: slot %u (%s) has invalid data; treated as empty\n",
          static_cast<unsigned>(i), role);
    } else {
      Serial.printf("IR NVS: slot %u (%s) empty\n", static_cast<unsigned>(i),
                    role);
    }
  }
}

void IrController::loadLatestAcSlot() {
  latestAcSlot_ = NO_SLOT;
  if (!prefsOk_) return;
  if (!prefs_.isKey(kLatestAcKey)) {
    Serial.println("IR NVS: no latest AC marker; boot auto-send skipped");
    return;
  }

  const uint8_t marker = prefs_.getUChar(kLatestAcKey, NO_SLOT);
  if (!ir_policy::isAcMarker(marker)) {
    Serial.printf(
        "IR NVS: latest AC marker %u is not slot 3/4; boot auto-send skipped\n",
        static_cast<unsigned>(marker));
    return;
  }
  if (!slots_[marker].info.valid || slots_[marker].info.count == 0 ||
      slots_[marker].info.count > ir_codec::kMaxRaw) {
    Serial.printf(
        "IR NVS: latest AC marker slot %u has no valid capture; boot auto-send "
        "skipped\n",
        static_cast<unsigned>(marker));
    return;
  }
  latestAcSlot_ = marker;
  Serial.printf("IR NVS: latest AC slot %u (%s) validated for boot selection\n",
                static_cast<unsigned>(marker), slotRole(marker));
}

void IrController::loadAutoEnabled() {
  autoEnabled_ = true;  // safe default; no TX without a valid AC marker
  if (!prefsOk_ || !prefs_.isKey(kAutoBootKey)) return;
  autoEnabled_ = prefs_.getUChar(kAutoBootKey, 1) != 0;
}

bool IrController::saveLatestAcSlot(uint8_t slot) {
  if (!prefsOk_ || !ir_policy::isAcSlot(slot)) return false;
  const size_t written = prefs_.putUChar(kLatestAcKey, slot);
  if (written != 1) {
    latestAcSlot_ = NO_SLOT;
    if (!prefs_.remove(kLatestAcKey)) {
      Serial.println(
          "IR NVS: WARN could not clear old latest AC marker after write "
          "failure");
    }
    Serial.printf("IR NVS: latest AC marker write failed for slot %u\n",
                  static_cast<unsigned>(slot));
    return false;
  }
  latestAcSlot_ = slot;
  return true;
}

bool IrController::setAutoBoot(bool enabled) {
  autoEnabled_ = enabled;
  if (!prefsOk_) {
    Serial.println("IR AUTO: NVS unavailable; setting is RAM-only");
    return false;
  }
  const size_t written = prefs_.putUChar(kAutoBootKey, enabled ? 1 : 0);
  if (written != 1) {
    Serial.println("IR AUTO: persist FAILED; current session changed only");
    return false;
  }
  Serial.printf("IR AUTO: legacy flag %s (persisted; boot TX disabled in this build)\n",
                 enabled ? "enabled" : "disabled");
  return true;
}

void IrController::printAutoStatus(Print &out) const {
  out.printf("  legacy auto flag: %s (boot TX disabled); latest AC: ",
              autoEnabled_ ? "enabled" : "disabled");
  if (latestAcSlot_ == NO_SLOT) {
    out.println("none/invalid (no TX)");
  } else {
    out.printf("slot %u (%s)\n", static_cast<unsigned>(latestAcSlot_),
               slotRole(latestAcSlot_));
  }
  out.println("  Only an explicit replay/probe command can transmit IR.");
}

void IrController::autoReplayOnBoot() {
  if (!txEnabled_) {
    Serial.println(
        "IR AUTO: IR TX disabled by settings (ir_tx=off); skip boot TX, "
        "stored slots and autoen unchanged");
    return;
  }
  const bool slotValid =
      latestAcSlot_ < SLOT_COUNT && slots_[latestAcSlot_].info.valid;
  const uint16_t count = slotValid ? slots_[latestAcSlot_].info.count : 0;
  const uint8_t selected =
      ir_policy::autoBootSlot(autoEnabled_, latestAcSlot_, slotValid, count);

  if (!autoEnabled_) {
    Serial.println("IR AUTO: disabled; skip boot TX");
    return;
  }
  if (selected == NO_SLOT) {
    if (latestAcSlot_ == NO_SLOT) {
      Serial.println(
          "IR AUTO: no valid learned AC slot; skip boot TX (no AC code sent)");
    } else {
      Serial.printf(
          "IR AUTO: latest AC slot %u invalid; skip boot TX\n",
          static_cast<unsigned>(latestAcSlot_));
    }
    return;
  }

  Serial.printf(
      "IR AUTO: enabled; sending slot %u (%s) exactly once at boot/reset, "
      "receiver suppressed by replay\n",
      static_cast<unsigned>(selected), slotRole(selected));
  if (replay(selected)) {
    Serial.printf(
        "IR AUTO: TX issued for slot %u once; no further automatic TX until "
        "next boot/reset\n",
        static_cast<unsigned>(selected));
  } else {
    Serial.printf("IR AUTO: send skipped/failed for slot %u\n",
                  static_cast<unsigned>(selected));
  }
}

bool IrController::saveSlot(uint8_t slot, const uint16_t *raw, uint16_t count,
                            const ir_codec::BlobInfo &info) {
  if (!prefsOk_ || slot >= SLOT_COUNT) return false;

  size_t len = 0;
  if (!ir_codec::packBlob(raw, count, info, blobScratch_, sizeof(blobScratch_),
                          &len)) {
    Serial.println("IR NVS: pack rejected");
    return false;
  }

  const size_t written = prefs_.putBytes(keyFor(slot), blobScratch_, len);
  if (written != len) {
    Serial.printf("IR NVS: putBytes wrote %u/%u bytes\n",
                  static_cast<unsigned>(written), static_cast<unsigned>(len));
    return false;
  }

  memcpy(slots_[slot].raw, raw, static_cast<size_t>(count) * sizeof(uint16_t));
  slots_[slot].info.valid = true;
  slots_[slot].info.count = count;
  slots_[slot].info.protocol = info.protocol;
  slots_[slot].info.bits = info.bits;
  slots_[slot].info.address = info.address;
  slots_[slot].info.command = info.command;
  slots_[slot].info.value = info.value;
  return true;
}

void IrController::logResult(const decode_results &results, decode_type_t type,
                             bool hasAc, uint64_t value, uint32_t address,
                             uint32_t command, uint16_t correctedLen,
                             uint16_t copiedLen, bool rawCopied) {  Serial.printf("IR RX type=%d(%s) bits=%u", static_cast<int>(type),
                typeToString(type).c_str(),
                static_cast<unsigned>(results.bits));
  if (hasAc) {
    Serial.print(" value/address/command=<AC state not read>");
  } else {
    Serial.printf(" value=0x%016llX address=0x%08lX command=0x%08lX",
                  static_cast<unsigned long long>(value),
                  static_cast<unsigned long>(address),
                  static_cast<unsigned long>(command));
  }
  Serial.printf(" repeat=%u overflow=%u rawlen=%u\n",
                static_cast<unsigned>(results.repeat),
                static_cast<unsigned>(results.overflow),
                static_cast<unsigned>(correctedLen));

  Serial.print("IR RAW us:");
  if (!rawCopied) {
    Serial.print(" <none>");
  } else {
    for (uint16_t i = 0; i < copiedLen; ++i) {
      Serial.printf(" %u", static_cast<unsigned>(rawScratch_[i]));
    }
    if (correctedLen > copiedLen) {
      Serial.printf(" ... <%u more>",
                    static_cast<unsigned>(correctedLen - copiedLen));
    }
  }
  Serial.println();
}

void IrController::logProbeVerdict(const decode_results &results,
                                   decode_type_t type, bool hasAc,
                                   uint64_t value, uint32_t address,
                                   uint32_t command, uint16_t correctedLen) {
  const SlotInfo &expected = slots_[probeSlot_].info;
  const uint16_t actualProtocol =
      static_cast<uint16_t>(static_cast<int16_t>(type));
  bool metadataMatch =
      actualProtocol == expected.protocol && results.bits == expected.bits;
  if (!hasAc) {
    metadataMatch = metadataMatch && address == expected.address &&
                    command == expected.command && value == expected.value;
  }
  const int32_t rawDelta =
      static_cast<int32_t>(correctedLen) - static_cast<int32_t>(expected.count);
  const bool countMatch = rawDelta >= -2 && rawDelta <= 2;
  const bool match = metadataMatch && countMatch;

  Serial.printf("IR PROBE: RX type=%s(%d) bits=%u", typeToString(type).c_str(),
                static_cast<int>(type),
                static_cast<unsigned>(results.bits));
  if (hasAc) {
    Serial.print(" value/address/command=<AC state not read>");
  } else {
    Serial.printf(" value=0x%016llX address=0x%08lX command=0x%08lX",
                  static_cast<unsigned long long>(value),
                  static_cast<unsigned long>(address),
                  static_cast<unsigned long>(command));
  }
  Serial.printf(" rawlen=%u overflow=%u repeat=%u\n",
                static_cast<unsigned>(correctedLen),
                static_cast<unsigned>(results.overflow),
                static_cast<unsigned>(results.repeat));

  const decode_type_t expectedType =
      static_cast<decode_type_t>(static_cast<int16_t>(expected.protocol));
  Serial.printf(
      "IR PROBE: expected slot=%u type=%s(%d) bits=%u raw=%u addr=0x%08lX "
      "cmd=0x%08lX value=0x%016llX\n",
      static_cast<unsigned>(probeSlot_), typeToString(expectedType).c_str(),
      static_cast<int>(expectedType), static_cast<unsigned>(expected.bits),
      static_cast<unsigned>(expected.count),
      static_cast<unsigned long>(expected.address),
      static_cast<unsigned long>(expected.command),
      static_cast<unsigned long long>(expected.value));
  Serial.printf(
      "IR PROBE: MATCH=%s metadata=%s rawDelta=%ld countOk=%s (one-time "
      "verdict)\n",
      match ? "YES" : "NO", metadataMatch ? "yes" : "no",
      static_cast<long>(rawDelta), countMatch ? "yes" : "no");
}
