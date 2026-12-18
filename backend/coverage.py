"""Staffing and available stations at each change of shift or device status."""

from collections import defaultdict
import re
from unicodedata import normalize

from .field_roster import key
from .plan_engine import DEFAULT

SWITCH = "2026-12-09"
LEGACY_WINDOWS = {"早班": (510, 930), "晚班": (930, 1350)}
WINDOWS = {s["kind"]: (s["start"], s["end"]) for s in DEFAULT}


def _period(slot, bands):
    # Imported attendance may be the only indication of when someone worked.
    # Minutes alone cannot locate a temporary shift on the time axis.
    raw = slot.get("planned") or slot.get("period")
    if not raw:
        if slot["action"] == "整班":
            return bands.get(slot.get("shift"))
        return None
    text = normalize("NFKC", str(raw)).replace(" ", "")
    match = re.fullmatch(r"(\d{1,2}):([0-5]\d)[-–—](\d{1,2}):([0-5]\d)", text)
    if match:
        h1, m1, h2, m2 = map(int, match.groups())
        start, end = 60 * h1 + m1, 60 * h2 + m2
        if start < end <= 1440:
            return start, end
    return None


def _usage(active, unavailable):
    """Count ordinary workers individually and each shared training station once."""
    collectors, trainees = set(), set()
    training_stations, pending = set(), set()
    by_station = defaultdict(list)
    for bar, station, group in active:
        account = key(bar["account"])
        if bar.get("training"):
            trainees.add(account)
            if station:
                training_stations.add(station)
            else:
                # Without a group or device, never assume two people shared a station.
                pending.add(group or (account, bar["index"]))
        else:
            collectors.add(account)
        if station:
            by_station[station].append(bar)

    conflict = False
    for station, bars in by_station.items():
        ordinary = {key(b["account"]) for b in bars if not b.get("training")}
        if (
            station in unavailable
            or len(ordinary) > 1
            or (ordinary and station in training_stations)
        ):
            conflict = True
            for bar in bars:
                bar["conflict"] = True

    total_training = len(training_stations) + len(pending)
    return dict(
        count=len(collectors | trainees),
        used=len(collectors) + total_training,
        trainees=len(trainees),
        trainingStations=total_training,
        pendingTraining=len(pending),
        conflict=conflict,
    )


def coverage(day, entries, devices, windows, stopped=False):
    """Project shifts onto half-open, Shanghai-local minute intervals.

    Each bar keeps the original account and slot index. Availability requests
    and unresolved attendance never consume capacity. This is display-only.
    """
    bands = LEGACY_WINDOWS if day < SWITCH else WINDOWS
    result = dict(
        bands=[dict(name=k, start=a, end=b) for k, (a, b) in bands.items()],
        bars=[],
        unknown=[],
        spans=[],
        trial=day == "2026-12-04",
    )
    if result["trial"]:
        return result

    # A station can be reported under several client IDs after replacement.
    station = {}
    outages = defaultdict(set)
    for uid, device in devices.items():
        name = key(device.get("station") or device["name"]) or str(uid)
        station[str(uid)] = name
        if day < device.get("activeFrom", "") or day > device.get(
            "activeUntil", "9999-12-31"
        ):
            continue
        outages[name].update((a, b) for a, b in windows.get(uid, []))
        if device.get("fault"):
            outages[name].add((0, 1440))

    boundaries = {t for pair in bands.values() for t in pair}
    cuts = boundaries.copy()
    assignments = []
    for entry in entries:
        for index, slot in enumerate(entry["slots"]):
            if slot.get("action") not in ("整班", "临时班"):
                continue
            info = dict(account=entry["account"], index=index)
            period = _period(slot, bands)
            if not period:
                result["unknown"].append(info)
                continue
            start, end = period
            device_id = str(slot.get("device_id") or "").strip()
            name = station.get(device_id) or key(slot.get("device_name") or device_id)
            bar = dict(
                **info,
                start=start,
                end=end,
                standard=period in bands.values(),
                conflict=False,
            )
            if slot.get("mode") == "培训":
                bar["training"] = True
                if not device_id:
                    name = ""
            result["bars"].append(bar)
            assignments.append((bar, name, key(slot.get("training_group"))))
            cuts.update(period)

    # Expand for real shifts outside production hours, never just for outages.
    first, last = min(cuts), max(cuts)
    for intervals in outages.values():
        for a, b in intervals:
            cuts.update(t for t in (a, b) if first < t < last)

    times = sorted(cuts)
    spans = result["spans"]
    for start, end in zip(times, times[1:]):
        unavailable = {
            name
            for name, intervals in outages.items()
            if any(a <= start < b for a, b in intervals)
        }
        status = _usage(
            (a for a in assignments if a[0]["start"] <= start < a[0]["end"]),
            unavailable,
        )
        status["capacity"] = 0 if stopped else len(outages) - len(unavailable)
        if (
            spans
            and start not in boundaries
            and all(spans[-1][k] == v for k, v in status.items())
        ):
            spans[-1]["end"] = end
        else:
            spans.append(dict(start=start, end=end, **status))
    return result
