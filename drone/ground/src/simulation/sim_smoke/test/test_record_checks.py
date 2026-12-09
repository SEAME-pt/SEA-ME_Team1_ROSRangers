"""Unit tests of record_checks (make sim-record, #202; no ROS, no PX4)."""

import math

import pytest
from sim_smoke.record_checks import (
    ARMING_STATE_ARMED,
    HOVER_FROM_SEC,
    HOVER_WINDOW_SEC,
    MIN_HOVER_HEIGHT_M,
    REQUIRED_MOVES,
    all_checks,
    bag_check,
    drone_motion,
    gesture_check,
    gesture_checks,
    hand_losses,
    loss_hover_check,
    loss_zero_check,
    no_arming_check,
    position_at,
    segments,
    targets_between,
)

DT = 0.05  # mission_node's 20 Hz
ZERO = (0.0, 0.0, 0.0, 0.0)
RIGHT = (0.0, -0.3, 0.0, 0.0)
FORWARD = (0.3, 0.0, 0.0, 0.0)
STILL = (0.0, 0.0, 0.0)  # PX4 velocity, NED
DISARMED = 1
MASK = 15  # config/sim.yaml
TAKE_OFF_DOWN = -1.7  # PX4's down after sim_start.sh's take-off: 1.7 m up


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


def follow(targets, end, heading=0.0, down=TAKE_OFF_DOWN):
    """PX4 positions (t, (north, east, down, heading)) of a drone that flies
    each target exactly, at 20 Hz. The target is body FLU; with heading h
    (from north, clockwise) forward is (cos h, sin h) in (north, east) and
    left is (sin h, -cos h). Example: heading 0, left 0.3 m/s -> east -0.3."""
    north = 0.0
    east = 0.0
    values = ZERO
    index = 0
    positions = []
    for s in ticks(0.0, end):
        while index < len(targets) and targets[index][0] <= s:
            values = targets[index][1]
            index += 1
        positions.append((s, (north, east, down, heading)))
        forward, left, up, _yaw = values
        north += (forward * math.cos(heading) + left * math.sin(heading)) * DT
        east += (forward * math.sin(heading) - left * math.cos(heading)) * DT
        down -= up * DT
    return positions


def judge(intent, intents, targets, end, positions=None, mask=MASK):
    """gesture_check with a drone that follows the targets by default."""
    if positions is None:
        positions = follow(targets, end)
    return gesture_check(intent, intents, targets, positions, mask, end)


def full_run():
    """Every move of #202, then a hand loss long enough for the hover, flown
    by a drone that follows each target. all_checks' arguments."""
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
    positions = follow(targets, end)
    arming = [(s, ARMING_STATE_ARMED) for s in ticks(0.0, end, 0.5)]
    return intents, targets, velocities, positions, MASK, arming, end


def hovering(end, height=1.7):
    """Still PX4 velocities and positions at `height` m, 20 Hz until `end`."""
    velocities = [(s, STILL) for s in ticks(0.0, end)]
    positions = [(s, (0.0, 0.0, -height, 0.0)) for s in ticks(0.0, end)]
    return velocities, positions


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


def test_position_at_takes_the_last_sample_before():
    positions = [(1.0, "a"), (2.0, "b"), (3.0, "c")]
    assert position_at(positions, 2.5) == "b"
    assert position_at(positions, 3.0) == "c"
    assert position_at(positions, 0.5) == "a"  # none before: the first after
    assert position_at([], 1.0) is None


def test_drone_motion_is_in_the_body_frame_at_the_start():
    # heading 90 deg (east): 1 m east is 1 m forward, 0.5 m north is 0.5 m
    # left, and down from -1.7 to -1.9 is 0.2 m up
    east = math.pi / 2.0
    positions = [(0.0, (0.0, 0.0, -1.7, east)), (2.0, (0.5, 1.0, -1.9, east))]
    (forward, left, up), turned = drone_motion(positions, 0.0, 2.0)
    assert forward == pytest.approx(1.0)
    assert left == pytest.approx(0.5)
    assert up == pytest.approx(0.2)
    assert turned == pytest.approx(0.0)
    assert drone_motion(positions, 0.5, 1.5) is None  # no sample inside


