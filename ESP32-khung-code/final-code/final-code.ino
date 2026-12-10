// Environment-sense test sketch: DHT11 GPIO13 + IR receiver GPIO16 + IR
// transmitter GPIO17.
//
// Reuses the OLED face, I2S amplifier and INMP441 meter via relative includes.
// The IR layer is isolated in IrController so it can be
// wired to MQTT later. The DHT11 layer is isolated in Dht11Sensor, has no
// display/MQTT use yet, and refuses NaN/implausible samples so a future MQTT
// publisher can never be poisoned by a bad reading.
//
// IR TX is explicit: automatic boot AC transmission is disabled. AC replay/probe commands
// are deferred while the amplifier is playing (the one boot greeting or a
// manual 't'/'g') so loopback captures are not corrupted by audio-band noise.
// Audio itself plays ONE Vietnamese greeting per boot (~1.5 s after setup) and
// then stays idle: no repeat, no autoplay after idle/reset. Serial 't' and 'g'
// remain available for manual speaker tests. GPIO16/17 are not UART here.
//
// Five independent feature toggles (dht, mic, ir_rx, oled, ir_tx) are persisted
// in NVS namespace "sense_cfg" (distinct from IrController's "ir_test") and are
// shared with the GUI over ASCII Serial:
//   settings get                -> SETTINGS {"dht":...,"ir_tx":...}
//   settings set <key> on|off   -> persist, then the same SETTINGS line
// All five default ON on first boot. Turning a feature off stops its runtime
// work (DHT/mic polling, OLED rendering with a real blank, IR RX capture/learn,
// all IR TX) without deleting NVS IR slots and
// without changing the existing ir_test "autoen" switch. The boot greeting and
// manual 't'/'g' are speaker behavior, not a sensor, so they are not gated.

#include <stdint.h>

namespace ac_schedule {
// Pure scheduling policy, compiled by tests/test_ac_schedule.
enum class Action : uint8_t { DispatchImmediate, Defer, RejectBusy };

constexpr bool isAcSlot(uint8_t slot) { return slot >= 3 && slot <= 4; }

// TV slots keep immediate behavior. AC slots defer only while audio plays and
// reject a second command while one is already pending.
constexpr Action decide(bool acSlot, bool audioPlaying, bool hasPending) {
  if (!acSlot) return Action::DispatchImmediate;
  if (hasPending) return Action::RejectBusy;
  if (audioPlaying) return Action::Defer;
  return Action::DispatchImmediate;
}

constexpr bool canDispatch(bool hasPending, bool audioPlaying) {
  return hasPending && !audioPlaying;
}
}  // namespace ac_schedule

// tests/test_ac_schedule includes this file with IR_AC_SCHEDULE_TEST defined to
// compile only the pure policy above.
#ifndef IR_AC_SCHEDULE_TEST
#include <Arduino.h>
#include <Wire.h>
#include <U8g2lib.h>

#include "oled_face/FaceEngine.h"
#include "oled_face/FaceEngine.cpp"
#include "oled_amply/AudioPlayer.h"
#include "oled_amply/AudioPlayer.cpp"
#include "MicMeter.h"
#include "IrController.h"
#include "Dht11Sensor.h"  // new: DHT11 on GPIO13, independent of IR/audio/OLED
#include "SettingsStore.h"
#include "ServoTest.h"
#include "ServoPolicy.h"
#include "Provisioning.h"
#include "MqttTransport.h"
#include "VoiceRecorder.h"
#include "ReplyPlayer.h"

// User push button: connect GPIO4 to GND. INPUT_PULLUP means released=HIGH,
// pressed=LOW. Each debounced press toggles listen state; release never blocks.
constexpr uint8_t LISTEN_BUTTON_PIN = 4;
constexpr uint32_t BUTTON_DEBOUNCE_MS = 35;

U8G2_SH1106_128X64_NONAME_F_HW_I2C oled(U8G2_R0, U8X8_PIN_NONE);
FaceEngine face(oled);
AudioPlayer audio;
// AudioPlayer takes I2S_NUM_0 first; the INMP441 keeps its own I2S_NUM_1.
MicMeter mic(I2S_NUM_1);
IrController ir;
Dht11Sensor dht;
SettingsStore settings;
MiuProvisioning provisioning;
MiuMqttTransport transport(provisioning);
VoiceRecorder voice;
ReplyPlayer replyPlayer;

enum class PendingAcKind : uint8_t { NONE, REPLAY, PROBE };

void uploadMicSamples(const int16_t* samples, size_t count) {
  voice.append(samples, count);
}

