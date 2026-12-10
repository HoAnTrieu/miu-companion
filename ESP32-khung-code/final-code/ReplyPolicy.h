#pragma once
#include <stddef.h>
#include <stdint.h>
#include <string.h>

namespace reply_policy {
constexpr bool validBody(int length, int maximum) {
  return length >= 1600 && length <= maximum;
}
constexpr bool readHeaders(bool connected, int bufferedBytes) {
  return connected || bufferedBytes > 0;
}
constexpr uint32_t pollConnectTimeout(uint32_t started, uint32_t now, bool current) {
  constexpr uint32_t pollWindowMs = 35000;
  constexpr uint32_t connectLimitMs = 2500;
  const uint32_t elapsed = now - started;
  if (!current || elapsed >= pollWindowMs) return 0;
  const uint32_t remaining = pollWindowMs - elapsed;
  return remaining < connectLimitMs ? remaining : connectLimitMs;
}
inline bool sameSession(const char* left, const char* right) {
  if (!left || !right || strlen(left) != 32 || strlen(right) != 32) return false;
  for (size_t i = 0; i < 32; ++i) {
    const bool hex = (left[i] >= '0' && left[i] <= '9') ||
                     (left[i] >= 'a' && left[i] <= 'f');
    if (!hex || left[i] != right[i]) return false;
  }
  return true;
}
}
