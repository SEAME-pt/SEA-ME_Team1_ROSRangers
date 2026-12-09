"""Checks of a live gesture run in PX4 SITL (make sim-record, #202), with NO ROS imports.

record_scenario.py records what the chain did while the operator flies the
simulated drone with webcam gestures; these functions judge it, so the
pass/fail rules are unit-tested on any machine. Every check returns a
smoke_checks.Check: name, ok, and a one-line detail with the measured values.

    gestures     each move of #202 was shown and moved mission_node's target
                 the right way: forward, backward, left, right, descend
    REQ-CTL-001  commanded speeds within the mission limits (smoke_checks)
    REQ-SAF-017  losing the hand: mission_node's zero target within 0.25 s of
                 intent_node's "no hand", then the drone hovers
    Safety Rules gestures never arm: PX4 is armed by sim_start.sh before the
                 recording starts, and never armed again during it

The samples, all on the wall clock every container shares:
    intents     (receive time, intent, reason) of /gesture/intent
    targets     (header.stamp, (vx, vy, vz, wz)) of /mission/velocity_target
    velocities  (receive time, (v_north, v_east, v_down)) PX4 measured
    arming      (receive time, arming_state) of PX4's vehicle status
"""

import math

from sim_smoke import smoke_checks as sc
from sim_smoke.smoke_checks import Check

# The moves #202 asks for: intent -> (axis of the target, sign). The target
# is body FLU: x forward, y left, z up (mission_node, "04 Mission Node" §5).
REQUIRED_MOVES = {
    "MOVE_FORWARD": (0, +1),
    "MOVE_BACKWARD": (0, -1),
    "MOVE_LEFT": (1, +1),
    "MOVE_RIGHT": (1, -1),
    "DESCEND_ONLY": (2, -1),
}
AXIS_NAMES = ("forward", "left", "up")
HAND_REASON = "ok"  # intent_node's reason while a hand gives a mapped gesture
# intent_node's reasons once the hand is gone ("03 Intent Node" §4)
NO_HAND_REASONS = ("no_hand", "no_hand_long")
# intent_node's intent for "do nothing": no hand, a hand not yet confirmed,
# an unmapped gesture. mission_node's target stays zero for all of them.
NEUTRAL = "NEUTRAL"
# A target published up to one tick after the intent changed still belongs
# to the old one: mission_node answers on its next 20 Hz tick.
TICK_SEC = 1.0 / sc.RATE_HZ
# The hover after a hand loss is judged as in make sim-smoke: from 2.5 s after
# it (the controller has stopped the move by then), for 4 s. A move commanded
# again sooner leaves that loss unjudged for the hover (its zero is still
# judged).
HOVER_FROM_SEC = 2.5
HOVER_WINDOW_SEC = 4.0
ARMING_STATE_ARMED = 2  # px4_msgs VehicleStatus.ARMING_STATE_ARMED


def segments(intents, end):
    """intents: (t, intent, reason), in time order. Runs of the same
    (intent, reason) as (start, stop, intent, reason); the last run stops at
    `end` (the end of the recording)."""
    runs = []
    for t, intent, reason in intents:
        if runs and runs[-1][2:] == [intent, reason]:
            continue
        if runs:
            runs[-1][1] = t
        runs.append([t, end, intent, reason])
    return [tuple(run) for run in runs]


def targets_between(targets, start, stop):
    """targets: (t, values). Those with start <= t <= stop."""
    return [values for t, values in targets if start <= t <= stop]


# ---------- gestures ----------
def gesture_check(intent, intents, targets, end):
    """One move of REQUIRED_MOVES: shown with a hand (reason ok) and the target
    moved along its axis with its sign while it was shown."""
    axis, sign = REQUIRED_MOVES[intent]
    if sign > 0:
        direction = f"+{AXIS_NAMES[axis]}"
    else:
        direction = f"-{AXIS_NAMES[axis]}"
    name = f"gesture {intent} -> target {direction} (#202)"
    shown = [
        (start, stop)
        for start, stop, got, reason in segments(intents, end)
        if got == intent and reason == HAND_REASON
    ]
    if not shown:
        return Check(name, False, "never shown")
    seconds = sum(stop - start for start, stop in shown)
    peak = 0.0
    for start, stop in shown:
        for values in targets_between(targets, start, stop + TICK_SEC):
            along = values[axis] * sign
            if along > peak:
                peak = along
    if peak <= sc.EPS:
        return Check(
            name, False, f"shown {seconds:.1f} s, the target never moved that way"
        )
    return Check(name, True, f"shown {seconds:.1f} s, peak {peak:.3f} m/s")


def gesture_checks(intents, targets, end):
    return [gesture_check(i, intents, targets, end) for i in REQUIRED_MOVES]


# ---------- REQ-SAF-017: losing the hand ----------
def hand_losses(intents, targets, end):
    """The moments intent_node says the hand is gone while the drone was told
    to move: (t, back) with t the first "no hand" intent and `back` the next
    intent that commands something again, any intent but NEUTRAL (or `end`).
    A hand that comes back shows "unconfirmed" first, still NEUTRAL: the
    target stays zero, so the loss goes on. A loss while the target was
    already zero (hovering) shows nothing and is left out."""
    losses = []
    runs = segments(intents, end)
    for i, (start, _stop, _intent, reason) in enumerate(runs):
        if reason not in NO_HAND_REASONS:
            continue
        if i == 0 or runs[i - 1][3] in NO_HAND_REASONS:
            continue  # no hand before either: not a loss
        before = [values for t, values in targets if t <= start]
        if not before or sc.is_zero(before[-1]):
            continue
        back = end
        for later in runs[i + 1 :]:
            if later[2] != NEUTRAL:
                back = later[0]
                break
        losses.append((start, back))
    return losses


