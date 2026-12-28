"""Six demonstrated videos, with stable references for newly issued papers."""

import json

from backend.onboarding import result
from backend.onboarding_bank import BANK, CORE, draw


def test_each_question_links_to_its_demonstration():
    playback_order = ("n01", "n06", "n02", "n03", "n04", "n05")
    by_clip = {
        "n01": {1, 3, 21, 27},
        "n02": {2, 24, 33},
        "n03": {11, 12, 13, 14, 15, 16, 32},
        "n04": {17, 18, 19, 26},
        "n05": {20, 22, 29, 30, 31},
        "n06": {4, 5, 6, 7, 8, 9, 10, 23, 25, 28},
    }
    assert len(BANK) == len({q["id"] for q in BANK}) == 33
    for clip_id, numbers in by_clip.items():
        rows = [q for q in BANK if q["clip_id"] == clip_id]
        assert {q["id"] for q in rows} == {f"Q{i:02d}" for i in numbers}
        for q in rows:
            assert q["chapter"] == playback_order.index(clip_id) + 1
            assert 0 < len(q["answer"]) < len(q["options"])
            assert (len(q["answer"]) > 1) == (q["type"] == "多选")
            assert not q["image"]


def test_default_draw_covers_all_six_clips_and_keeps_eight_core_questions():
    assert len(CORE) == 8
    for _ in range(50):
        paper = draw(10)
        required = [q for q in paper if q["critical"]]
        assert len(paper) == 10 and len(required) == 8
        assert {q["clip_id"] for q in required} == {f"n{i:02d}" for i in range(1, 7)}
        assert {q["category"] for q in required} == set(CORE)


def test_graded_snapshot_uses_its_own_video_and_preserves_legacy_chapter():
    old = dict(BANK[0], chapter=12)
    old.pop("clip_id")
    for question in (old, BANK[0]):
        exam = {
            "id": 101,
            "paper": json.dumps([question]),
            "answers": json.dumps({question["id"]: []}),
            "confirmed": "2026-12-21",
            "version": "1",
            "stamp": "2026-12-21",
            "threshold": 90,
            "critical_required": 1,
            "passed": 0,
            "score": 0,
        }
        wrong = result(exam, None)["wrong"][0]
        assert wrong["chapter"] == question["chapter"]
        assert wrong.get("clip_id") == question.get("clip_id")


def test_demo_questions_are_labeled_and_consistent():
    assert all(q["title"].startswith("【演示】") for q in BANK)
    assert len({q["title"] for q in BANK}) == len(BANK)
    for q in BANK:
        assert q["analysis"] and q["answer"]
        assert set(q["answer"]).issubset(q["options"])
        assert len(q["options"]) == len(set(q["options"]))
