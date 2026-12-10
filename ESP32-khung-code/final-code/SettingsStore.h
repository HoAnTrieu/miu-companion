#pragma once

#include <Arduino.h>
#include <Preferences.h>

#include "SettingsPolicy.h"

// Persisted on/off state for the five feature toggles shared with the GUI.
//
// - NVS namespace "sense_cfg": deliberately separate from IrController's
//   "ir_test" namespace, so the IR slot blobs, the latest-AC marker and the
//   existing "autoen" switch are never read or rewritten here.
// - One UChar per key (dht, mic, ir_rx, oled, ir_tx): 1 = on, 0 = off.
// - A missing key means "enabled", so a first boot (or a board that never ran
//   this firmware) starts with every feature on.
// - begin() is called once in setup() before OLED/IR bring-up so the persisted
//   ir_tx gate is known before ir.begin() can run its boot AC auto-send.
// - set() writes NVS first and only then updates the cached value. On any write
//   failure the cached value stays at the previous state and false is returned,
//   so the caller can print ERR without printing a false SETTINGS line.
class SettingsStore {
 public:
  struct Values {
    bool dht;
    bool mic;
    bool irRx;
    bool oled;
    bool irTx;
  };

  bool begin();
  bool ready() const { return ready_; }

  bool get(settings_policy::SettingId id) const;
  bool set(settings_policy::SettingId id, bool enabled);

  bool dht() const { return get(settings_policy::SettingId::Dht); }
  bool mic() const { return get(settings_policy::SettingId::Mic); }
  bool irRx() const { return get(settings_policy::SettingId::IrRx); }
  bool oled() const { return get(settings_policy::SettingId::Oled); }
  bool irTx() const { return get(settings_policy::SettingId::IrTx); }

  Values values() const;

  // The one machine-readable line shared with the GUI. Emits exactly:
  // SETTINGS {"dht":true,"mic":true,"ir_rx":true,"oled":true,"ir_tx":true}
  // (values are the current in-RAM state, which equals NVS after begin()/set()).
  void printJson(Print &out) const;
  void printLine(Print &out) const { printJson(out); }

  // Human-readable diagnostic; never starts with "SETTINGS ".
  void printStatus(Print &out) const;

 private:
  Preferences prefs_;
  bool ready_ = false;
  bool values_[settings_policy::kCount] = {true, true, true, true, true};
};
