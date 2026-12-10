"""Measure a standalone VieNeu Nano process on Linux without starting the gateway."""
import argparse
import json
import resource
import threading
import time
import wave
from pathlib import Path


def peak_rss_mib():
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)


def current_rss_mib():
    fields = Path("/proc/self/status").read_text().splitlines()
    rss = next(field for field in fields if field.startswith("VmRSS:"))
    return round(int(rss.split()[1]) / 1024, 1)


def report(stage, wall, cpu, **extra):
    elapsed = time.perf_counter() - wall
    print(json.dumps({
        "stage": stage,
        "wall_s": round(elapsed, 3),
        "avg_cpu_pct_one_core_100": round((time.process_time() - cpu) / elapsed * 100, 1),
        "current_rss_mib": current_rss_mib(),
        "process_peak_rss_mib_so_far": peak_rss_mib(),
        **extra,
    }, ensure_ascii=False), flush=True)


def measure(operation):
    stop = threading.Event()
    samples = []

    def sample():
        wall, cpu = time.perf_counter(), time.process_time()
        while not stop.wait(0.1):
            new_wall, new_cpu = time.perf_counter(), time.process_time()
            samples.append((new_cpu - cpu) / (new_wall - wall) * 100)
            wall, cpu = new_wall, new_cpu

    thread = threading.Thread(target=sample)
    thread.start()
    try:
        result = operation()
    finally:
        stop.set()
        thread.join()
    return result, round(max(samples), 1) if samples else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Directory for the generated WAV samples")
    parser.add_argument("--fast", action="store_true", help="Use 8 steps instead of the model default")
    args = parser.parse_args()
    args.folder.mkdir(parents=True, exist_ok=True)

    started, startup_cpu = time.perf_counter(), time.process_time()
    from vieneu import Vieneu

    tts, startup_peak_cpu = measure(lambda: Vieneu(mode="v3nano"))
    report("cold_start_including_import", started, startup_cpu,
           max_model_init_sample_cpu_pct=startup_peak_cpu)

    options = {"steps": 8, "sway": -1} if args.fast else {}
    sentences = [
        "Em đây anh. Hôm nay anh có chuyện gì kể bé nghe không?",
        "Em nghe đây anh. Hôm nay anh mệt thì mình cứ từ từ thôi nha.",
        "Phòng mình đang 28,4 độ C. Độ ẩm là 64 phần trăm. Đây là mẫu giả lập.",
    ]
    for index, text in enumerate(sentences, 1):
        path = args.folder / f"miu-vieneu-nano-{index}.wav"
        started, started_cpu = time.perf_counter(), time.process_time()
        audio, peak_cpu = measure(lambda: tts.infer(text, voice="Ái Hân", **options))
        tts.save(audio, str(path))
        with wave.open(str(path)) as stream:
            duration = stream.getnframes() / stream.getframerate()
        if not duration:
            raise RuntimeError(f"No audio in {path}")
        report(f"sentence_{index}", started, started_cpu, max_sample_cpu_pct=peak_cpu,
               audio_s=round(duration, 2), file=path.name)


if __name__ == "__main__":
    main()
