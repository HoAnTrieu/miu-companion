#pragma once

// Pure policy for the five persisted feature toggles shared with the GUI over
// ASCII Serial:
//
//   settings get
//     -> SETTINGS {"dht":true,"mic":true,"ir_rx":true,"oled":true,"ir_tx":true}
//   settings set <key> on|off
//     -> persists, then prints the same SETTINGS line
//
// Keys are exactly dht, mic, ir_rx, oled, ir_tx. Values are exactly on/off
// (lower case) and a value is exactly "true"/"false" in the machine line.
// Everything else is rejected: no aliases, no 1/0, no case folding, no trailing
// text. This header has no Arduino dependency so the compile-time contract test
// can prove the parsing, defaults and save-failure semantics.

#include <stddef.h>
#include <stdint.h>

namespace settings_policy {

enum class SettingId : uint8_t {
  Dht = 0,
  Mic = 1,
  IrRx = 2,
  Oled = 3,
  IrTx = 4,
  Count = 5,
};

constexpr uint8_t kCount = static_cast<uint8_t>(SettingId::Count);

// First boot / missing NVS key: every feature is enabled.
constexpr bool kDefaultEnabled = true;

constexpr bool sameText(const char *a, const char *b) {
  return (*a == '\0' || *b == '\0') ? (*a == *b)
                                    : (*a == *b && sameText(a + 1, b + 1));
}

constexpr size_t textLength(const char *text) {
  return *text == '\0' ? 0 : 1 + textLength(text + 1);
}

// Both the NVS key and the JSON field name use the same stable identifier.
constexpr const char *keyFor(SettingId id) {
  return id == SettingId::Dht    ? "dht"
         : id == SettingId::Mic  ? "mic"
         : id == SettingId::IrRx ? "ir_rx"
         : id == SettingId::Oled ? "oled"
         : id == SettingId::IrTx ? "ir_tx"
                                 : "";
}

// SettingId::Count means "unknown key".
constexpr SettingId idForKey(const char *key) {
  return sameText(key, "dht")    ? SettingId::Dht
         : sameText(key, "mic")  ? SettingId::Mic
         : sameText(key, "ir_rx") ? SettingId::IrRx
         : sameText(key, "oled") ? SettingId::Oled
         : sameText(key, "ir_tx") ? SettingId::IrTx
                                  : SettingId::Count;
}

enum class OnOff : uint8_t { Invalid, Off, On };

constexpr OnOff parseOnOff(const char *value) {
  return sameText(value, "on")    ? OnOff::On
         : sameText(value, "off") ? OnOff::Off
                                  : OnOff::Invalid;
}

constexpr const char *boolText(bool value) {
  return value ? "true" : "false";
}

// Missing key -> default enabled. A stored 0/1 is honored as-is.
constexpr bool defaultFor(bool keyPresent, bool storedValue) {
  return keyPresent ? storedValue : kDefaultEnabled;
}

// Persistence result -> the value that may be reported. A failed NVS save
// never applies the requested value, so 'settings get' cannot lie.
constexpr bool appliedValue(bool previous, bool requested, bool saveOk) {
  return saveOk ? requested : previous;
}

enum class SetParseResult : uint8_t {
  Ok,
  BadSyntax,
  UnknownKey,
  InvalidValue,
};

// Parses the argument text after "settings set ". Grammar is exactly:
//   <key> <spaces> <on|off>
// with no extra token and no trailing text. Leading spaces are tolerated
// because the Serial line handler trims the whole line first.
inline SetParseResult parseSetCommand(const char *args, SettingId &id,
                                      bool &value) {
  if (args == nullptr) return SetParseResult::BadSyntax;

  while (*args == ' ') ++args;

  const char *keyStart = args;
  while (*args != '\0' && *args != ' ') ++args;
  const size_t keyLen = static_cast<size_t>(args - keyStart);
  if (keyLen == 0) return SetParseResult::BadSyntax;
  if (*args != ' ') return SetParseResult::BadSyntax;

  char key[16];
  if (keyLen >= sizeof(key)) return SetParseResult::UnknownKey;
  for (size_t i = 0; i < keyLen; ++i) key[i] = keyStart[i];
  key[keyLen] = '\0';

  while (*args == ' ') ++args;
  if (*args == '\0') return SetParseResult::BadSyntax;

  const char *valueStart = args;
  while (*args != '\0' && *args != ' ') ++args;
  if (*args == ' ') return SetParseResult::BadSyntax;  // extra token

  const SettingId parsedId = idForKey(key);
  if (parsedId == SettingId::Count) return SetParseResult::UnknownKey;

  const OnOff parsedValue = parseOnOff(valueStart);
  if (parsedValue == OnOff::Invalid) return SetParseResult::InvalidValue;

  id = parsedId;
  value = (parsedValue == OnOff::On);
  return SetParseResult::Ok;
}

}  // namespace settings_policy
