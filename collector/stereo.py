"""Isolated virtual midpoint experiment. No capture device or recorder access."""

import argparse
import json
from pathlib import Path
from queue import Queue, Full, Empty
from threading import Thread
from time import perf_counter, sleep

import cv2
import numpy as np
import psutil


def synthetic_frames(n, width=480, height=270):
    """Rectified textured layers, shifted in X to simulate near and far disparity."""
    rng = np.random.default_rng(5341)
    bg = rng.integers(32, 180, (height, width, 3), dtype=np.uint8)
    fg = rng.integers(40, 254, (112, 120, 3), dtype=np.uint8)
    cv2.circle(fg, (60, 56), 40, (40, 190, 230), 5)
    cv2.putText(fg, "DCMS", (11, 62), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (35, 55, 90), 2)
    for i in range(n):
        x = width // 2 - 60 + int(75 * np.sin(i / 20))
        left = bg.copy()
        right = np.roll(bg, -6, axis=1)
        left[80:192, x : x + 120] = fg
        right[80:192, x - 24 : x + 96] = fg
        yield left, right


def files(left, right, n):
    """Pair by decoded presentation time. Do not interpolate or modify files."""
    a, b = cv2.VideoCapture(str(left)), cv2.VideoCapture(str(right))
    try:
        if not a.isOpened() or not b.isOpened():
            raise ValueError("Cannot open both input files")
        for _ in range(n):
            ok, x = a.read()
            if not ok:
                break
            ok, y = b.read()
            dt = abs(a.get(cv2.CAP_PROP_POS_MSEC) - b.get(cv2.CAP_PROP_POS_MSEC))
            yield x, y if ok and dt <= 8 else None
    finally:
        a.release()
        b.release()


class Midpoint:
    def __init__(self, dimensions, params=None):
        self.maps = []
        if params:
            if list(dimensions) != params["size"]:
                raise ValueError("Calibration image size mismatch")
            k1, d1, k2, d2, r, t = (
                np.asarray(params[k], np.float64)
                for k in ("K1", "D1", "K2", "D2", "R", "T")
            )
            r1, r2, p1, p2, *_ = cv2.stereoRectify(
                k1, d1, k2, d2, dimensions, r, t.reshape(3, 1), alpha=0
            )
            for k, d, rect, p in [(k1, d1, r1, p1), (k2, d2, r2, p2)]:
                self.maps.append(
                    cv2.initUndistortRectifyMap(k, d, rect, p, dimensions, cv2.CV_32FC1)
                )
        self.matcher = cv2.StereoSGBM_create(
            minDisparity=0,
            numDisparities=32,
            blockSize=5,
            P1=8 * 25,
            P2=32 * 25,
            uniquenessRatio=7,
            disp12MaxDiff=1,
            speckleWindowSize=50,
            speckleRange=2,
        )
        self.y, self.x = np.indices(dimensions[::-1], dtype=np.float32)

    def fuse(self, left, right):
        if right is None or left.shape != right.shape or left.shape[:2] != self.x.shape:
            raise ValueError("No synchronized frame")
        if self.maps:
            left, right = [
                cv2.remap(frame, *m, cv2.INTER_LINEAR)
                for frame, m in zip((left, right), self.maps)
            ]
        gray = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in (left, right)]
        disp = self.matcher.compute(*gray).astype(np.float32) / 16
        valid = disp > 0
        confidence = float(valid.mean())
        if confidence < 0.25:
            raise ValueError("Low disparity confidence")
        # Forward project a left pixel to x-d/2; foreground (larger d) wins occlusions.
        row = self.y[valid].astype(np.intp)
        column = np.rint(self.x[valid] - disp[valid] * 0.5).astype(np.intp)
        inside = (column >= 0) & (column < left.shape[1])
        middle = np.zeros_like(disp)
        np.maximum.at(middle, (row[inside], column[inside]), disp[valid][inside])
        # Interpolate isolated holes only. Preserve left view where depth is unknown.
        filled = np.where(middle > 0, middle, cv2.medianBlur(middle, 3))
        a = cv2.remap(left, self.x + filled / 2, self.y, cv2.INTER_LINEAR)
        b = cv2.remap(right, self.x - filled / 2, self.y, cv2.INTER_LINEAR)
        result = cv2.addWeighted(a, 0.5, b, 0.5, 0)
        result[filled <= 0] = left[filled <= 0]
        return result, confidence


