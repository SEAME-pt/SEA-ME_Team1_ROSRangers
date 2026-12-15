"""Which detections may give a target (REQ-SAF-025). No ROS needed.

A detection older than max_age_s, stamped in the future, or below
min_confidence gives no target: the mission then holds. The values are not
set yet (REQ-SAF-025 "value TBD"), so the caller always passes them.
The confidence limit is a proposal until the Track C design note sets the
message. stamp_s and now_s must come from the same clock: any stamp ahead of
now_s, even by 1 ms, is dropped.
"""

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Detection:
    label: str  # "debris", "person", ... (ADR-026)
    confidence: float  # 0..1
    u: float  # image column, pixels
    v: float  # image row, pixels
    stamp_s: float  # the frame's timestamp, seconds


def usable(detections, now_s, max_age_s, min_confidence):
    """The detections that may give a target, in the order given.

    Written as "keep only if inside the limits", so a NaN stamp or confidence
    fails every comparison and is dropped too. A NaN or infinite u, v,
    confidence or stamp is dropped as well, whatever the limits: it would
    become a NaN target.
    """
    kept = []
    for detection in detections:
        age_s = now_s - detection.stamp_s
        fresh = 0.0 <= age_s <= max_age_s
        confident = detection.confidence >= min_confidence
        numbers = (detection.u, detection.v, detection.confidence, detection.stamp_s)
        finite = all(math.isfinite(x) for x in numbers)
        if fresh and confident and finite:
            kept.append(detection)
    return kept
