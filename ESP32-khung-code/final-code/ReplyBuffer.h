#pragma once

#include <atomic>
#include <stddef.h>
#include <stdint.h>

// One network producer, one I2S loop consumer; no network writes in the loop.
class ReplyBuffer {
 public:
  static constexpr size_t kCapacity = 8192;

  size_t push(const uint8_t* source, size_t count) {
    size_t written = 0;
    while (written < count) {
      const size_t head = head_.load(std::memory_order_relaxed);
      if (head - tail_.load(std::memory_order_acquire) >= kCapacity) break;
      bytes_[head % kCapacity] = source[written++];
      head_.store(head + 1, std::memory_order_release);
    }
    return written;
  }

  size_t pop(uint8_t* output, size_t count) {
    size_t read = 0;
    while (read < count) {
      const size_t tail = tail_.load(std::memory_order_relaxed);
      if (tail == head_.load(std::memory_order_acquire)) break;
      output[read++] = bytes_[tail % kCapacity];
      tail_.store(tail + 1, std::memory_order_release);
    }
    return read;
  }

  void finish() { finished_.store(true, std::memory_order_release); }
  bool done() const {
    return finished_.load(std::memory_order_acquire) &&
           head_.load(std::memory_order_acquire) == tail_.load(std::memory_order_acquire);
  }
  void reset() {
    head_.store(0);
    tail_.store(0);
    finished_.store(false);
  }

 private:
  uint8_t bytes_[kCapacity]{};
  std::atomic<size_t> head_{0};
  std::atomic<size_t> tail_{0};
  std::atomic<bool> finished_{false};
};