uint32_t startedAt = 0;
bool oledFound = false;
bool oledBlanked = false;
// Audio policy: exactly ONE Vietnamese greeting ~1.5 s after boot, then idle.
// No repeat and no autoplay after idle/reset. Serial 't' (tone) and 'g'
// (greeting) stay available for manual speaker tests.
bool greeted = false;
bool greetingWasPlaying = false;
bool listenActive = false;
bool listenCueStarted = false;
bool listenGreetingStarted = false;
bool listenCaptureStarted = false;
uint32_t listenSessionStartedAt = 0;
uint32_t lastLoopHealthAt = 0;
uint32_t maxLoopGapMs = 0;
bool listenButtonStable = HIGH;
bool listenButtonLastRaw = HIGH;
uint32_t listenButtonChangedAt = 0;

constexpr size_t kSerialLineMax = 128;
char serialLine[kSerialLineMax + 1];
size_t serialLength = 0;
bool serialOverflow = false;

struct PendingAcCommand {
  PendingAcKind kind = PendingAcKind::NONE;
  uint8_t slot = 0;
};

PendingAcCommand pendingAc;

bool handleMqttCommand(const JsonDocument& request, JsonDocument& result, String& error) {
  const char* action = request["action"] | "";
  JsonObjectConst params = request["params"].as<JsonObjectConst>();
  if (strcmp(action, "face.set") == 0) {
    const char* expression = params["expression"] | "";
    const Expression expressions[] = {NORMAL, BLINK, HAPPY, SURPRISED, SLEEPY, ALERT};
    const char* names[] = {"normal", "blink", "happy", "surprised", "sleepy", "alert"};
    int selected = -1;
    for (int i = 0; i < 6; ++i) if (strcmp(expression, names[i]) == 0) selected = i;
    if (selected < 0) {
      error = "OLED expression is not supported.";
      return false;
    }
    face.setExpression(expressions[selected]);
    result["reported_state"]["face"]["expression"] = expression;
    return true;
  }
  if (strcmp(action, "servo.set") == 0) {
    const int pan = servo_test::keepUnspecified(
        params["pan_angle"].is<int>(), servoTarget(1), params["pan_angle"] | 90);
    const int tilt = servo_test::keepUnspecified(
        params["tilt_angle"].is<int>(), servoTarget(2), params["tilt_angle"] | 90);
    if (!applyServoTargets(pan, tilt, error)) return false;
    result["reported_state"]["servo"]["pan_angle"] = pan;
    result["reported_state"]["servo"]["tilt_angle"] = tilt;
    return true;
  }
  if (strcmp(action, "audio.error") == 0) {
    audio.playErrorCue();
    result["reported_state"]["audio"]["error_cue"] = true;
    return true;
  }
  if (strcmp(action, "ir.learn") == 0) {
    const int slot = params["slot"] | -1;
    if (slot < 0 || slot > 4 || !settings.get(settings_policy::SettingId::IrRx)) {
      error = "IR RX disabled or slot invalid.";
      return false;
    }
    if (!ir.armLearn(static_cast<uint8_t>(slot))) {
      error = "Could not arm IR learn.";
      return false;
    }
    result["reported_state"]["ir"]["learning_slot"] = slot;
    return true;
  }
  if (strcmp(action, "ir.replay") == 0) {
    const int slot = params["slot"] | -1;
    if (slot < 0 || slot > 4 || !settings.get(settings_policy::SettingId::IrTx)) {
      error = "IR TX disabled or slot invalid.";
      return false;
    }
    const bool issued = slot < IrController::TV_SLOT_COUNT
                            ? ir.replay(static_cast<uint8_t>(slot))
                            : ir.replay(static_cast<uint8_t>(slot));
    if (!issued) { error = "IR slot is empty or transmit failed."; return false; }
    result["reported_state"]["ir"]["last_tx_slot"] = slot;
    return true;
  }
  error = "Action is not supported by this firmware build.";
  return false;
}

const char *acCommandName(PendingAcKind kind);  // defined below

// Real blank/restore for the oled toggle. The panel keeps its pins and I2C
// address; only the pixels are cleared and the panel is put into power-save.
// Restoring restarts the face without replaying any conversational pose.
void applyOledEnabled(bool enabled) {
  if (!oledFound) return;
  if (!enabled) {
    if (oledBlanked) return;
    oled.clearBuffer();
    oled.sendBuffer();
    oled.setPowerSave(1);
    oledBlanked = true;
    Serial.println(
        "OLED: blanked (settings oled=off); rendering stopped, panel in "
        "power-save");
    return;
  }
  if (!oledBlanked) return;
  oled.setPowerSave(0);
  oledBlanked = false;
  face.begin(millis());
  Serial.println(
      "OLED: restored (settings oled=on); face restarted, pins unchanged");
}