# ---------- gestures ----------
def test_every_move_shown_passes():
    intents, targets, _v, positions, mask, _a, end = full_run()
    checks = gesture_checks(intents, targets, positions, mask, end)
    assert len(checks) == len(REQUIRED_MOVES)
    assert all(c.ok for c in checks), checks
    assert "target peak 0.300 m/s" in checks[0].detail
    # 0.3 m/s for 2 s, less the tick mission_node takes to answer: 0.59 m
    assert "drone over 2.0 s: forward +0.59 m" in checks[0].detail


def test_move_never_shown_fails():
    intents, targets, end = flight([(2.0, "MOVE_LEFT", "ok", (0.0, 0.3, 0.0, 0.0))])
    check = judge("MOVE_RIGHT", intents, targets, end)
    assert not check.ok
    assert check.detail == "never shown"


def test_move_shown_without_a_hand_reason_does_not_count():
    # NEUTRAL is the only intent without a hand; a move intent with another
    # reason is made up here only to show that the reason is read
    intents, targets, end = flight([(2.0, "MOVE_RIGHT", "unconfirmed", RIGHT)])
    assert not judge("MOVE_RIGHT", intents, targets, end).ok


def test_move_shown_but_target_still_fails():
    intents, targets, end = flight([(2.0, "MOVE_RIGHT", "ok", ZERO)])
    check = judge("MOVE_RIGHT", intents, targets, end)
    assert not check.ok
    assert "never moved" in check.detail


def test_move_the_wrong_way_fails():
    intents, targets, end = flight([(2.0, "MOVE_RIGHT", "ok", (0.0, 0.3, 0.0, 0.0))])
    assert not judge("MOVE_RIGHT", intents, targets, end).ok


def test_descend_needs_a_negative_up():
    down = (0.0, 0.0, -0.2, 0.0)
    intents, targets, end = flight([(2.0, "DESCEND_ONLY", "ok", down)])
    check = judge("DESCEND_ONLY", intents, targets, end)
    assert check.ok
    assert "-up" in check.name
    assert "target peak 0.200 m/s" in check.detail
    assert "up -0.39 m" in check.detail  # 0.2 m/s for 1.95 s


def test_target_moves_but_the_drone_does_not_fails():
    # PR #291 review: the controller dead, PX4 holding its point while the
    # targets still follow the gestures
    intents, targets, end = flight([(3.0, "MOVE_FORWARD", "ok", FORWARD)])
    held = [(s, (0.0, 0.0, TAKE_OFF_DOWN, 0.0)) for s in ticks(0.0, end)]
    check = judge("MOVE_FORWARD", intents, targets, end, positions=held)
    assert not check.ok
    assert "target peak 0.300 m/s" in check.detail
    assert "forward +0.00 m" in check.detail


def test_drone_moving_the_wrong_way_fails():
    intents, targets, end = flight([(3.0, "MOVE_FORWARD", "ok", FORWARD)])
    backward = [(t, (-v[0], v[1], v[2], v[3])) for t, v in targets]
    positions = follow(backward, end)
    assert not judge("MOVE_FORWARD", intents, targets, end, positions=positions).ok


def test_drone_moves_forward_whatever_its_heading():
    intents, targets, end = flight([(3.0, "MOVE_FORWARD", "ok", FORWARD)])
    positions = follow(targets, end, heading=math.radians(135.0))
    assert judge("MOVE_FORWARD", intents, targets, end, positions=positions).ok


