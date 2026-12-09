"""Unit tests of record_checks (make sim-record, #202; no ROS, no PX4)."""

import pytest
from sim_smoke.record_checks import (
    ARMING_STATE_ARMED,
    HOVER_FROM_SEC,
    HOVER_WINDOW_SEC,
    REQUIRED_MOVES,
    all_checks,
    bag_check,
    gesture_check,
    gesture_checks,
    hand_losses,
    loss_hover_check,
    loss_zero_check,
    no_arming_check,
    segments,
    targets_between,
)

DT = 0.05  # mission_node's 20 Hz
ZERO = (0.0, 0.0, 0.0, 0.0)
RIGHT = (0.0, -0.3, 0.0, 0.0)
STILL = (0.0, 0.0, 0.0)  # PX4 velocity, NED
DISARMED = 1


def ticks(start, stop, step=DT):
    count = int(round((stop - start) / step))
    return [start + i * step for i in range(count + 1)]


def flight(plan):
    """plan: (seconds, intent, reason, target). Intents and targets at 20 Hz;
    each target answers its intent one tick later, as mission_node does."""
    intents = []
    targets = []
    t = 0.0
    for seconds, intent, reason, target in plan:
        for s in ticks(t, t + seconds - DT):
            intents.append((s, intent, reason))
            targets.append((s + DT, target))
        t += seconds
    return intents, targets, t


def full_run():
    """Every move of #202, then a hand loss long enough for the hover."""
    plan = [(1.0, "ENGAGE", "ok", ZERO)]
    for intent, (axis, sign) in REQUIRED_MOVES.items():
        target = [0.0, 0.0, 0.0, 0.0]
        if axis == 2:
            target[axis] = 0.2 * sign
        else:
            target[axis] = 0.3 * sign
        plan.append((2.0, intent, "ok", tuple(target)))
    plan.append((2.0, "MOVE_RIGHT", "ok", RIGHT))
    plan.append((1.0, "NEUTRAL", "no_hand", ZERO))
    plan.append((8.0, "NEUTRAL", "no_hand_long", ZERO))
    intents, targets, end = flight(plan)
    velocities = [(s, STILL) for s in ticks(0.0, end)]
    arming = [(s, ARMING_STATE_ARMED) for s in ticks(0.0, end, 0.5)]
    return intents, targets, velocities, arming, end


# ---------- helpers ----------
def test_segments_joins_runs_and_ends_the_last_at_end():
    intents = [
        (0.0, "NEUTRAL", "no_hand"),
        (0.1, "NEUTRAL", "no_hand"),
        (0.2, "MOVE_LEFT", "ok"),
        (0.3, "NEUTRAL", "no_hand"),
    ]
    assert segments(intents, 1.0) == [
        (0.0, 0.2, "NEUTRAL", "no_hand"),
        (0.2, 0.3, "MOVE_LEFT", "ok"),
        (0.3, 1.0, "NEUTRAL", "no_hand"),
    ]
    assert segments([], 1.0) == []


def test_same_intent_other_reason_is_a_new_segment():
    intents = [(0.0, "NEUTRAL", "no_hand"), (0.5, "NEUTRAL", "no_hand_long")]
    assert [s[3] for s in segments(intents, 1.0)] == ["no_hand", "no_hand_long"]


def test_targets_between_includes_both_ends():
    targets = [(0.0, "a"), (1.0, "b"), (2.0, "c"), (3.0, "d")]
    assert targets_between(targets, 1.0, 2.0) == ["b", "c"]


# ---------- gestures ----------
def test_every_move_shown_passes():
    intents, targets, _v, _a, end = full_run()
    checks = gesture_checks(intents, targets, end)
    assert len(checks) == len(REQUIRED_MOVES)
    assert all(c.ok for c in checks), checks
    assert "peak 0.300 m/s" in checks[0].detail


def test_move_never_shown_fails():
    intents, targets, end = flight([(2.0, "MOVE_LEFT", "ok", (0.0, 0.3, 0.0, 0.0))])
    check = gesture_check("MOVE_RIGHT", intents, targets, end)
    assert not check.ok
    assert check.detail == "never shown"


def test_move_shown_without_a_hand_reason_does_not_count():
    # NEUTRAL is the only intent without a hand; a move intent with another
    # reason is made up here only to show that the reason is read
    intents, targets, end = flight([(2.0, "MOVE_RIGHT", "unconfirmed", RIGHT)])
    assert not gesture_check("MOVE_RIGHT", intents, targets, end).ok


def test_move_shown_but_target_still_fails():
    intents, targets, end = flight([(2.0, "MOVE_RIGHT", "ok", ZERO)])
    check = gesture_check("MOVE_RIGHT", intents, targets, end)
    assert not check.ok
    assert "never moved" in check.detail


