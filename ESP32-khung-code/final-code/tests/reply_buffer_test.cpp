#include <cassert>
#include "../ReplyBuffer.h"

int main() {
  ReplyBuffer buffer;
  const uint8_t sound[] = {0xff, 0x80, 0x00};
  uint8_t output[3]{};
  assert(buffer.push(sound, 3) == 3);
  assert(buffer.pop(output, 2) == 2);
  assert(output[0] == 0xff && output[1] == 0x80);
  assert(!buffer.done());
  buffer.finish();
  assert(!buffer.done());
  assert(buffer.pop(output, 3) == 1 && output[0] == 0x00);
  assert(buffer.done());
  buffer.reset();
  assert(!buffer.done());
  assert(buffer.pop(output, 1) == 0);
  for (size_t i = 0; i < ReplyBuffer::kCapacity; ++i) assert(buffer.push(sound, 1) == 1);
  assert(buffer.push(sound, 1) == 0);
}
