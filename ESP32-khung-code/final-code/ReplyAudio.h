#pragma once

#include <stddef.h>
#include <stdint.h>
#include <new>

// Stage a complete reply without requiring one large contiguous heap allocation.
class ReplyAudio {
 public:
  static constexpr size_t kMaxBytes = 48000;

  struct WriteSpan {
    uint8_t* data;
    size_t size;
  };

  static ReplyAudio* allocate(size_t length) {
    if (length == 0 || length > kMaxBytes) return nullptr;
    auto* reply = new (std::nothrow) ReplyAudio(length);
    if (!reply) return nullptr;
    for (size_t offset = 0; offset < length; offset += kBlockBytes) {
      auto*& block = reply->blocks_[offset / kBlockBytes];
      block = new (std::nothrow) uint8_t[reply->bytesInBlock(offset)];
      if (!block) {
        delete reply;
        return nullptr;
      }
    }
    return reply;
  }

  ~ReplyAudio() {
    for (auto* block : blocks_) delete[] block;
  }
  ReplyAudio(const ReplyAudio&) = delete;
  ReplyAudio& operator=(const ReplyAudio&) = delete;

  size_t size() const { return length_; }
  WriteSpan writeSpan(size_t offset) {
    if (offset >= length_) return {nullptr, 0};
    const size_t withinBlock = offset % kBlockBytes;
    return {blocks_[offset / kBlockBytes] + withinBlock,
            bytesInBlock(offset - withinBlock) - withinBlock};
  }
  uint8_t sample(size_t offset) const {
    return blocks_[offset / kBlockBytes][offset % kBlockBytes];
  }

 private:
  static constexpr size_t kBlockBytes = 4096;
  static constexpr size_t kBlockCount = (kMaxBytes + kBlockBytes - 1) / kBlockBytes;
  explicit ReplyAudio(size_t length) : length_(length) {}

  size_t bytesInBlock(size_t start) const {
    const size_t remaining = length_ - start;
    return remaining < kBlockBytes ? remaining : kBlockBytes;
  }

  size_t length_;
  uint8_t* blocks_[kBlockCount]{};
};
