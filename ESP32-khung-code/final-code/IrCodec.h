#pragma once

#include <stddef.h>
#include <stdint.h>

// Pure-data container for one learned IR button.
//
// NVS blob layout (all little-endian):
//   0  'I' 'R'          magic
//   2  version (1)
//   3  flags (0)
//   4  raw count (uint16, 1..512)
//   6  protocol id (uint16, decode_type_t, 0xFFFF = UNKNOWN)
//   8  bits (uint16)
//   10 reserved (0)
//   12 address (uint32)
//   16 command (uint32)
//   20 value (uint64, simple protocols only)
//   28 CRC-32/ISO-HDLC of bytes 0..27 + raw payload (uint32)
//   32 raw timings in microseconds (uint16[count])
//
// The format is self-describing, versioned, bounded and independent of
// IRremoteESP8266 so it can be unit-tested as plain C++.
namespace ir_codec {

constexpr size_t kMaxRaw = 512;
constexpr size_t kHeaderSize = 32;
constexpr size_t kMaxBlobSize = kHeaderSize + kMaxRaw * 2;
constexpr uint8_t kVersion = 1;
constexpr uint8_t kMagic0 = 'I';
constexpr uint8_t kMagic1 = 'R';

struct BlobInfo {
  uint16_t rawCount;
  uint16_t protocol;
  uint16_t bits;
  uint32_t address;
  uint32_t command;
  uint64_t value;
};

constexpr uint16_t rd16(const uint8_t *p) {
  return static_cast<uint16_t>(p[0]) |
         static_cast<uint16_t>(static_cast<uint16_t>(p[1]) << 8);
}

constexpr uint32_t rd32(const uint8_t *p) {
  return static_cast<uint32_t>(p[0]) |
         (static_cast<uint32_t>(p[1]) << 8) |
         (static_cast<uint32_t>(p[2]) << 16) |
         (static_cast<uint32_t>(p[3]) << 24);
}

constexpr uint64_t rd64(const uint8_t *p) {
  return static_cast<uint64_t>(rd32(p)) |
         (static_cast<uint64_t>(rd32(p + 4)) << 32);
}

constexpr uint32_t crc32Update(uint32_t crc, const uint8_t *data, size_t len) {
  for (size_t i = 0; i < len; ++i) {
    crc ^= data[i];
    for (uint8_t bit = 0; bit < 8; ++bit) {
      const uint32_t mask = 0u - (crc & 1u);
      crc = (crc >> 1) ^ (0xEDB88320u & mask);
    }
  }
  return crc;
}

constexpr uint32_t crc32(const uint8_t *data, size_t len) {
  return ~crc32Update(0xFFFFFFFFu, data, len);
}

// Serialise one learned button. Returns false for an empty/oversized count or
// a short output buffer; on success writes the exact byte length to outLen.
constexpr bool packBlob(const uint16_t *raw, uint16_t count,
                        const BlobInfo &info, uint8_t *out, size_t outCap,
                        size_t *outLen) {
  if (out == nullptr || outLen == nullptr || raw == nullptr) return false;
  *outLen = 0;
  if (count == 0 || count > kMaxRaw) return false;
  const size_t need = kHeaderSize + static_cast<size_t>(count) * 2;
  if (outCap < need) return false;

  out[0] = kMagic0;
  out[1] = kMagic1;
  out[2] = kVersion;
  out[3] = 0;
  out[4] = static_cast<uint8_t>(count & 0xFF);
  out[5] = static_cast<uint8_t>(count >> 8);
  out[6] = static_cast<uint8_t>(info.protocol & 0xFF);
  out[7] = static_cast<uint8_t>(info.protocol >> 8);
  out[8] = static_cast<uint8_t>(info.bits & 0xFF);
  out[9] = static_cast<uint8_t>(info.bits >> 8);
  out[10] = 0;
  out[11] = 0;
  out[12] = static_cast<uint8_t>(info.address & 0xFF);
  out[13] = static_cast<uint8_t>((info.address >> 8) & 0xFF);
  out[14] = static_cast<uint8_t>((info.address >> 16) & 0xFF);
  out[15] = static_cast<uint8_t>((info.address >> 24) & 0xFF);
  out[16] = static_cast<uint8_t>(info.command & 0xFF);
  out[17] = static_cast<uint8_t>((info.command >> 8) & 0xFF);
  out[18] = static_cast<uint8_t>((info.command >> 16) & 0xFF);
  out[19] = static_cast<uint8_t>((info.command >> 24) & 0xFF);
  for (uint8_t i = 0; i < 8; ++i) {
    out[20 + i] = static_cast<uint8_t>((info.value >> (8 * i)) & 0xFF);
  }
  for (uint16_t i = 0; i < count; ++i) {
    out[kHeaderSize + i * 2] = static_cast<uint8_t>(raw[i] & 0xFF);
    out[kHeaderSize + i * 2 + 1] = static_cast<uint8_t>(raw[i] >> 8);
  }

  uint32_t crc = 0xFFFFFFFFu;
  crc = crc32Update(crc, out, 28);
  crc = crc32Update(crc, out + kHeaderSize,
                    static_cast<size_t>(count) * 2);
  crc = ~crc;
  out[28] = static_cast<uint8_t>(crc & 0xFF);
  out[29] = static_cast<uint8_t>((crc >> 8) & 0xFF);
  out[30] = static_cast<uint8_t>((crc >> 16) & 0xFF);
  out[31] = static_cast<uint8_t>((crc >> 24) & 0xFF);

  *outLen = need;
  return true;
}

// Validate magic/version/flags/count/length/CRC before copying any timing.
constexpr bool unpackBlob(const uint8_t *in, size_t len, uint16_t *raw,
                          uint16_t rawCap, BlobInfo *info) {
  if (in == nullptr || raw == nullptr || info == nullptr) return false;
  if (len < kHeaderSize) return false;
  if (in[0] != kMagic0 || in[1] != kMagic1) return false;
  if (in[2] != kVersion) return false;
  if (in[3] != 0) return false;

  const uint16_t count = rd16(in + 4);
  if (count == 0 || count > kMaxRaw || count > rawCap) return false;
  if (len != kHeaderSize + static_cast<size_t>(count) * 2) return false;

  uint32_t crc = 0xFFFFFFFFu;
  crc = crc32Update(crc, in, 28);
  crc = crc32Update(crc, in + kHeaderSize, static_cast<size_t>(count) * 2);
  if (~crc != rd32(in + 28)) return false;

  for (uint16_t i = 0; i < count; ++i) {
    raw[i] = rd16(in + kHeaderSize + i * 2);
  }
  info->rawCount = count;
  info->protocol = rd16(in + 6);
  info->bits = rd16(in + 8);
  info->address = rd32(in + 12);
  info->command = rd32(in + 16);
  info->value = rd64(in + 20);
  return true;
}

}  // namespace ir_codec