def test_move_the_wrong_way_fails():
    intents, targets, end = flight([(2.0, "MOVE_RIGHT", "ok", (0.0, 0.3, 0.0, 0.0))])
    assert not gesture_check("MOVE_RIGHT", intents, targets, end).ok


def test_descend_needs_a_negative_up():
    down = (0.0, 0.0, -0.2, 0.0)
    intents, targets, end = flight([(2.0, "DESCEND_ONLY", "ok", down)])
    check = gesture_check("DESCEND_ONLY", intents, targets, end)
    assert check.ok
    assert "-up" in check.name
    assert "peak 0.200 m/s" in check.detail


# ---------- hand loss ----------
def test_hand_losses_finds_the_loss_while_moving():
    intents, targets, _v, _a, end = full_run()
    losses = hand_losses(intents, targets, end)
    assert len(losses) == 1
    t, back = losses[0]
    assert back == end  # the hand never came back
    assert t == pytest.approx(end - 9.0)


def test_hand_back_ends_the_loss():
    intents, targets, end = flight(
        [
            (1.0, "MOVE_RIGHT", "ok", RIGHT),
            (1.0, "NEUTRAL", "no_hand", ZERO),
            (1.0, "MOVE_RIGHT", "ok", RIGHT),
        ]
    )
    assert hand_losses(intents, targets, end) == [(1.0, 2.0)]


def test_hand_back_unconfirmed_keeps_the_loss_going():
    # the hand is back but not confirmed yet: still NEUTRAL, the target stays
    # zero, so the loss lasts until a move is commanded again
    intents, targets, end = flight(
        [
            (1.0, "MOVE_RIGHT", "ok", RIGHT),
            (1.0, "NEUTRAL", "no_hand", ZERO),
            (0.5, "NEUTRAL", "unconfirmed", ZERO),
            (1.0, "MOVE_LEFT", "ok", (0.0, 0.3, 0.0, 0.0)),
        ]
    )
    assert hand_losses(intents, targets, end) == [(1.0, 2.5)]


def test_hand_back_before_the_zero_tick_still_passes():
    # PR #291 review: the hand shows again 30 ms after "no hand", before
    # mission_node's zero at +40 ms. The drone did the right thing.
    intents = [
        (9.0, "MOVE_FORWARD", "ok"),
        (10.0, "NEUTRAL", "no_hand"),
        (10.03, "NEUTRAL", "unconfirmed"),
    ]
    forward = (0.3, 0.0, 0.0, 0.0)
    targets = [(9.0 + i * 0.05, forward) for i in range(20)]
    targets += [(10.04 + i * 0.05, ZERO) for i in range(20)]
    losses = hand_losses(intents, targets, 12.0)
    assert losses == [(10.0, 12.0)]
    check = loss_zero_check(losses, targets)
    assert check.ok, check
    assert "slowest zero 40 ms" in check.detail


def test_no_hand_while_hovering_is_not_a_loss():
    intents, targets, end = flight(
        [(1.0, "ENGAGE", "ok", ZERO), (1.0, "NEUTRAL", "no_hand", ZERO)]
    )
    assert hand_losses(intents, targets, end) == []


def test_no_hand_at_the_start_is_not_a_loss():
    intents, targets, end = flight([(1.0, "NEUTRAL", "no_hand", ZERO)])
    assert hand_losses(intents, targets, end) == []


def test_no_hand_long_after_no_hand_is_the_same_loss():
    intents, targets, end = flight(
        [
            (1.0, "MOVE_RIGHT", "ok", RIGHT),
            (1.0, "NEUTRAL", "no_hand", ZERO),
            (1.0, "NEUTRAL", "no_hand_long", ZERO),
        ]
    )
    assert hand_losses(intents, targets, end) == [(1.0, end)]


def test_loss_with_no_target_before_it_is_left_out():
    intents = [(0.0, "MOVE_RIGHT", "ok"), (1.0, "NEUTRAL", "no_hand")]
    assert hand_losses(intents, [], 2.0) == []


def test_zero_one_tick_after_the_loss_passes():
    intents, targets, _v, _a, end = full_run()
    losses = hand_losses(intents, targets, end)
    check = loss_zero_check(losses, targets)
    assert check.ok, check
    assert "1 losses, slowest zero 50 ms" in check.detail


def test_no_loss_fails_the_zero_check():
    assert not loss_zero_check([], []).ok


def test_zero_too_late_fails():
    targets = [(0.9, RIGHT), (1.1, RIGHT), (1.3, ZERO)]
    check = loss_zero_check([(1.0, 5.0)], targets)
    assert not check.ok
    assert "300 ms" in check.detail


def test_never_zero_before_the_hand_is_back_fails():
    targets = [(0.9, RIGHT), (1.1, RIGHT), (2.5, ZERO)]
    check = loss_zero_check([(1.0, 2.0)], targets)
    assert not check.ok
    assert "never zero" in check.detail


