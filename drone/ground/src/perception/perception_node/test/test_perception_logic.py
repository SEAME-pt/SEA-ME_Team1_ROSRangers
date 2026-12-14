"""Unit tests for the detection filter (REQ-SAF-025). No ROS needed.

Run with:  python3 -m pytest test -q        (from the package folder)
"""

import math

from perception_node.perception_logic import Detection, usable

NOW = 100.0
MAX_AGE = 0.5
MIN_CONF = 0.6


def det(confidence=0.9, stamp_s=NOW, label="debris"):
    return Detection(
        label=label, confidence=confidence, u=320.0, v=240.0, stamp_s=stamp_s
    )


def keep(*detections):
    return usable(list(detections), NOW, MAX_AGE, MIN_CONF)


def test_fresh_confident_detection_is_kept():
    d = det()
    assert keep(d) == [d]


def test_limits_are_inclusive():
    d = det(confidence=MIN_CONF, stamp_s=NOW - MAX_AGE)
    assert keep(d) == [d]


def test_stale_detection_gives_no_target():
    assert keep(det(stamp_s=NOW - MAX_AGE - 0.01)) == []


def test_future_stamp_gives_no_target():
    assert keep(det(stamp_s=NOW + 0.01)) == []


def test_low_confidence_gives_no_target():
    assert keep(det(confidence=MIN_CONF - 0.01)) == []


def test_nan_stamp_or_confidence_gives_no_target():
    assert keep(det(stamp_s=math.nan), det(confidence=math.nan)) == []


def test_no_detection_gives_no_target():
    assert keep() == []


def test_order_is_kept_and_bad_ones_dropped():
    person = det(label="person", confidence=0.7)
    stale = det(stamp_s=NOW - 1.0)
    debris = det(label="debris", confidence=0.95)
    assert keep(person, stale, debris) == [person, debris]