void dropPendingAc(const char *reason) {
  if (pendingAc.kind == PendingAcKind::NONE) return;
  Serial.printf("IR AC: dropped pending %s slot %u (%s)\n",
                acCommandName(pendingAc.kind),
                static_cast<unsigned>(pendingAc.slot), reason);
  pendingAc = PendingAcCommand{};
}

// Side effects of a successfully persisted toggle. The setting is already
// saved and cached before this runs, so these messages only report the runtime
// consequence (stopping work, dropping a pending AC command, gating TX).
void onSettingChanged(settings_policy::SettingId id, bool enabled) {
  switch (id) {
    case settings_policy::SettingId::Oled:
      applyOledEnabled(enabled);
      break;
    case settings_policy::SettingId::IrTx:
      ir.setTxEnabled(enabled);
      if (!enabled) dropPendingAc("ir_tx off");
      Serial.printf(
          "IR TX: %s; boot AC auto-send obeys this gate (ir_test slots/autoen "
          "unchanged)\n",
          enabled ? "enabled" : "disabled");
      break;
    case settings_policy::SettingId::IrRx:
      if (!enabled) {
        ir.cancelLearn();
        ir.cancelProbe();
        dropPendingAc("ir_rx off");
      }
      ir.setRxEnabled(enabled);
      Serial.printf("IR RX: %s\n", enabled ? "enabled" : "disabled");
      break;
    case settings_policy::SettingId::Dht:
      Serial.printf("DHT11: polling %s\n", enabled ? "enabled" : "disabled");
      break;
    case settings_policy::SettingId::Mic:
      Serial.printf("MIC: polling %s\n", enabled ? "enabled" : "disabled");
      break;
    default:
      break;
  }
}

void printSettingsLine() { settings.printLine(Serial); }

const char *acCommandName(PendingAcKind kind) {
  switch (kind) {
    case PendingAcKind::REPLAY:
      return "replay";
    case PendingAcKind::PROBE:
      return "probe";
    default:
      return "none";
  }
}

void dispatchAcCommand(PendingAcKind kind, uint8_t slot) {
  if (kind == PendingAcKind::NONE) return;
  const bool ok = (kind == PendingAcKind::REPLAY) ? ir.replay(slot)
                                                  : ir.probe(slot);
  Serial.printf("IR AC: %s slot %u -> %s\n", acCommandName(kind),
                static_cast<unsigned>(slot), ok ? "issued" : "failed");
}

void queueAcCommand(PendingAcKind kind, uint8_t slot) {
  if (!settings.get(settings_policy::SettingId::IrTx)) {
    Serial.printf(
        "ERR: IR TX disabled ('settings set ir_tx on'); AC %s slot %u not "
        "queued\n",
        acCommandName(kind), static_cast<unsigned>(slot));
    return;
  }
  if (ir.isProbeActive()) {
    Serial.printf(
        "ERR: AC %s slot %u rejected; probe window active (wait for "
        "verdict/timeout)\n",
        acCommandName(kind), static_cast<unsigned>(slot));
    return;
  }
  const bool hasPending = pendingAc.kind != PendingAcKind::NONE;
  const ac_schedule::Action action = ac_schedule::decide(
      ac_schedule::isAcSlot(slot), audio.isPlaying(), hasPending);
  switch (action) {
    case ac_schedule::Action::RejectBusy:
      Serial.printf(
          "ERR: AC %s slot %u rejected; %s slot %u already pending (use "
          "'cancel')\n",
          acCommandName(kind), static_cast<unsigned>(slot),
          acCommandName(pendingAc.kind), static_cast<unsigned>(pendingAc.slot));
      return;
    case ac_schedule::Action::Defer:
      pendingAc.kind = kind;
      pendingAc.slot = slot;
      Serial.printf(
          "IR AC: %s slot %u deferred until Speech OFF (audio playing); one "
          "pending command\n",
          acCommandName(kind), static_cast<unsigned>(slot));
      return;
    case ac_schedule::Action::DispatchImmediate:
      pendingAc.kind = kind;
      pendingAc.slot = slot;
      Serial.printf(
          "IR AC: %s slot %u queued; audio idle, dispatch attempted when safe "
          "at loop end\n",
          acCommandName(kind), static_cast<unsigned>(slot));
      return;
  }
}

void servicePendingAc() {
  if (!settings.get(settings_policy::SettingId::IrTx)) return;
  const bool hasPending = pendingAc.kind != PendingAcKind::NONE;
  if (!ac_schedule::canDispatch(hasPending, audio.isPlaying())) return;
  if (ir.isProbeActive()) return;  // do not override an active probe window
  const PendingAcCommand command = pendingAc;
  pendingAc = PendingAcCommand{};  // clear before TX: exactly once
  Serial.printf(
      "IR AC: Speech OFF; dispatching queued %s slot %u exactly once\n",
      acCommandName(command.kind), static_cast<unsigned>(command.slot));
  dispatchAcCommand(command.kind, command.slot);
}