def test_move_again_with_no_hand_fails():
    targets = [(0.9, RIGHT), (1.05, ZERO), (1.5, RIGHT)]
    check = loss_zero_check([(1.0, 3.0)], targets)
    assert not check.ok
    assert "a move again at +500 ms" in check.detail


def test_hover_judged_on_a_long_loss():
    velocities = [(s, STILL) for s in ticks(0.0, 10.0)]
    check = loss_hover_check([(1.0, 10.0)], velocities)
    assert check.ok
    assert check.detail.startswith("1 of 1 losses judged")


def test_hover_detail_gives_the_measured_speeds_not_the_limit():
    # inside the window (3.5-7.5 s) the highest speeds are 0.05 horizontal
    # (hypot(0.03, 0.04)) and 0.098 vertical; outside it, ignored
    velocities = [(s, STILL) for s in ticks(0.0, 10.0)]
    velocities.append((4.0, (0.03, 0.04, 0.0)))
    velocities.append((5.0, (0.0, 0.0, -0.098)))
    velocities.append((9.0, (0.5, 0.0, 0.5)))
    velocities.sort()
    check = loss_hover_check([(1.0, 10.0)], velocities)
    assert check.ok
    assert "max horizontal 0.050 m/s, vertical 0.098 m/s (<= 0.1)" in check.detail


def test_drifting_after_the_loss_fails():
    drifting = (0.3, 0.0, 0.0)
    velocities = [(s, drifting) for s in ticks(0.0, 10.0)]
    check = loss_hover_check([(1.0, 10.0)], velocities)
    assert not check.ok
    assert check.detail.startswith("loss at 1.000")
    assert "after the loss" in check.detail


def test_short_losses_are_not_judged():
    short = HOVER_FROM_SEC + HOVER_WINDOW_SEC - 0.5
    velocities = [(s, STILL) for s in ticks(0.0, 10.0)]
    check = loss_hover_check([(1.0, 1.0 + short)], velocities)
    assert not check.ok
    assert "none with the hand gone 6.5 s" in check.detail


def test_short_and_long_losses_judge_only_the_long():
    velocities = [(s, STILL) for s in ticks(0.0, 30.0)]
    check = loss_hover_check([(1.0, 2.0), (5.0, 20.0)], velocities)
    assert check.ok
    assert check.detail.startswith("1 of 2 losses judged")


# ---------- arming ----------
def test_armed_all_along_passes():
    arming = [(0.0, ARMING_STATE_ARMED), (1.0, ARMING_STATE_ARMED)]
    check = no_arming_check(arming)
    assert check.ok
    assert check.detail.startswith("armed at the start")


def test_never_armed_passes():
    check = no_arming_check([(0.0, DISARMED), (1.0, DISARMED)])
    assert check.ok
    assert check.detail.startswith("never armed")


def test_arming_during_the_recording_fails():
    arming = [(0.0, ARMING_STATE_ARMED), (1.0, DISARMED), (2.0, ARMING_STATE_ARMED)]
    check = no_arming_check(arming)
    assert not check.ok
    assert "armed 1 times" in check.detail


def test_no_vehicle_status_fails():
    assert not no_arming_check([]).ok


# ---------- the rosbag ----------
def test_bag_written_passes():
    files = {"metadata.yaml": 10256, "bag_0.mcap": 2_422_814}
    check = bag_check(True, files)
    assert check.ok
    assert check.detail == "2.4 MB of MCAP"


def test_bag_recorder_died_fails():
    files = {"metadata.yaml": 10256, "bag_0.mcap": 2_422_814}
    check = bag_check(False, files)
    assert not check.ok
    assert "stopped before the end" in check.detail


def test_bag_without_metadata_fails():
    check = bag_check(True, {"bag_0.mcap": 100})
    assert not check.ok
    assert "metadata.yaml" in check.detail


def test_bag_with_no_data_fails():
    assert not bag_check(True, {"metadata.yaml": 10, "bag_0.mcap": 0}).ok
    assert not bag_check(True, {"metadata.yaml": 10}).ok
    assert not bag_check(True, {}).ok


# ---------- the whole run ----------
def test_full_run_passes_every_check():
    checks = all_checks(*full_run())
    assert [c.ok for c in checks] == [True] * len(checks), checks
    # 5 moves, the speed limits, the hand loss (zero, hover), the arming
    assert len(checks) == len(REQUIRED_MOVES) + 4


def test_full_run_too_fast_fails_the_limits():
    intents, targets, velocities, arming, end = full_run()
    fast = [(t, (v[0], v[1] * 2.0, v[2], v[3])) for t, v in targets]
    checks = all_checks(intents, fast, velocities, arming, end)
    limits = [c for c in checks if "REQ-CTL-001" in c.name]
    assert len(limits) == 1
    assert not limits[0].ok
