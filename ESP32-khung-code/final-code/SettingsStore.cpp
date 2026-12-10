#include "SettingsStore.h"

namespace {
// 9 chars, < the 15-char NVS namespace limit; distinct from "ir_test".
constexpr char kNamespace[] = "sense_cfg";
}  // namespace

bool SettingsStore::begin() {
  ready_ = prefs_.begin(kNamespace, false);
  for (uint8_t i = 0; i < settings_policy::kCount; ++i) {
    const settings_policy::SettingId id =
        static_cast<settings_policy::SettingId>(i);
    bool value = settings_policy::kDefaultEnabled;
    if (ready_) {
      const char *key = settings_policy::keyFor(id);
      if (prefs_.isKey(key)) {
        value = prefs_.getUChar(key, 1) != 0;
      }
    }
    values_[i] = value;
  }

  if (ready_) {
    Serial.printf(
        "settings NVS: namespace %s loaded (dht=%s mic=%s ir_rx=%s oled=%s "
        "ir_tx=%s)\n",
        kNamespace, settings_policy::boolText(values_[0]),
        settings_policy::boolText(values_[1]),
        settings_policy::boolText(values_[2]),
        settings_policy::boolText(values_[3]),
        settings_policy::boolText(values_[4]));
  } else {
    Serial.printf(
        "settings NVS: begin FAILED for namespace %s; defaults are all on and "
        "'settings set' will report ERR (nothing can be persisted)\n",
        kNamespace);
  }
  return ready_;
}

bool SettingsStore::get(settings_policy::SettingId id) const {
  if (id >= settings_policy::SettingId::Count) return settings_policy::kDefaultEnabled;
  return values_[static_cast<uint8_t>(id)];
}

SettingsStore::Values SettingsStore::values() const {
  return Values{dht(), mic(), irRx(), oled(), irTx()};
}

bool SettingsStore::set(settings_policy::SettingId id, bool enabled) {
  if (id >= settings_policy::SettingId::Count) return false;
  const uint8_t index = static_cast<uint8_t>(id);
  const bool previous = values_[index];

  if (!ready_) {
    // No NVS handle: refuse rather than pretend the change will survive reset.
    Serial.printf("settings NVS: not ready; cannot persist %s (stays %s)\n",
                  settings_policy::keyFor(id),
                  settings_policy::boolText(previous));
    return false;
  }

  const char *key = settings_policy::keyFor(id);
  const size_t written = prefs_.putUChar(key, enabled ? 1 : 0);
  if (written != 1) {
    // Keep the previous value: a failed save must never look successful.
    values_[index] = previous;
    Serial.printf(
        "settings NVS: write FAILED for %s (wrote %u bytes); value stays %s, "
        "not persisted\n",
        key, static_cast<unsigned>(written),
        settings_policy::boolText(previous));
    return false;
  }

  values_[index] = enabled;
  return true;
}

void SettingsStore::printJson(Print &out) const {
  out.printf(
      "SETTINGS {\"dht\":%s,\"mic\":%s,\"ir_rx\":%s,\"oled\":%s,\"ir_tx\":%s}\n",
      settings_policy::boolText(dht()), settings_policy::boolText(mic()),
      settings_policy::boolText(irRx()), settings_policy::boolText(oled()),
      settings_policy::boolText(irTx()));
}

void SettingsStore::printStatus(Print &out) const {
  out.printf(
      "settings: dht=%s mic=%s ir_rx=%s oled=%s ir_tx=%s (NVS %s)\n",
      settings_policy::boolText(dht()), settings_policy::boolText(mic()),
      settings_policy::boolText(irRx()), settings_policy::boolText(oled()),
      settings_policy::boolText(irTx()), ready_ ? "sense_cfg" : "unavailable");
}