void handleCalibrateCommand() {
  const bool audioPlaying = audio.isPlaying();
  const bool probeActive = ir.isProbeActive();
  const bool pending = pendingAc.kind != PendingAcKind::NONE;
  const bool rxPaused = ir.isRxPaused();
  if (!ir_calibration::admit(audioPlaying, probeActive, pending, rxPaused)) {
    Serial.print("IR CAL: rejected;");
    if (audioPlaying) Serial.print(" audio=ON (wait for Speech OFF);");
    if (probeActive) Serial.print(" probe=active;");
    if (pending) {
      Serial.print(" pending AC ");
      Serial.print(acCommandName(pendingAc.kind));
      Serial.print(" slot ");
      Serial.print(static_cast<unsigned>(pendingAc.slot));
      Serial.print(";");
    }
    if (rxPaused) Serial.print(" rx=cooldown;");
    Serial.println(" retry when quiet");
    return;
  }
  ir.calibrate();
}

void printHelp() {
  Serial.println("Commands (115200 baud, end each line with Enter):");
  Serial.println("  servo 1 <60..120> | servo 2 <60..120>  set one servo target");
  Serial.println("  servo both <60..120> <60..120> | servo status | servo off");
  Serial.println("  face react <neutral|warm|gentle|playful|curious>");
  Serial.println("  face phase <idle|listening|thinking|speaking>");
  Serial.println("  learn 0 | learn 1 | learn 2  arm a TV slot; next non-repeat frame saved");
  Serial.println("  learn 3 | learn 4            arm AC ON / AC OFF; no TX on learn");
  Serial.println("  replay 0..4                  send stored raw timings at 38 kHz");
  Serial.println("  probe 0..4                   diagnostic: ONE TX with RX armed, no NVS");
  Serial.println("  list                         show saved slots 0..4");
  Serial.println("  auto off | auto status        legacy setting; boot TX disabled");
  Serial.println(
      "  dht                          print cached DHT11 values/status (no read)");
  Serial.println(
      "  t | g                        manual test tone / greeting (speaker test)");
  Serial.println("  calibrate                    temporary 38 kHz offset calibration");
  Serial.println("  cancel                       disarm learning / drop pending AC");
  Serial.println(
      "  settings get                 print machine line SETTINGS {\"dht\":...}");
  Serial.println(
      "  settings set <key> on|off    persist dht|mic|ir_rx|oled|ir_tx");
  Serial.println("  help                         this text");
  Serial.println(
      "Saved slots are NVS blobs rc0..rc4; repeats, overflow and empty "
       "captures are not stored. IR TX requires an explicit command.");
  Serial.println(
      "IR TX note: 3.3V module wiring only; LED current/carrier are unknown. "
      "TV + AC raw replay uses a 38 kHz assumption.");
  Serial.println(
      "probe keeps GPIO16 armed during its one transmission so the echo can "
      "be decoded; aim 10-30 cm, a close path can saturate the receiver.");
  Serial.println("IR AUTO: boot transmission disabled; saved AC slots are preserved.");
  Serial.println(
      "AC replay/probe 3/4 defer while audio is playing (boot greeting or a "
      "manual 't'/'g'); at most one pending command, 'cancel' clears it. TV "
       "0..2 stay immediate.");
  Serial.println(
      "calibrate is temporary: one 65.535 ms mark, quiet state only (audio "
      "OFF, no probe, no pending AC, RX not paused), no NVS, reset clears it.");
}

bool parseSlotArg(const char *arg, uint8_t &slot) {
  while (*arg == ' ') ++arg;
  if (arg[0] < '0' || arg[0] > '9') return false;
  if (arg[1] != '\0') return false;
  const uint8_t value = static_cast<uint8_t>(arg[0] - '0');
  if (value >= IrController::SLOT_COUNT) return false;
  slot = value;
  return true;
}