def test_drone_judged_over_the_longest_time_shown():
    # a short burst (0.5 s, 0.15 m: too little alone), then 3 s
    intents, targets, end = flight(
        [
            (0.5, "MOVE_FORWARD", "ok", FORWARD),
            (1.0, "NEUTRAL", "no_hand", ZERO),
            (3.0, "MOVE_FORWARD", "ok", FORWARD),
        ]
    )
    check = judge("MOVE_FORWARD", intents, targets, end)
    assert check.ok, check
    assert "shown 3.5 s" in check.detail
    assert "drone over 3.0 s" in check.detail


def test_no_mask_or_an_unknown_mask_fails():
    intents, targets, end = flight([(3.0, "MOVE_FORWARD", "ok", FORWARD)])
    check = judge("MOVE_FORWARD", intents, targets, end, mask=None)
    assert not check.ok
    assert "mask None" in check.detail
    assert not judge("MOVE_FORWARD", intents, targets, end, mask=7).ok


def test_descend_outside_the_mask_fails():
    # mask 11: the ground does not own up, so the descend cannot pass
    down = (0.0, 0.0, -0.2, 0.0)
    intents, targets, end = flight([(3.0, "DESCEND_ONLY", "ok", down)])
    assert not judge("DESCEND_ONLY", intents, targets, end, mask=11).ok


def test_no_position_while_shown_fails():
    intents, targets, end = flight([(3.0, "MOVE_FORWARD", "ok", FORWARD)])
    check = judge("MOVE_FORWARD", intents, targets, end, positions=[])
    assert not check.ok
    assert "no PX4 position" in check.detail


# ---------- hand loss ----------
def test_hand_losses_finds_the_loss_while_moving():
    intents, targets, _v, _p, _m, _a, end = full_run()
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


def test_two_losses_are_both_found_and_judged():
    intents, targets, end = flight(
        [
            (1.0, "MOVE_RIGHT", "ok", RIGHT),
            (1.0, "NEUTRAL", "no_hand", ZERO),
            (1.0, "MOVE_FORWARD", "ok", FORWARD),
            (1.0, "NEUTRAL", "no_hand", ZERO),
        ]
    )
    losses = hand_losses(intents, targets, end)
    assert losses == [(1.0, 2.0), (3.0, end)]
    check = loss_zero_check(losses, targets)
    assert check.ok
    assert check.detail.startswith("2 losses")


def test_second_loss_too_slow_fails_the_zero_check():
    targets = [(0.9, RIGHT), (1.05, ZERO), (2.9, RIGHT), (3.1, RIGHT), (3.3, ZERO)]
    check = loss_zero_check([(1.0, 2.5), (3.0, 6.0)], targets)
    assert not check.ok
    assert "300 ms" in check.detail


def test_zero_stamped_before_the_intent_arrived_still_counts_the_loss():
    # mission_node stamps its zero 10 ms before the recorder receives the
    # "no hand" intent (DDS delivery): the target one tick before the loss
    # tells that the drone was moving
    intents = [(9.0, "MOVE_RIGHT", "ok"), (10.0, "NEUTRAL", "no_hand")]
    targets = [(9.0 + i * DT, RIGHT) for i in range(20)]  # up to 9.95
    targets += [(9.99 + i * DT, ZERO) for i in range(20)]
    losses = hand_losses(intents, targets, 11.0)
    assert losses == [(10.0, 11.0)]
    assert loss_zero_check(losses, targets).ok


def test_move_stamped_just_before_the_command_arrived_is_not_a_move_again():
    # mission_node answers the new MOVE_RIGHT 20 ms before the recorder
    # receives that intent: within one tick, so it is the new move
    targets = [(0.9, RIGHT), (1.05, ZERO), (1.98, RIGHT)]
    assert loss_zero_check([(1.0, 2.0)], targets).ok


def test_zero_limit_edge():
    # 240 ms passes, 260 ms fails (limit 250 ms)
    on_time = [(0.9, RIGHT), (1.24, ZERO)]
    late = [(0.9, RIGHT), (1.26, ZERO)]
    assert loss_zero_check([(1.0, 5.0)], on_time).ok
    assert not loss_zero_check([(1.0, 5.0)], late).ok


