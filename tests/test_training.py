"""A training group shares its station, never the same person's schedule."""

from contextlib import closing

import pytest
from openpyxl import load_workbook

from backend.core import Context, connect, save
from backend.xdata_client import SAMPLE
from tests.test_access import create as enroll
from tests.test_field import site as site  # noqa: PLC0414 - expose pytest fixture
from tests.test_operations import ops as ops  # noqa: PLC0414 - dependency of site

DAY = "2026-12-29"
URL = "/api/v1/field/day"
TRAINING = "/api/v1/field/training"
FIRST = "数采员甲"


def training(planned="08:30-12:30", device="host-a"):
    return {"mode": "培训", "action": "临时班", "planned": planned, "device_id": device}


@pytest.fixture
def capture(site):
    tasks = site.get("/api/v1/field/resources").json()["tasks"]
    task = next(t["id"] for t in tasks.values() if not (t["capped"] or t["missing"]))
    # No mode on purpose. Older clients still send regular capture slots this way.
    return {
        "action": "临时班",
        "planned": "08:30-12:30",
        "device_id": "host-a",
        "task_id": task,
    }


def add_member(site, name):
    enroll(site, "student", name, cloudAccount=name)
    return name


def person(site, account, day=DAY):
    people = site.get(URL, params={"day": day}).json()["people"]
    return next(p for p in people if p["group"] == "active" and p["account"] == account)


def assign(site, account, *slots):
    # Re-read the revision before each attempt so 409s test station conflicts.
    rev = person(site, account)["rev"]
    return site.post(
        URL, json={"day": DAY, "account": account, "rev": rev, "slots": slots}
    )


def coverage(site, date_key=DAY):
    board = site.get(
        URL, params={"day": date_key, "include_week": True, "include_capacity": True}
    ).json()
    day = next(d for d in board["week"] if d["day"] == date_key)
    return day["coverage"]["spans"]


def counts(spans, minute):
    s = next(x for x in spans if x["start"] <= minute < x["end"])
    return s["count"], s["used"], s["trainees"], s["trainingStations"]


def test_training_shares_station_even_at_capacity(site, capture):
    second = add_member(site, "trainee-two")
    third = add_member(site, "trainee-three")
    operator = add_member(site, "operator-b")
    assert assign(site, FIRST, training()).is_success
    assert assign(site, second, training("09:00-10:30")).is_success
    slot = person(site, second)["slots"][0]
    assert slot["mode"] == "培训" and not slot.get("task_id")
    assert counts(coverage(site), 540) == (2, 1, 2, 1)
    # Two trainees on A leave B available for collection. Both stations are now
    # occupied, but another member may join A without consuming a third station.
    assert assign(site, operator, dict(capture, device_id="host-b")).is_success
    assert all(s["capacity"] == 2 for s in coverage(site))
    assert assign(site, third, training("09:15-10:00")).is_success
    spans = coverage(site)
    assert counts(spans, 510) == (2, 2, 1, 1)
    assert counts(spans, 555) == (4, 2, 3, 1)
    assert counts(spans, 600) == (3, 2, 2, 1)
    assert counts(spans, 630) == (2, 2, 1, 1)
    assert counts(spans, 750) == (0, 0, 0, 0)


@pytest.mark.parametrize("training_first", [True, False])
def test_training_capture_mutual_exclusion_and_handoff(site, capture, training_first):
    second = add_member(site, "participant-b")
    first_slot, second_slot = (
        (training(), capture)
        if training_first
        else (dict(capture, mode="采集"), training())
    )
    assert assign(site, FIRST, first_slot).is_success
    overlap = dict(second_slot, planned="12:29-13:45")
    assert assign(site, second, overlap).status_code == 409
    assert not person(site, second)["slots"]
    assert assign(site, second, dict(second_slot, planned="12:30-13:45")).is_success
    spans = coverage(site)
    assert counts(spans, 749) == (1, 1, int(training_first), int(training_first))
    assert counts(spans, 750) == (
        1,
        1,
        int(not training_first),
        int(not training_first),
    )


def test_training_aliases_share_one_station(site, capture):
    with closing(connect()) as db:
        save(
            Context(db),
            "station_replacements",
            {"42": [{"old": "host-a", "new": "host-b", "day": DAY}]},
        )
    second = add_member(site, "alias-trainee")
    assert assign(site, FIRST, training()).is_success
    assert assign(site, second, dict(capture, device_id="host-b")).status_code == 409
    assert assign(site, second, training(device="host-b")).is_success
    spans = coverage(site)
    assert spans[0]["capacity"] == 1
    assert counts(spans, 510) == (2, 1, 2, 1)


def test_training_requires_station_and_time_but_only_capture_needs_task(site):
    for invalid in (
        training(device=""),
        training(device="unknown-device"),
        training(planned=""),
        dict(training(), mode="采集"),
        dict(training(), mode="invalid"),
    ):
        assert assign(site, FIRST, invalid).status_code in (400, 422)
    assert not person(site, FIRST)["slots"]
    assert assign(site, FIRST, training()).is_success


def test_training_respects_downtime(site):
    assert site.post(
        "/api/v1/work/downtime",
        json={
            "action": "停机",
            "device": "host-a",
            "start": DAY + "T10:00",
            "end": DAY + "T10:30",
            "reason": "维修",
        },
    ).is_success
    assert assign(site, FIRST, training("09:59-10:01")).status_code == 409
    assert assign(
        site, FIRST, training("08:30-10:00"), training("10:30-12:30")
    ).is_success
    spans = coverage(site)
    assert counts(spans, 599) == counts(spans, 630) == (1, 1, 1, 1)
    assert counts(spans, 600) == (0, 0, 0, 0)


