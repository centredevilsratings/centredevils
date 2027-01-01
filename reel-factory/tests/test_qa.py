import pytest

from conftest import add_reel
from reel_factory import qa


def status(conn, reel_id):
    return tuple(conn.execute("SELECT status, reason FROM reels WHERE id=?", (reel_id,)).fetchone())


@pytest.mark.parametrize("auto_approve, expected", [(True, "approved"), (False, "qa_passed")])
def test_good_reel_passes(cfg, conn, rendered, auto_approve, expected):
    cfg["qa"]["auto_approve"] = auto_approve
    reel = add_reel(conn, status="rendered", render=str(rendered[1]))
    qa.run(cfg, conn)
    assert status(conn, reel) == (expected, None)


@pytest.mark.parametrize("field", ["topic", "hook", "caption"])
def test_blocklisted_topic_is_rejected(cfg, conn, rendered, field):
    reel = add_reel(conn, status="rendered", render=str(rendered[1]), **{field: "The truth about a school shooting"})
    qa.run(cfg, conn)
    assert status(conn, reel) == ("rejected", "blocklist: school shooting")


def test_blocklist_matches_whole_words_only():
    assert qa.blocked("Grapes of wrath", ["rape"]) is None
    assert qa.blocked("A SUICIDE mission", ["rape", "suicide"]) == "suicide"


def test_text_overflowing_the_card_is_rejected(cfg, conn, rendered):
    reel = add_reel(conn, status="rendered", render=str(rendered[1]), hook="far too long " * 80)
    qa.run(cfg, conn)
    assert status(conn, reel) == ("rejected", "text overflows card")


def test_render_failing_ffprobe_is_rejected(cfg, conn, clip, tmp_path):
    wrong_size = add_reel(conn, status="rendered", render=str(clip))  # a 640x360 file, not a reel
    missing = add_reel(conn, status="rendered", render=str(tmp_path / "nope.mp4"))
    qa.run(cfg, conn)
    assert status(conn, wrong_size) == ("rejected", "ffprobe: resolution")
    assert status(conn, missing) == ("rejected", "ffprobe: unreadable")


def test_duration_outside_8_to_50_seconds_is_rejected(cfg, rendered):
    cfg["render"].update(min_seconds=20)
    assert qa.probe_fault(cfg, rendered[1]) == "duration"
