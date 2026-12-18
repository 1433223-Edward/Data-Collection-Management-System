from backend.coverage import coverage


def person(account, *slots):
    return dict(account=account, slots=list(slots))


def stations(n):
    return {str(i): dict(id=str(i), name=f"机位{i}") for i in range(1, n + 1)}


def shifts(result):
    return [
        (s["start"], s["end"], s["count"], s["capacity"], s["conflict"])
        for s in result["spans"]
    ]


def test_legacy_bands_and_nonstandard_cross_shift():
    entries = [
        person(
            "A",
            dict(action="临时班", period="10:00-12:00"),
            dict(action="整班", shift="原班", period="15:30-22:30"),
        ),
        person("B", dict(action="整班", shift="原班", period="8:30-15:30")),
        person("C", dict(action="整班", shift="原班", period="10：30 — 20：00")),
    ]
    result = coverage("2026-12-08", entries, stations(5), {})
    assert result["bands"] == [
        dict(name="早班", start=510, end=930),
        dict(name="晚班", start=930, end=1350),
    ]
    assert [b["standard"] for b in result["bars"]] == [False, True, True, False]
    assert result["bars"][-1] == dict(
        account="C", index=0, start=630, end=1200, standard=False, conflict=False
    )
    assert shifts(result) == [
        (510, 600, 1, 5, False),
        (600, 630, 2, 5, False),
        (630, 720, 3, 5, False),
        (720, 930, 2, 5, False),
        (930, 1200, 2, 5, False),
        (1200, 1350, 1, 5, False),
    ]


def test_handoff_does_not_count_sequential_workers_together():
    entries = [person(str(i), dict(action="整班", shift="早班")) for i in range(3)] + [
        person(
            str(i),
            dict(action="临时班", period="8:30-10:00" if i < 5 else "10:00-12:30"),
        )
        for i in range(3, 7)
    ]
    result = coverage("2026-12-09", entries, stations(5), {})
    assert len(result["bars"]) == 7
    assert shifts(result) == [
        (510, 750, 5, 5, False),
        (750, 1050, 0, 5, False),
        (1050, 1350, 0, 5, False),
    ]


def test_known_times_take_priority_over_labels_and_attendance():
    result = coverage(
        "2026-12-16",
        [
            person(
                "A",
                dict(action="整班", planned="07:30-12:30", period="08:50-11:00"),
                dict(action="临时班", period="12:00-12:40"),
                dict(action="临时班", period="22:30-24:00"),
            )
        ],
        stations(1),
        {},
    )
    assert shifts(result) == [
        (450, 510, 1, 1, False),
        (510, 750, 1, 1, False),
        (750, 760, 1, 1, False),
        (760, 1050, 0, 1, False),
        (1050, 1350, 0, 1, False),
        (1350, 1440, 1, 1, False),
    ]


def test_unresolved_duration_not_assigned_to_any_band():
    result = coverage(
        "2026-12-06",
        [
            person(
                "A",
                dict(action="排除", period="9:00-12:00"),
                dict(action="整班", shift="原班", minutes="420"),
                dict(action="临时班", period="15:00-14:00"),
                dict(action="待核", shift="早班"),
                dict(action="临时班", shift="原班", minutes="90"),
                dict(action="整班", shift="晚班"),
            ),
            dict(account="B", slots=[], intents=[dict(start=510, end=930)]),
        ],
        stations(1),
        {},
    )
    assert result["unknown"] == [dict(account="A", index=i) for i in (1, 2, 4)]
    assert result["bars"][0]["index"] == 5
    assert shifts(result) == [(510, 930, 0, 1, False), (930, 1350, 1, 1, False)]


def test_outage_intersects_only_matching_station_and_minutes():
    devices = stations(2)
    devices["other"] = dict(name=" 机位１ ")
    entries = [
        person("A", dict(action="整班", shift="早班", device_id="1")),
        person("B", dict(action="整班", shift="中班", device_id="2")),
    ]
    windows = {"other": [[600, 660], [640, 760]], "2": [[0, 520], [1050, 1440]]}
    result = coverage("2026-12-16", entries, devices, windows)
    assert [b["conflict"] for b in result["bars"]] == [True, False]
    assert shifts(result) == [
        (510, 520, 1, 1, False),
        (520, 600, 1, 2, False),
        (600, 750, 1, 1, True),
        (750, 760, 1, 1, False),
        (760, 1050, 1, 2, False),
        (1050, 1350, 0, 1, False),
    ]