void processLine(char *line) {
  char *p = line;
  while (*p == ' ') ++p;
  if (strncmp(p, "wifi ", 5) == 0) {
    provisioning.wifiCommand(p + 5, transport.connected(), listenActive || voice.busy());
    return;
  }
  if (strlen(line) > IrController::MAX_LINE) {
    Serial.printf("ERR: line longer than %u chars ignored\n",
                  static_cast<unsigned>(IrController::MAX_LINE));
    return;
  }
  size_t len = strlen(p);
  while (len > 0 && p[len - 1] == ' ') p[--len] = '\0';
  if (len == 0) return;
  if (strncmp(p, "face ", 5) == 0) {
    if (!oledFound || oledBlanked) {
      Serial.println("ERR: OLED unavailable or disabled");
    } else if (face.applyCommand(p + 5, millis())) {
      Serial.printf("FACE OK %s\n", p + 5);
    } else {
      Serial.println("ERR: use 'face react' or 'face phase' with a supported value");
    }
    return;
  }
  if (strncmp(p, "servo ", 6) == 0) {
    handleServoCommand(p + 6);
    return;
  }

  if (strcmp(p, "help") == 0) {
    printHelp();
    return;
  }
  if (strcmp(p, "settings") == 0) {
    Serial.println(
        "ERR: use 'settings get' or 'settings set <key> on|off' (keys: dht "
        "mic ir_rx oled ir_tx)");
    return;
  }
  if (strncmp(p, "settings ", 9) == 0) {
    const char *args = p + 9;
    if (strcmp(args, "get") == 0) {
      printSettingsLine();
      return;
    }
    if (strncmp(args, "set", 3) == 0 && args[3] == ' ') {
      settings_policy::SettingId id = settings_policy::SettingId::Count;
      bool value = false;
      const settings_policy::SetParseResult parsed =
          settings_policy::parseSetCommand(args + 4, id, value);
      if (parsed == settings_policy::SetParseResult::UnknownKey) {
        Serial.printf(
            "ERR: unknown settings key in '%s' (use dht mic ir_rx oled ir_tx)\n",
            args + 4);
        return;
      }
      if (parsed == settings_policy::SetParseResult::InvalidValue) {
        Serial.printf(
            "ERR: settings value must be exactly 'on' or 'off' (got '%s')\n",
            args + 4);
        return;
      }
      if (parsed != settings_policy::SetParseResult::Ok) {
        Serial.println("ERR: use 'settings set <key> on|off'");
        return;
      }
      if (!settings.set(id, value)) {
        // Persistence failed: report ERR and do not print SETTINGS, because
        // that line would falsely claim the new value is now in effect.
        Serial.printf(
            "ERR: settings save failed for %s; value unchanged and not "
            "persisted (retry)\n",
            settings_policy::keyFor(id));
        return;
      }
      // The SETTINGS line is emitted right after the successful NVS write, so
      // the GUI sees the new state first; runtime side effects/logs follow.
      printSettingsLine();
      onSettingChanged(id, value);
      return;
    }
    Serial.println("ERR: use 'settings get' or 'settings set <key> on|off'");
    return;
  }
  if (strcmp(p, "list") == 0) {
    dht.printStatus(Serial);
    ir.listStored(Serial);
    settings.printStatus(Serial);
    if (pendingAc.kind != PendingAcKind::NONE) {
      Serial.printf(
          "IR AC: pending %s slot %u (waiting for Speech OFF; 'cancel' "
          "clears)\n",
          acCommandName(pendingAc.kind),
          static_cast<unsigned>(pendingAc.slot));
    }
    return;
  }
  if (strcmp(p, "dht") == 0) {
    dht.printStatus(Serial);
    if (settings.get(settings_policy::SettingId::Dht)) {
      Serial.println(
          "DHT11: cached state only; loop() samples at most once per 2000 ms.");
    } else {
      Serial.println(
          "DHT11: polling disabled by settings ('settings set dht on'); cached "
          "values above are stale until re-enabled.");
    }
    return;
  }
  if (strcmp(p, "cancel") == 0) {
    if (pendingAc.kind != PendingAcKind::NONE) {
      Serial.printf("IR AC: canceled pending %s slot %u\n",
                    acCommandName(pendingAc.kind),
                    static_cast<unsigned>(pendingAc.slot));
      pendingAc = PendingAcCommand{};
    }
    ir.cancelLearn();
    Serial.println("IR learn disarmed");
    return;
  }
  if (strcmp(p, "calibrate") == 0) {
    if (!settings.get(settings_policy::SettingId::IrTx)) {
      Serial.println(
          "ERR: IR TX disabled ('settings set ir_tx on'); calibrate emits IR");
      return;
    }
    handleCalibrateCommand();
    return;
  }
  if (strncmp(p, "learn", 5) == 0 && p[5] == ' ') {
    uint8_t slot = 0;
    if (!parseSlotArg(p + 6, slot)) {
      Serial.println("ERR: use 'learn 0'..'learn 4' (3=AC ON, 4=AC OFF)");
      return;
    }
    if (!settings.get(settings_policy::SettingId::IrRx)) {
      Serial.println(
          "ERR: IR RX disabled ('settings set ir_rx on'); cannot arm learn");
      return;
    }
    ir.armLearn(slot);
    return;
  }
  if (strncmp(p, "replay", 6) == 0 && p[6] == ' ') {
    uint8_t slot = 0;
    if (!parseSlotArg(p + 7, slot)) {
      Serial.println("ERR: use 'replay 0'..'replay 4'");
      return;
    }
    if (!settings.get(settings_policy::SettingId::IrTx)) {
      Serial.println(
          "ERR: IR TX disabled ('settings set ir_tx on'); replay blocked");
      return;
    }
    if (slot < IrController::TV_SLOT_COUNT) {
      ir.replay(slot);  // TV behavior unchanged: immediate.
    } else {
      queueAcCommand(PendingAcKind::REPLAY, slot);
    }
    return;
  }
  if (strncmp(p, "probe", 5) == 0 && p[5] == ' ') {
    uint8_t slot = 0;
    if (!parseSlotArg(p + 6, slot)) {
      Serial.println("ERR: use 'probe 0'..'probe 4'");
      return;
    }
    if (!settings.get(settings_policy::SettingId::IrTx)) {
      Serial.println(
          "ERR: IR TX disabled ('settings set ir_tx on'); probe blocked");
      return;
    }
    if (!settings.get(settings_policy::SettingId::IrRx)) {
      Serial.println(
          "ERR: IR RX disabled ('settings set ir_rx on'); probe needs RX");
      return;
    }
    if (slot < IrController::TV_SLOT_COUNT) {
      ir.probe(slot);  // TV behavior unchanged: immediate.
    } else {
      queueAcCommand(PendingAcKind::PROBE, slot);
    }
    return;
  }
  if (strncmp(p, "auto", 4) == 0 && (p[4] == ' ' || p[4] == '\0')) {
    const char *arg = p + 4;
    while (*arg == ' ') ++arg;
    if (strcmp(arg, "off") == 0) {
      ir.setAutoBoot(false);
      if (pendingAc.kind != PendingAcKind::NONE) {
        Serial.printf("IR AC: auto off dropped pending %s slot %u\n",
                      acCommandName(pendingAc.kind),
                      static_cast<unsigned>(pendingAc.slot));
        pendingAc = PendingAcCommand{};
      }
      ir.printAutoStatus(Serial);
      return;
    }
    if (strcmp(arg, "on") == 0) {
      Serial.println("IR AUTO: disabled for safety; use replay 3 or 4 explicitly.");
      return;
    }
    if (strcmp(arg, "status") == 0) {
      ir.printAutoStatus(Serial);
      return;
    }
    Serial.println("ERR: use 'auto off', 'auto on' or 'auto status'");
    return;
  }
  if (strcmp(p, "t") == 0) {
    audio.playTone();
    Serial.println("Playing test tone (manual)");
    return;
  }
  if (strcmp(p, "g") == 0) {
    audio.playGreeting();
    Serial.println("Playing greeting (manual)");
    return;
  }
  Serial.printf("ERR: unknown command '%s' (try 'help')\n", p);
}