def loss_zero_check(losses, targets):
    """Each loss: mission_node's target is zero within LOSS_LIMIT_SEC of the
    "no hand" intent and stays zero until the hand is back."""
    name = "hand lost -> zero target (REQ-SAF-017): mission_node output"
    if not losses:
        return Check(name, False, "the hand was never lost while moving")
    worst = 0.0
    for t, back in losses:
        t_zero = sc.first_zero_after(targets, t)
        if t_zero is None or t_zero > back:
            return Check(
                name, False, f"loss at {t:.3f}: never zero before the hand came back"
            )
        moved = [s for s, v in targets if t_zero < s < back and not sc.is_zero(v)]
        if moved:
            return Check(
                name,
                False,
                f"loss at {t:.3f}: zero at +{(t_zero - t) * 1000:.0f} ms, then a move "
                f"again at +{(moved[0] - t) * 1000:.0f} ms with no hand",
            )
        if t_zero - t > worst:
            worst = t_zero - t
    ok = worst <= sc.LOSS_LIMIT_SEC
    detail = (
        f"{len(losses)} losses, slowest zero {worst * 1000:.0f} ms "
        f"(<= {sc.LOSS_LIMIT_SEC * 1000:.0f} ms)"
    )
    return Check(name, ok, detail)


def loss_hover_check(losses, velocities):
    """Each loss with no hand for HOVER_FROM_SEC + HOVER_WINDOW_SEC: the drone
    hovers over that window (smoke_checks.hover_check). Shorter losses are
    counted, not judged. The detail gives the highest measured speeds over
    the judged windows, so a pass close to the limit shows."""
    name = "hand lost -> the drone hovers (REQ-SAF-017)"
    judged = 0
    horizontal = 0.0
    vertical = 0.0
    for t, back in losses:
        start = t + HOVER_FROM_SEC
        stop = start + HOVER_WINDOW_SEC
        if back < stop:
            continue
        window = [v for s, v in velocities if start <= s <= stop]
        check = sc.hover_check(window, after="the loss")
        if not check.ok:
            return Check(name, False, f"loss at {t:.3f}: {check.detail}")
        judged += 1
        # hover_check passed, so the window has samples and all are finite
        for v_north, v_east, v_down in window:
            horizontal = max(horizontal, math.hypot(v_north, v_east))
            vertical = max(vertical, abs(v_down))
    if judged == 0:
        need = HOVER_FROM_SEC + HOVER_WINDOW_SEC
        return Check(
            name,
            False,
            f"{len(losses)} losses, none with the hand gone {need:.1f} s or more",
        )
    detail = (
        f"{judged} of {len(losses)} losses judged, max horizontal "
        f"{horizontal:.3f} m/s, vertical {vertical:.3f} m/s (<= {sc.HOVER_MPS})"
    )
    return Check(name, True, detail)


# ---------- Safety Rules: gestures never arm ----------
def no_arming_check(arming):
    """arming: (t, arming_state). PX4 never goes from disarmed to armed
    during the recording (sim_start.sh armed it before)."""
    name = "gestures never arm (Safety Rules)"
    if not arming:
        return Check(name, False, "no PX4 vehicle status")
    armings = []
    for (_t0, before), (t1, after) in zip(arming, arming[1:]):
        if before != ARMING_STATE_ARMED and after == ARMING_STATE_ARMED:
            armings.append(t1)
    if armings:
        return Check(name, False, f"armed {len(armings)} times during the recording")
    if arming[0][1] == ARMING_STATE_ARMED:
        state = "armed at the start"
    else:
        state = "never armed"
    return Check(name, True, f"{state}, no arming during it, {len(arming)} samples")


# ---------- #202's evidence: the rosbag ----------
def bag_check(running_at_stop, files):
    """running_at_stop: ros2 bag record was still running when the recording
    ended (it did not die on the way). files: {name: size in bytes} of the
    bag folder after it stopped. Passes with metadata.yaml and a non-empty
    .mcap file."""
    name = "rosbag written (#202 evidence)"
    if not running_at_stop:
        return Check(name, False, "ros2 bag record had stopped before the end")
    if "metadata.yaml" not in files:
        return Check(name, False, "no metadata.yaml in bag/")
    mcap = sum(size for f, size in files.items() if f.endswith(".mcap"))
    if mcap <= 0:
        return Check(name, False, "no data: the .mcap file is missing or empty")
    return Check(name, True, f"{mcap / 1e6:.1f} MB of MCAP")


def all_checks(intents, targets, velocities, arming, end):
    """Every check of make sim-record, in the order of #202's criteria."""
    checks = gesture_checks(intents, targets, end)
    checks.append(sc.limits_check([values for _t, values in targets]))
    losses = hand_losses(intents, targets, end)
    checks.append(loss_zero_check(losses, targets))
    checks.append(loss_hover_check(losses, velocities))
    checks.append(no_arming_check(arming))
    return checks