def evaluate(source, fps=30, budget_ms=80, params=None):
    if fps <= 0 or budget_ms <= 0:
        raise ValueError("Positive frame rate and latency budget required")
    q = Queue(1)
    dropped = 0
    count = 0
    errors = []

    def produce():
        nonlocal dropped, count
        try:
            for pair in source:
                start = perf_counter()
                item = (start, pair)
                count += 1
                try:
                    q.put_nowait(item)
                except Full:
                    try:
                        q.get_nowait()
                        dropped += 1
                    except Empty:
                        pass
                    q.put_nowait(item)
                sleep(max(0, 1 / fps - (perf_counter() - start)))
        except Exception as exc:
            errors.append(exc)
        finally:
            q.put(None)

    cpu = psutil.Process()
    cpu.cpu_percent(None)
    start = perf_counter()
    thread = Thread(target=produce, daemon=True)
    thread.start()
    engine = None
    fallback = {}
    confidence = []
    delays = []
    rss = 0
    frame = None
    while True:
        item = q.get()
        if item is None:
            break
        when, (left, right) = item
        try:
            if (perf_counter() - when) * 1000 > budget_ms:
                raise TimeoutError
            if not engine:
                engine = Midpoint(left.shape[:2][::-1], params)
            frame, score = engine.fuse(left, right)
            if (perf_counter() - when) * 1000 > budget_ms:
                raise TimeoutError
            confidence.append(score)
        except (
            cv2.error,
            ValueError,
            TimeoutError,
            KeyError,
            TypeError,
            IndexError,
        ) as exc:
            reason = type(exc).__name__
            fallback[reason] = fallback.get(reason, 0) + 1
            frame = left
        delays.append((perf_counter() - when) * 1000)
        rss = max(rss, cpu.memory_info().rss)
    thread.join()
    if errors:
        raise errors[0]
    if not delays:
        raise ValueError("No frames")
    return frame, dict(
        input=count,
        displayed=len(delays),
        dropped=dropped,
        midpoint=len(confidence),
        fallback=fallback,
        mean_valid_fraction=round(float(np.mean(confidence)), 3)
        if confidence
        else None,
        fps=round(len(delays) / (perf_counter() - start), 2),
        cpu_pct=cpu.cpu_percent(None),
        peak_rss_mb=round(rss / 2**20, 2),
        latency_mean_ms=round(float(np.mean(delays)), 2),
        latency_p95_ms=round(float(np.percentile(delays, 95)), 2),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--frames", type=int, default=90)
    p.add_argument("--fps", type=float, default=30)
    p.add_argument("--budget-ms", type=float, default=80)
    p.add_argument("--pair", type=Path, nargs=2)
    p.add_argument("--calibration", type=Path)
    p.add_argument(
        "--preview",
        type=Path,
        help="Create a new PNG; never overwrite an existing file",
    )
    args = p.parse_args()
    params = (
        json.loads(args.calibration.read_text(encoding="utf-8"))
        if args.calibration
        else None
    )
    source = (
        files(*args.pair, args.frames) if args.pair else synthetic_frames(args.frames)
    )
    frame, stats = evaluate(source, args.fps, args.budget_ms, params)
    print(json.dumps(stats))
    if args.preview:
        if args.preview.suffix.lower() != ".png":
            p.error("Use a new PNG filename")
        ok, png = cv2.imencode(".png", frame)
        if ok:
            with args.preview.open("xb") as fp:
                fp.write(png)
