"use strict";

// Poses and durations come from the ESP32's FaceProfile.inc.
class MiuFace {
  constructor(canvas) {
    this.canvas = canvas;
    this.context = canvas.getContext("2d");
    this.head = canvas.closest(".robot-head");
    this.ink = getComputedStyle(canvas).color;
    this.reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
    this.started = this.expressionAt = performance.now();
    this.expression = "normal";
    this.phase = "idle";
    this.reaction = null;
    this.loadProfile();
  }

  async loadProfile() {
    try {
      const response = await fetch("/face-profile.json");
      if (!response.ok) throw new Error("Không tải được mặt OLED.");
      this.profile = await response.json();
      requestAnimationFrame(this.drawFrame);
    } catch {
      this.head.dataset.pose = "unavailable";
    }
  }

  setExpression(expression, repeat = false) {
    if (!repeat && expression === this.expression) return;
    this.expression = expression;
    this.expressionAt = performance.now();
    if (repeat) this.react("neutral");
  }

  setPhase(phase) {
    if (this.phase === phase) return;
    this.phase = phase;
    if (phase === "listening" || phase === "thinking") this.react("neutral");
  }

  react(mood) {
    const allowed = ["warm", "gentle", "playful", "curious"];
    this.reaction = allowed.includes(mood) ? {mood, at: performance.now()} : null;
  }

  drawFrame = (now) => {
    requestAnimationFrame(this.drawFrame);
    if (this.lastFrame !== undefined && now - this.lastFrame < 45) return;
    this.lastFrame = now;

    const {poses, timing} = this.profile;
    const age = Math.max(0, now - this.started);
    const reactionAge = this.reaction ? now - this.reaction.at : Infinity;
    const cue = reactionAge < timing.reaction ? this.reaction.mood : null;
    const base = this.expression === "blink" && now - this.expressionAt >= timing.blinkLength ?
      "normal" : this.expression;
    const attentive = this.phase === "listening" || this.phase === "thinking";
    const pose = attentive ? this.phase : cue || base;
    let [left, right, eyeY, gaze, mouthWidth, mouthHeight, smile] = poses[pose] || poses.normal;

    if (!this.reducedMotion.matches) {
      const cycle = age % timing.idleCycle;
      if (pose === "playful") {
        left = MiuFace.closeEye(left, reactionAge, timing.winkLength);
      } else if (pose === "normal" && this.phase === "idle") {
        left = right = MiuFace.closeEye(left, cycle - timing.blinkAt, timing.blinkLength);
        if (cycle >= timing.glanceAt && cycle < timing.glanceAt + timing.glanceLength) {
          gaze = Math.floor(age / timing.idleCycle) % 2 ? -3 : 3;
        }
      }
    }
    if (this.phase === "speaking") {
      mouthHeight = this.reducedMotion.matches ? 5 : 3 + (Math.floor(age / timing.speechBeat) % 4) * 2;
      smile = 0;
    }

    this.head.dataset.pose = pose;
    const frame = [left, right, eyeY, gaze, mouthWidth, mouthHeight, smile].join(",");
    if (frame === this.lastDrawing) return;
    this.lastDrawing = frame;

    const ctx = this.context;
    ctx.clearRect(0, 0, 128, 64);
    ctx.fillStyle = this.ink;
    [left, right].forEach((height, index) => {
      const center = 38 + 52 * index + Math.trunc(gaze / 2);
      this.box(center - 13, eyeY - Math.floor(height / 2), 26, height,
               height < 20 ? Math.floor((height - 1) / 2) : 9);
      if (height >= 16) {
        const pupil = center + gaze;
        ctx.globalCompositeOperation = "destination-out";
        this.disc(pupil, eyeY + 1, 5);
        ctx.globalCompositeOperation = "source-over";
        this.disc(pupil - 2, eyeY - 1, 2);
      }
    });
    const half = Math.floor(mouthWidth / 2);
    if (smile) {
      for (let x = -half; x <= half; x += 1) {
        const y = 51 + Math.floor(smile * (half * half - x * x) / (half * half));
        ctx.fillRect(64 + x, y, 1, 2);
      }
    } else {
      this.box(64 - half, 54 - Math.floor(mouthHeight / 2), mouthWidth, mouthHeight,
               Math.floor((mouthHeight - 1) / 2));
    }
  };

  box(x, y, width, height, radius) {
    this.context.beginPath();
    this.context.roundRect(x, y, width, height, radius);
    this.context.fill();
  }

  disc(x, y, radius) {
    this.context.beginPath();
    this.context.arc(x, y, radius, 0, Math.PI * 2);
    this.context.fill();
  }

  static closeEye(height, elapsed, duration) {
    if (elapsed < 0 || elapsed >= duration) return height;
    const closing = Math.floor(duration / 3);
    const closure = Math.floor(elapsed < closing ? elapsed * 100 / closing :
      (duration - elapsed) * 100 / (duration - closing));
    return height - Math.floor((height - 3) * closure / 100);
  }
}
