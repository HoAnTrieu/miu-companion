#include <cassert>
#include <new>
#include "../ReplyAudio.h"

namespace {
size_t blocksBeforeFailure = 100;
}

// Model the observed fragmented heap: no audio allocation larger than 4 KiB.
void* operator new[](size_t size, const std::nothrow_t&) noexcept {
  if (size > 4096 || blocksBeforeFailure == 0) return nullptr;
  --blocksBeforeFailure;
  try {
    return ::operator new[](size);
  } catch (const std::bad_alloc&) {
    return nullptr;
  }
}

int main() {
  blocksBeforeFailure = 2;
  assert(ReplyAudio::allocate(48000) == nullptr);
  blocksBeforeFailure = 100;
  auto* reply = ReplyAudio::allocate(48000);
  assert(reply && reply->size() == 48000);
  size_t offset = 0;
  while (offset < reply->size()) {
    const auto span = reply->writeSpan(offset);
    assert(span.data && span.size > 0 && span.size <= 4096);
    assert(offset + span.size <= reply->size());
    for (size_t index = 0; index < span.size; ++index) {
      span.data[index] = static_cast<uint8_t>((offset + index) % 251);
    }
    offset += span.size;
  }
  for (size_t index = 0; index < reply->size(); ++index) {
    assert(reply->sample(index) == index % 251);
  }
  assert(reply->writeSpan(reply->size()).size == 0);
  delete reply;
  assert(ReplyAudio::allocate(0) == nullptr);
  assert(ReplyAudio::allocate(48001) == nullptr);
}