def test_fault_with_only_device_name_and_excess_staff():
    devices = stations(2)
    devices["1"]["fault"] = True
    entries = [
        person("A", dict(action="整班", shift="中班", device_name="机位１")),
        person("B", dict(action="整班", shift="中班")),
    ]
    result = coverage("2026-12-16", entries, devices, {})
    assert shifts(result)[1] == (750, 1050, 2, 1, True)
    assert [b["conflict"] for b in result["bars"]] == [True, False]


def test_trial_hidden_and_closed_day_has_no_capacity():
    entries = [person("A", dict(action="临时班", period="9:00-12:00"))]
    trial = coverage("2026-12-04", entries, stations(2), {})
    assert trial["trial"] and not trial["bars"] and not trial["spans"]
    closed = coverage("2026-12-13", [], stations(2), {}, stopped=True)
    assert not closed["trial"]
    assert len(closed["spans"]) == 3
    assert all(s["capacity"] == 0 for s in closed["spans"])


def test_three_trainees_in_one_unassigned_group_use_one_station():
    training = dict(action="整班", shift="早班", mode="培训", training_group="同机")
    entries = [person(account, training) for account in ("A", "B", "C")]
    entries.extend(person(str(i), dict(action="整班", shift="早班")) for i in range(4))
    result = coverage("2026-12-17", entries, stations(5), {})
    assert result["spans"][0] == dict(
        start=510,
        end=750,
        count=7,
        used=5,
        capacity=5,
        trainees=3,
        trainingStations=1,
        pendingTraining=1,
        conflict=False,
    )
    assert all(bar["training"] for bar in result["bars"][:3])
    assert all("training" not in bar for bar in result["bars"][3:])
    assert all(
        not s["used"]
        and not s["trainees"]
        and not s["trainingStations"]
        and not s["pendingTraining"]
        for s in result["spans"][1:]
    )


def test_distinct_unknown_training_devices_not_merged_without_group():
    training = dict(action="整班", shift="早班", mode="培训", device_id="")
    entries = [
        person("A", training),
        person("B", training),
        person("C", dict(training, training_group="第一组")),
        person("D", dict(training, training_group="第二组")),
    ]
    first = coverage("2026-12-17", entries, stations(5), {})["spans"][0]
    assert first["used"] == first["trainingStations"] == first["pendingTraining"] == 4
    assert not first["conflict"]


def test_known_training_station_groups_aliases_and_flags_mixed_use_and_outage():
    devices = stations(2)
    devices["old"] = dict(name="旧编号", station="机位１")
    training = dict(action="整班", shift="早班", mode="培训")
    entries = [
        person("A", dict(training, device_id="1", training_group="甲")),
        person("B", dict(training, device_id="old", training_group="乙")),
        person("C", dict(action="临时班", period="10:00-11:00", device_id="1")),
        person("D", dict(action="整班", shift="早班", mode="采集", device_id="2")),
    ]
    result = coverage("2026-12-17", entries, devices, {"1": [[680, 690]]})
    assert shifts(result)[:5] == [
        (510, 600, 3, 2, False),
        (600, 660, 4, 2, True),
        (660, 680, 3, 2, False),
        (680, 690, 3, 1, True),
        (690, 750, 3, 2, False),
    ]
    assert [s["used"] for s in result["spans"][:5]] == [2, 3, 2, 2, 2]
    assert all(
        s["trainingStations"] == 1 and s["trainees"] == 2 and not s["pendingTraining"]
        for s in result["spans"][:5]
    )
    assert [b["conflict"] for b in result["bars"]] == [True, True, True, False]


def test_overlapping_collectors_on_one_device_conflict_but_handoffs_do_not():
    shift = dict(action="临时班", device_id="1")
    result = coverage(
        "2026-12-17",
        [
            person("A", dict(shift, period="8:30-10:00")),
            person("B", dict(shift, period="10:00-11:00")),
            person("C", dict(shift, period="10:30-12:30", mode="采集")),
        ],
        stations(2),
        {},
    )
    assert [b["conflict"] for b in result["bars"]] == [False, True, True]
    assert shifts(result)[:3] == [
        (510, 630, 1, 2, False),
        (630, 660, 2, 2, True),
        (660, 750, 1, 2, False),
    ]
    assert result["spans"][1]["used"] == 2