def test_person_cannot_train_on_two_stations_at_once(site):
    assert assign(
        site, FIRST, training("08:30-10:00"), training("09:59-12:30", "host-b")
    ).status_code in (400, 409)
    assert not person(site, FIRST)["slots"]
    assert assign(
        site, FIRST, training("08:30-10:00"), training("10:00-12:30", "host-b")
    ).is_success


def batch(site, accounts, *, day=DAY, planned="08:30-09:30", device="host-a", group=""):
    return {
        "day": day,
        "planned": planned,
        "group": group,
        "device_id": device,
        "participants": [
            {"account": name, "rev": person(site, name, day)["rev"]}
            for name in accounts
        ],
    }


def test_batch_training_all_or_none(site):
    accounts = [FIRST, add_member(site, "study-b"), add_member(site, "study-c")]
    original = batch(site, accounts)
    # The last participant was edited by someone else. The first two must
    # retain both their revisions and their empty schedules.
    assert assign(site, accounts[-1], training("09:30-10:00", "host-b")).is_success
    assert site.post(TRAINING, json=original).status_code == 409
    for participant in original["participants"][:-1]:
        row = person(site, participant["account"])
        assert not row["slots"] and row["rev"] == participant["rev"]
    result = site.post(TRAINING, json=batch(site, accounts))
    assert result.json() == {"ok": True, "participants": 3, "pending": False}
    for name in accounts:
        slots = person(site, name)["slots"]
        assert any(
            s["mode"] == "培训"
            and s["device_id"] == "host-a"
            and s["planned"] == "08:30-09:30"
            for s in slots
        )
    spans = coverage(site)
    assert counts(spans, 569) == (3, 1, 3, 1)
    assert counts(spans, 570) == (1, 1, 1, 1)


@pytest.fixture
def past_group(site, tmp_path, monkeypatch):
    # The source has real attendance and a nonzero wage for FIRST on this day.
    # Match the legacy two-shift roster and preserve the holiday rate override.
    monkeypatch.setattr("backend.field.today", lambda: "2026-12-18")
    path = tmp_path / "roster.xlsx"
    second = "study-b"
    with closing(load_workbook(path)) as book:
        book["人员对照"].append(
            [None, second, "测试丁", "ceshiding", "采集学生", "在岗", "计入"]
        )
        shifts = book["标准排班"]
        shifts["E7"] = shifts["E8"] = "原班"
        shifts["H7"] = "周末及节假日"
        shifts.append(
            [
                None,
                SAMPLE[0],
                second,
                "测试丁",
                "原班",
                "08:30-09:30",
                None,
                None,
                "临时班",
            ]
        )
        book.save(path)
    return [FIRST, second]


def wages(site):
    data = site.get(
        "/api/v1/field/wages", params={"start": SAMPLE[0], "end": SAMPLE[0]}
    ).json()
    return next(r for r in data["entries"] if r["account"] == FIRST)


def test_historical_training_preserves_actual_attendance_and_wages(site, past_group):
    before = wages(site)
    assert before["pay"] and before["holiday"] and before["minutes"] == 120
    payload = batch(site, past_group, day=SAMPLE[0], device="")
    assert (
        site.post(TRAINING, json={**payload, "planned": "08:30-09:31"}).status_code
        == 409
    )
    assert site.post(TRAINING, json=payload).json()["pending"]
    group = person(site, FIRST, SAMPLE[0])["slots"][0]["training_group"]
    assert (
        group
        and person(site, past_group[1], SAMPLE[0])["slots"][0]["training_group"]
        == group
    )
    spans = coverage(site, SAMPLE[0])
    assert counts(spans, 510) == (2, 1, 2, 1) and spans[0]["pendingTraining"] == 1
    for repair in (False, True):
        if repair:
            data = batch(site, past_group, day=SAMPLE[0], group=group)
            assert site.post(TRAINING, json=data).is_success
        after = wages(site)
        for field in ("pay", "minutes", "holiday", "status"):
            assert after[field] == before[field]
        assert after["slots"][1] == before["slots"][1]
        slot = after["slots"][0]
        assert slot["mode"] == "培训"
        assert all(slot[k] == v for k, v in before["slots"][0].items())


def test_pending_training_requires_whole_group_and_free_station(
    site, past_group, capture
):
    day = SAMPLE[0]
    assert site.post(
        TRAINING, json=batch(site, past_group, day=day, device="")
    ).is_success
    operator = add_member(site, "operator-c")
    assert site.post(
        URL,
        json={
            "day": day,
            "account": operator,
            "rev": person(site, operator, day)["rev"],
            "slots": [{**capture, "planned": "09:29-10:00"}],
        },
    ).is_success
    group = person(site, FIRST, day)["slots"][0]["training_group"]
    data = batch(site, past_group, day=day, group=group)
    assert (
        site.post(
            TRAINING, json={**data, "participants": data["participants"][:1]}
        ).status_code
        == 409
    )
    assert site.post(TRAINING, json=data).status_code == 409
    for name in past_group:
        slot = person(site, name, day)["slots"][0]
        assert slot["training_group"] == group and not slot["device_id"]
    result = site.post(TRAINING, json={**data, "device_id": "host-b"})
    assert result.json() == {"ok": True, "participants": 2, "pending": False}
    for name in past_group:
        slot = person(site, name, day)["slots"][0]
        assert slot["device_id"] == "host-b" and not slot.get("training_group")
    spans = coverage(site, day)
    assert counts(spans, 569) == (3, 2, 2, 1)
    assert not any(s["pendingTraining"] or s["conflict"] for s in spans)
