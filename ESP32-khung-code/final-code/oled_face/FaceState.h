#pragma once

#include <stdint.h>
#include <string.h>

enum Expression : uint8_t { NORMAL, BLINK, HAPPY, SURPRISED, SLEEPY, ALERT };

namespace miu_face {

struct Pose {
  int8_t leftHeight, rightHeight, eyeY, gaze, mouthWidth, mouthHeight, smile;
};

#define FACE_POSE(name, ...) constexpr Pose name = {__VA_ARGS__};
#define FACE_TIME(name, ms) constexpr uint32_t name = ms;
#include "FaceProfile.inc"
#undef FACE_POSE
#undef FACE_TIME

// Close quickly and reopen gently. Percentage ranges from zero to 100.
inline int lidClosure(uint32_t elapsed, uint32_t duration) {
  if (elapsed >= duration) return 0;
  const uint32_t closing = duration / 3;
  if (elapsed < closing) return elapsed * 100 / closing;
  return (duration - elapsed) * 100 / (duration - closing);
}

inline int closeEye(int height, int closure) {
  return height - (height - 3) * closure / 100;
}

}  // namespace miu_face

class FaceState {
 public:
  void begin(uint32_t now) {
    *this = FaceState{};
    started_ = expressionAt_ = now;
  }

  void setExpression(Expression value, uint32_t now) {
    if (value > ALERT) return;
    expression_ = value;
    expressionAt_ = now;
    reaction_ = nullptr;
  }

  void update(uint32_t now) {
    if (expression_ == BLINK && now - expressionAt_ >= miu_face::blinkLength)
      expression_ = NORMAL;
    if (reaction_ && now - reactionAt_ >= miu_face::reaction)
      reaction_ = nullptr;
    if (phase_ != Phase::Idle && now - phaseAt_ >= miu_face::phaseLease)
      phase_ = Phase::Idle;
  }

  Expression expression() const { return expression_; }

  bool applyCommand(const char *command, uint32_t now) {
    using namespace miu_face;
    if (strncmp(command, "react ", 6) == 0) {
      const char *name = command + 6;
      if (strcmp(name, "warm") == 0) reaction_ = &warm;
      else if (strcmp(name, "gentle") == 0) reaction_ = &gentle;
      else if (strcmp(name, "playful") == 0) reaction_ = &playful;
      else if (strcmp(name, "curious") == 0) reaction_ = &curious;
      else if (strcmp(name, "neutral") == 0) reaction_ = nullptr;
      else return false;
      reactionAt_ = now;
      return true;
    }
    if (strncmp(command, "phase ", 6) != 0) return false;
    const char *name = command + 6;
    if (strcmp(name, "idle") == 0) phase_ = Phase::Idle;
    else if (strcmp(name, "listening") == 0) phase_ = Phase::Listening;
    else if (strcmp(name, "thinking") == 0) phase_ = Phase::Thinking;
    else if (strcmp(name, "speaking") == 0) phase_ = Phase::Speaking;
    else return false;
    phaseAt_ = now;
    if (phase_ == Phase::Listening || phase_ == Phase::Thinking) reaction_ = nullptr;
    return true;
  }

  miu_face::Pose pose(uint32_t now, bool audioPlaying = false) const {
    using namespace miu_face;
    const Phase phase = now - phaseAt_ < phaseLease ? phase_ : Phase::Idle;
    if (phase == Phase::Listening) return listening;
    if (phase == Phase::Thinking) return thinking;

    constexpr Pose expressions[] = {normal, blink, happy, surprised, sleepy, alert};
    const Expression base = expression_ == BLINK && now - expressionAt_ >= blinkLength
                            ? NORMAL : expression_;
    const uint32_t reactionAge = now - reactionAt_;
    const Pose *cue = reactionAge < reaction ? reaction_ : nullptr;
    Pose frame = cue ? *cue : expressions[base];
    const uint32_t age = now - started_;
    if (cue == &playful) {
      frame.leftHeight = closeEye(frame.leftHeight, lidClosure(reactionAge, winkLength));
    } else if (!cue && base == NORMAL && !audioPlaying && phase == Phase::Idle) {
      const uint32_t cycle = age % idleCycle;
      if (cycle >= blinkAt && cycle < blinkAt + blinkLength) {
        frame.leftHeight = frame.rightHeight = closeEye(normal.leftHeight,
                                                       lidClosure(cycle - blinkAt, blinkLength));
      }
      if (cycle >= glanceAt && cycle < glanceAt + glanceLength)
        frame.gaze = age / idleCycle % 2 ? -3 : 3;
    }
    if (audioPlaying || phase == Phase::Speaking) {
      frame.mouthHeight = 3 + (age / speechBeat % 4) * 2;
      frame.smile = 0;
    }
    return frame;
  }

 private:
  enum class Phase : uint8_t { Idle, Listening, Thinking, Speaking };
  Expression expression_ = NORMAL;
  Phase phase_ = Phase::Idle;
  const miu_face::Pose *reaction_ = nullptr;
  uint32_t started_ = 0, expressionAt_ = 0, reactionAt_ = 0, phaseAt_ = 0;
};