void handleSerialInput() {
  size_t processed = 0;
  while (Serial.available() && processed < 32) {
    const char c = static_cast<char>(Serial.read());
    ++processed;
    if (c == '\r') continue;
    if (c == '\n') {
      if (serialOverflow) {
        Serial.println("ERR: invalid or oversized serial line ignored");
        serialOverflow = false;
        serialLength = 0;
        continue;
      }
      if (serialLength == 0) continue;
      serialLine[serialLength] = '\0';
      processLine(serialLine);
      serialLength = 0;
      continue;
    }
    if (serialOverflow) continue;
    if (c != '\0' && serialLength < kSerialLineMax) {
      serialLine[serialLength++] = c;
    } else {
      serialOverflow = true;
      serialLength = 0;
    }
  }
}

void updateListenButton(uint32_t now) {
  const bool raw = digitalRead(LISTEN_BUTTON_PIN);
  if (raw != listenButtonLastRaw) {
    listenButtonLastRaw = raw;
    listenButtonChangedAt = now;
  }
  if (now - listenButtonChangedAt < BUTTON_DEBOUNCE_MS || raw == listenButtonStable) return;
  listenButtonStable = raw;
  if (listenButtonStable == LOW) {
    if (!listenActive && voice.busy()) {
      audio.playErrorCue();
      Serial.println("D4: upload still pending; new capture refused");
      return;
    }
    listenActive = !listenActive;
    listenCueStarted = listenActive;
    listenGreetingStarted = false;
    if (listenActive) {
      replyPlayer.cancel(audio);
      audio.playListenStartCue();
      listenCaptureStarted = false;
      Serial.println("LISTEN ON: start cue playing; speak after the cue");
      Serial.printf("D4: pressed start; wifi=%d rssi=%d mqtt=%d heap=%lu\n",
                    WiFi.status(), WiFi.RSSI(), transport.connected() ? 1 : 0,
                    static_cast<unsigned long>(ESP.getFreeHeap()));
    } else {
      mic.stopCapture();
      voice.stop(provisioning.config().brokerIp);
      audio.playListenStopCue();
      listenCaptureStarted = false;
      Serial.printf("LISTEN OFF: uploading %lu captured samples; end cue playing\n",
                    static_cast<unsigned long>(mic.capturedSamples()));
      Serial.printf("D4: pressed stop; capture_ms=%lu\n",
                    static_cast<unsigned long>(millis() - listenSessionStartedAt));
    }
  } else {
    Serial.println(listenActive ? "LISTEN BUTTON RELEASED: still listening (press again to stop)"
                                : "LISTEN BUTTON RELEASED");
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(LISTEN_BUTTON_PIN, INPUT_PULLUP);
  Serial.println("Listen button: GPIO4 -> GND, tap once to listen and tap again to stop");
  beginServoTest();

  // Persisted toggles first: the OLED and especially the IR TX/boot-auto gate
  // must be known before the panel and IR controller are brought up.
  settings.begin();
  voice.begin();  // Reserve the 8-second buffer before Wi-Fi and other heap users.
  if (!settings.get(settings_policy::SettingId::Mic)) {
    Serial.println("MIC: persisted mic=off; enable with 'settings set mic on' for live meter");
  }
  settings.printStatus(Serial);

  Wire.begin(21, 22);
  Wire.setClock(100000);
  Serial.println("\nI2C scan (SDA=21, SCL=22):");
  uint8_t address = 0;
  for (uint8_t a = 1; a < 127; ++a) {
    Wire.beginTransmission(a);
    if (Wire.endTransmission() == 0) {
      Serial.printf("Found 0x%02X\n", a);
      if (a == 0x3C || a == 0x3D) {
        address = a;
        oledFound = true;
      }
    }
  }
  if (oledFound) {
    oled.setI2CAddress(address << 1);
    oled.begin();
    face.begin(millis());
    Serial.printf("OLED SH1106 started at 0x%02X\n", address);
    applyOledEnabled(settings.get(settings_policy::SettingId::Oled));
  } else {
    Serial.println("OLED not found; audio/mic/IR test continues.");
  }

  // Initialise TX before the microphone; AudioPlayer takes I2S_NUM_0.
  if (audio.begin())
    Serial.println("I2S TX ready: BCLK=26, LRC=25, DIN=27 (I2S_NUM_0)");
  else
    Serial.println("I2S TX initialization FAILED");

  if (mic.begin()) {
    mic.setAudioSink(uploadMicSamples);
    Serial.printf(
        "I2S RX ready: SCK=32, WS=33, SD=35 (I2S_NUM_%d, 32-bit stereo @%u Hz, "
        "left channel)\n",
        mic.port(), static_cast<unsigned>(MicMeter::SAMPLE_RATE));
  } else {
    Serial.println("I2S RX initialization FAILED (check INMP441 wiring)");
  }

  // DHT11 on GPIO13: begin() only configures the pin, so the IR boot
  // auto-send below keeps its immediate timing. The first (blocking) DHT read
  // happens from loop(), never from setup().
  dht.begin();

  Serial.printf(
      "IR BOOT: audio.isPlaying=%u ready=%u; calling ir.begin() before speech "
      "scheduling with IR TX idle\n",
      audio.isPlaying() ? 1u : 0u, audio.ready() ? 1u : 0u);
  // Apply persisted IR gates before enabling the receiver; TX requires a command.
  ir.setTxEnabled(settings.get(settings_policy::SettingId::IrTx));
  ir.setRxEnabled(settings.get(settings_policy::SettingId::IrRx));
  Serial.printf(
      "IR BOOT: persisted ir_tx=%s ir_rx=%s applied before begin (TX idle, "
      "RX arming obeys setting; stored slots untouched)\n",
      settings_policy::boolText(settings.get(settings_policy::SettingId::IrTx)),
      settings_policy::boolText(settings.get(settings_policy::SettingId::IrRx)));
  ir.begin();
  Serial.printf(
      "IR BOOT: ir.begin() returned; audio.isPlaying=%u (TX idle)\n",
      audio.isPlaying() ? 1u : 0u);
  Serial.printf(
      "Learned buttons: TV slots 0..%u, AC ON=3, AC OFF=4 (run 'list' after "
      "boot to prove NVS persistence)\n",
      static_cast<unsigned>(IrController::TV_SLOT_COUNT - 1));
  Serial.println("IR TX: saved codes only replay on explicit commands.");
  printHelp();

  startedAt = millis();
  Serial.println(
      "Audio: one Vietnamese greeting ~1.5 s after boot, then idle; no repeat "
      "or autoplay. Serial 't' = tone, 'g' = greeting for speaker tests.");
  Serial.println("Mic meter: RMS/Peak/baseline every ~1 s (not speech recognition).");
  provisioning.begin();
  transport.begin();
  transport.setCommandHandler(handleMqttCommand);
}

void loop() {
  const uint32_t now = millis();
  static uint32_t previousLoopAt = now;
  const uint32_t loopGap = now - previousLoopAt;
  previousLoopAt = now;
  if (loopGap > maxLoopGapMs) maxLoopGapMs = loopGap;
  updateServoMotion(now);

  // Receive/log/learn only. This path never transmits IR. With ir_rx off the
  // receiver is not polled at all, so no frame can be captured or learned.
  if (settings.get(settings_policy::SettingId::IrRx)) ir.poll(now);
  handleSerialInput();

  // Non-blocking mic read; capped work keeps MQTT, GPIO4 and OLED responsive.
  if (settings.get(settings_policy::SettingId::Mic)) mic.update(now);

  // Independent DHT11 cache refresh: at most one ~25 ms blocking library read
  // per 2000 ms. Cached only when both values are finite and plausible. With
  // dht off, no read is started at all.
  if (settings.get(settings_policy::SettingId::Dht)) dht.update(now);
  provisioning.update();
  provisioning.updateWifiTrial(transport.connected(), listenActive || voice.busy());
  static uint32_t voiceProfileVersion = 0;
  if (voiceProfileVersion != provisioning.profileVersion()) {
    voiceProfileVersion = provisioning.profileVersion();
    replyPlayer.cancel(audio);
  }
  updateListenButton(now);
  transport.update(dht, settings.get(settings_policy::SettingId::Dht),
                    listenActive, voice.busy());
  voice.update();
  if (voice.takeUploadFailure()) audio.playErrorCue();
  String replySession;
  if (voice.takeSession(replySession)) {
    replyPlayer.cancel(audio);
    replyPlayer.start(provisioning.config().brokerIp, replySession);
    Serial.println("VOICE: waiting for matching speaker reply");
  }

  replyPlayer.update(audio, listenActive);

  // One-shot boot greeting remains available as a hardware sanity cue.
  if (!greeted && now - startedAt >= 1500 && audio.ready()) {
    greeted = true;
    audio.playGreeting();
    Serial.println("Greeting ON (one-shot at boot; no repeat until reset)");
  }
  audio.update();

  // The first build only played the cue, which was too quiet and never spoke
  // on a button press. After the cue drains, play one short Vietnamese voice
  // prompt while the button remains held. This is a local hardware prompt;
  // microphone capture/STT remains the server/browser responsibility.
  if (listenActive && listenCueStarted && !listenCaptureStarted &&
      !audio.isPlaying() && audio.ready()) {
    listenCaptureStarted = true;
    listenCueStarted = false;
    if (!voice.start()) {
      listenActive = false;
      listenCaptureStarted = false;
      audio.playErrorCue();
      Serial.println("LISTEN ERROR: recording buffer unavailable");
    } else {
      mic.startCapture();
      listenSessionStartedAt = millis();
      Serial.println("LISTEN CAPTURE ON: buffering audio without MQTT");
    }
  }

  if (listenActive && voice.limitReached()) {
    mic.stopCapture();
    voice.stop(provisioning.config().brokerIp);
    listenActive = false;
    listenCaptureStarted = false;
    audio.playListenStopCue();
    Serial.println("LISTEN LIMIT: 8 seconds; uploading recording");
  }

  if (now - lastLoopHealthAt >= 5000) {
    lastLoopHealthAt = now;
    Serial.printf("LOOP HEALTH: max_gap_ms=%lu stack_watermark=%u wifi_drop_count=%lu uptime_ms=%lu\n",
                  static_cast<unsigned long>(maxLoopGapMs),
                  static_cast<unsigned>(uxTaskGetStackHighWaterMark(nullptr)),
                  static_cast<unsigned long>(provisioning.disconnectCount()),
                  static_cast<unsigned long>(now));
    maxLoopGapMs = 0;
  }

  // Log once when audio goes idle, to prove there is no autoplay afterwards.
  const bool audioPlaying = audio.isPlaying();
  if (oledFound && !oledBlanked) face.update(millis(), audioPlaying);
  if (greetingWasPlaying && !audioPlaying) {
    Serial.println("Audio OFF; idle (no autoplay; one greeting per boot)");
  }
  greetingWasPlaying = audioPlaying;

  // Service a queued AC command only after audio state is updated, so a
  // command deferred while the boot greeting plays runs once audio is idle.
  servicePendingAc();
}

#endif  // IR_AC_SCHEDULE_TEST
