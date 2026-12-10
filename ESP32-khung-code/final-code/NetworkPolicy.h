#pragma once

#include <stdint.h>
#include <string.h>

namespace miu_network_policy {
constexpr bool kStopWifiWhenClosingPortal = false;

constexpr bool validSsidLength(unsigned length) { return length >= 1 && length <= 32; }
constexpr bool validWifiPasswordLength(unsigned length) { return length >= 8 && length <= 63; }
constexpr bool validBrokerPort(unsigned port) { return port >= 1 && port <= 65535; }
constexpr bool validIpv4Literal(const char* input) {
  if (!input) return false;
  unsigned octets = 0;
  unsigned octet = 0;
  unsigned digits = 0;
  for (unsigned i = 0; i < 16; ++i) {
    const char c = input[i];
    if (c >= '0' && c <= '9') {
      if (++digits > 3 || (octet = octet * 10 + c - '0') > 255) return false;
    } else if (c == '.' || c == '\0') {
      if (!digits || ++octets > 4) return false;
      if (c == '\0') return octets == 4 && (input[0] != '0' || input[1] != '.');
      if (octets == 4) return false;
      digits = 0;
      octet = 0;
    } else {
      return false;
    }
  }
  return false;
}
constexpr bool due(uint32_t now, uint32_t last, uint32_t interval) {
  return static_cast<uint32_t>(now - last) >= interval;
}
struct WifiTrialFields {
  const char* broker;
  const char* ssid;
  const char* password;
};
inline bool parseWifiTrial(char* line, WifiTrialFields& fields) {
  if (!line) return false;
  char* ssid = strchr(line, '\t');
  if (!ssid) return false;
  *ssid++ = '\0';
  char* password = strchr(ssid, '\t');
  if (!password) return false;
  *password++ = '\0';
  if (!validIpv4Literal(line) || !validSsidLength(strlen(ssid)) ||
      !validWifiPasswordLength(strlen(password))) return false;
  const char* const values[] = {ssid, password};
  for (const char* value : values) {
    for (const unsigned char* byte = reinterpret_cast<const unsigned char*>(value); *byte; ++byte) {
      if (*byte < 32 || *byte == 127) return false;
    }
  }
  fields = {line, ssid, password};
  return true;
}
constexpr bool wifiTrialExpired(uint32_t started, uint32_t now, bool everReady) {
  return due(now, started, everReady ? 180000 : 45000);
}
constexpr bool allowBlockingReconnect(bool listening, bool recordingOrUploading) {
  return !listening && !recordingOrUploading;
}
constexpr uint32_t configWindowStart(uint32_t previous, uint32_t now, bool reconnect) {
  return reconnect ? previous : now;
}

}  // namespace miu_network_policy