def test_loss_with_no_target_before_it_is_left_out():
    intents = [(0.0, "MOVE_RIGHT", "ok"), (1.0, "NEUTRAL", "no_hand")]
    assert hand_losses(intents, [], 2.0) == []


def test_zero_one_tick_after_the_loss_passes():
    intents, targets, _v, _p, _m, _a, end = full_run()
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


def test_never_zero_before_a_move_again_fails():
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
    velocities, positions = hovering(10.0)
    check = loss_hover_check([(1.0, 10.0)], velocities, positions)
    assert check.ok
    assert check.detail.startswith("1 of 1 losses judged")
    assert "lowest height 1.70 m (>= 0.5)" in check.detail


def test_hover_on_the_ground_fails():
    # landed after a descend: still, but on the ground (PR #291 review)
    velocities, positions = hovering(10.0, height=0.05)
    check = loss_hover_check([(1.0, 10.0)], velocities, positions)
    assert not check.ok
    assert "on the ground" in check.detail


def test_hover_at_the_height_limit_passes():
    velocities, positions = hovering(10.0, height=MIN_HOVER_HEIGHT_M)
    assert loss_hover_check([(1.0, 10.0)], velocities, positions).ok


def test_hover_without_a_height_fails():
    velocities, _positions = hovering(10.0)
    check = loss_hover_check([(1.0, 10.0)], velocities, [])
    assert not check.ok
    assert "no PX4 height" in check.detail


def test_hover_detail_gives_the_measured_speeds_not_the_limit():
    # inside the window (3.5-7.5 s) the highest speeds are 0.05 horizontal
    # (hypot(0.03, 0.04)) and 0.098 vertical; outside it, ignored
    velocities, positions = hovering(10.0)
    velocities.append((4.0, (0.03, 0.04, 0.0)))
    velocities.append((5.0, (0.0, 0.0, -0.098)))
    velocities.append((9.0, (0.5, 0.0, 0.5)))
    velocities.sort()
    check = loss_hover_check([(1.0, 10.0)], velocities, positions)
    assert check.ok
    assert "max horizontal 0.050 m/s, vertical 0.098 m/s (<= 0.1)" in check.detail


def test_drifting_after_the_loss_fails():
    drifting = (0.3, 0.0, 0.0)
    velocities = [(s, drifting) for s in ticks(0.0, 10.0)]
    _still, positions = hovering(10.0)
    check = loss_hover_check([(1.0, 10.0)], velocities, positions)
    assert not check.ok
    assert check.detail.startswith("loss at 1.000")
    assert "after the loss" in check.detail


def test_short_losses_are_not_judged():
    short = HOVER_FROM_SEC + HOVER_WINDOW_SEC - 0.5
    velocities, positions = hovering(10.0)
    check = loss_hover_check([(1.0, 1.0 + short)], velocities, positions)
    assert not check.ok
    assert "none with no move for 6.5 s" in check.detail


def test_short_and_long_losses_judge_only_the_long():
    velocities, positions = hovering(30.0)
    check = loss_hover_check([(1.0, 2.0), (5.0, 20.0)], velocities, positions)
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


def test_arming_on_the_first_change_fails():
    arming = [(0.0, DISARMED), (0.5, ARMING_STATE_ARMED), (1.0, ARMING_STATE_ARMED)]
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
    # 5 moves, the speed limits, the hand loss (zero, hover), the arming;
    # the rosbag's check is added by record_scenario
    assert len(checks) == len(REQUIRED_MOVES) + 4


def test_full_run_too_fast_fails_the_limits():
    intents, targets, velocities, positions, mask, arming, end = full_run()
    fast = [(t, (v[0], v[1] * 2.0, v[2], v[3])) for t, v in targets]
    checks = all_checks(intents, fast, velocities, positions, mask, arming, end)
    limits = [c for c in checks if "REQ-CTL-001" in c.name]
    assert len(limits) == 1
    assert not limits[0].ok
