#include <cassert>
#include "../VoiceBuffer.h"

int main() {
  VoiceBuffer buffer;
  assert(buffer.start());
  const int16_t quiet[] = {0, 0};
  assert(!buffer.append(quiet, 1));
  assert(!buffer.append(quiet + 1, 1));
  assert(buffer.size() == 1);
  assert(buffer.data()[0] == 0xff);
  buffer.stop();
  assert(buffer.pending());
  assert(!buffer.start()); // cannot overwrite audio awaiting upload
  buffer.release();
  assert(buffer.start());
  const int16_t loud[] = {32124, 32124, -32124, -32124};
  assert(!buffer.append(loud, 4));
  assert(buffer.data()[0] == 0x80 && buffer.data()[1] == 0x00);
  buffer.release();
  assert(buffer.start());
  int16_t many[256]{};
  for (int i = 0; i < 500; ++i) buffer.append(many, 256);
  assert(buffer.size() == 64000);
  assert(buffer.pending());
  assert(!buffer.recording());
  assert(!buffer.append(quiet, 2));
  buffer.stop();
}
