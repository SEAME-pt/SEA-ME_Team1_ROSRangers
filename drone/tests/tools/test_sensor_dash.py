"""sensor_dash.py: MSP decoding, the page JSON, the CSV row and the poll loop."""

import json
import pathlib
import struct
import sys
import time
import urllib.request

import pytest

sys.path.insert(
    0, str(pathlib.Path(__file__).resolve().parents[3] / "drone" / "tools" / "bench")
)

import sensor_dash  # noqa: E402
from sensor_dash import (  # noqa: E402
    MSP_ALTITUDE,
    MSP_MOTOR,
    MSP_SONAR_ALTITUDE,
    Poller,
    Values,
    csv_row,
    decode_altitude,
    decode_analog,
    decode_motors,
    decode_range,
)

from flight_interface import msp  # noqa: E402  (path set by sensor_dash)

# ---------- decoders ----------


def test_range_positive_is_cm():
    assert decode_range(struct.pack("<i", 123)) == 123


@pytest.mark.parametrize("value", [-1, -2])
def test_range_negative_is_no_reading(value):
    assert decode_range(struct.pack("<i", value)) is None


def test_range_short_payload():
    assert decode_range(b"\x01\x02") is None


def test_altitude_and_vario():
    assert decode_altitude(struct.pack("<ih", -15, 42)) == (-15, 42)
    assert decode_altitude(b"\x00" * 5) is None


def test_motors_first_four_of_eight():
    p = struct.pack("<8H", 1100, 1200, 1300, 1400, 0, 0, 0, 0)
    assert decode_motors(p) == [1100, 1200, 1300, 1400]
    assert decode_motors(b"\x00" * 7) is None


def test_analog_layout():
    # vbat u8 (0.1 V), mAh u16, rssi u16, amperage i16 (0.01 A), voltage u16 (0.01 V)
    p = struct.pack("<BHHhH", 158, 432, 0, 175, 1583)
    assert decode_analog(p) == {"vbat_v": 15.83, "amps": 1.75, "mah": 432}
    assert decode_analog(p[:8]) is None


# ---------- Values and the snapshot ----------


def status_payload(armed: bool) -> bytes:
    flags = 1 if armed else 0
    return struct.pack("<HHHI", 125, 0, 0, flags)


def test_snapshot_before_any_reply():
    v = Values(start=100.0)
    s = v.snapshot(101.0)
    assert s["t"] == 1.0
    assert s["attitude"] is None
    assert s["range_cm"] is None
    assert all(age is None for age in s["ages_ms"].values())
    json.dumps(s)  # the page reads it as JSON


def test_snapshot_after_replies():
    v = Values(start=0.0)
    assert v.on_reply(msp.MSP_ATTITUDE, struct.pack("<hhh", 123, -45, 270), 1.0)
    assert v.on_reply(MSP_SONAR_ALTITUDE, struct.pack("<i", 87), 1.0)
    assert v.on_reply(MSP_ALTITUDE, struct.pack("<ih", 80, -3), 1.0)
    assert v.on_reply(MSP_MOTOR, struct.pack("<8H", *([1040] * 8)), 1.0)
    assert v.on_reply(msp.MSP_RC, struct.pack("<8H", *range(1000, 1800, 100)), 1.0)
    assert v.on_reply(msp.MSP_ANALOG, struct.pack("<BHHhH", 0, 10, 0, 50, 1600), 1.0)
    assert v.on_reply(msp.MSP_STATUS, status_payload(True), 1.0)
    s = v.snapshot(1.25)
    assert s["attitude"] == {"roll": 12.3, "pitch": -4.5, "heading": 270}
    assert s["range_cm"] == 87
    assert (s["alt_cm"], s["vario_cms"]) == (80, -3)
    assert s["motors"] == [1040] * 4
    assert s["rc"] == list(range(1000, 1800, 100))
    assert (s["vbat_v"], s["amps"], s["mah"]) == (16.0, 0.5, 10)
    assert s["armed"] is True
    assert s["ages_ms"]["attitude"] == 250
    json.dumps(s)


def test_range_no_reading_is_kept_as_none_with_an_age():
    v = Values(start=0.0)
    assert v.on_reply(MSP_SONAR_ALTITUDE, struct.pack("<i", -1), 2.0)
    s = v.snapshot(2.1)
    assert s["range_cm"] is None
    assert s["ages_ms"]["range"] == 100


def test_short_payloads_are_refused():
    v = Values(start=0.0)
    assert not v.on_reply(msp.MSP_ATTITUDE, b"\x00\x00", 1.0)
    assert not v.on_reply(MSP_SONAR_ALTITUDE, b"\x00", 1.0)
    assert not v.on_reply(msp.MSP_STATUS, b"\x00" * 9, 1.0)
    assert not v.on_reply(250, b"", 1.0)
    assert v.snapshot(1.0)["attitude"] is None


def test_csv_row_blank_cells_when_unknown():
    v = Values(start=0.0)
    row = csv_row(v.snapshot(0.5))
    assert len(row) == len(sensor_dash.CSV_FIELDS)
    assert row[0] == 0.5
    assert all(cell == "" for cell in row[1:])


def test_csv_row_values():
    v = Values(start=0.0)
    v.on_reply(msp.MSP_ATTITUDE, struct.pack("<hhh", 10, 20, 30), 1.0)
    v.on_reply(msp.MSP_STATUS, status_payload(False), 1.0)
    row = dict(zip(sensor_dash.CSV_FIELDS, csv_row(v.snapshot(1.0))))
    assert (row["roll_deg"], row["pitch_deg"], row["heading_deg"]) == (1.0, 2.0, 30)
    assert row["armed"] == 0


# ---------- the poll loop against a fake FC ----------


class FakeFc:
    """Answers each MSP request like the FC; `silent` commands get no answer."""

    def __init__(self, silent=()):
        self.out = b""
        self.sent = []
        self.silent = set(silent)

    def write(self, data: bytes) -> None:
        cmd = data[4]
        self.sent.append(cmd)
        if cmd in self.silent:
            return
        answers = {
            msp.MSP_ATTITUDE: struct.pack("<hhh", 5, 6, 7),
            MSP_SONAR_ALTITUDE: struct.pack("<i", 42),
            MSP_ALTITUDE: struct.pack("<ih", 40, 1),
            MSP_MOTOR: struct.pack("<8H", *([1000] * 8)),
            msp.MSP_RC: struct.pack("<8H", *([1500] * 8)),
            msp.MSP_ANALOG: struct.pack("<BHHhH", 0, 0, 0, 0, 1650),
            msp.MSP_STATUS: status_payload(False),
        }
        self.out += msp.encode_response(cmd, answers[cmd])

    def read(self, n: int) -> bytes:
        chunk, self.out = self.out[:n], self.out[n:]
        return chunk


def test_poller_reads_every_command():
    fc = FakeFc()
    v = Values(start=time.monotonic())
    p = Poller(fc, v)
    for _ in range(len(sensor_dash.POLLS)):
        p.step()
    assert sorted(fc.sent) == sorted(cmd for cmd, _ in sensor_dash.POLLS)
    s = v.snapshot(time.monotonic())
    assert s["range_cm"] == 42
    assert s["vbat_v"] == 16.5
    assert s["timeouts"] == 0


def test_poller_counts_timeouts(monkeypatch):
    monkeypatch.setattr(sensor_dash, "REPLY_TIMEOUT_S", 0.01)
    fc = FakeFc(silent={msp.MSP_ATTITUDE})
    v = Values(start=time.monotonic())
    Poller(fc, v).exchange(msp.MSP_ATTITUDE)
    assert v.timeouts == 1


def test_poller_counts_error_replies():
    fc = FakeFc(silent={MSP_MOTOR})
    fc.out = msp.encode_response(MSP_MOTOR, b"", error=True)
    v = Values(start=time.monotonic())
    Poller(fc, v).exchange(MSP_MOTOR)
    assert v.bad_replies == 1


def test_poller_never_sends_a_write():
    p = Poller(FakeFc(), Values(start=0.0))
    with pytest.raises(ValueError):
        p.exchange(msp.MSP_SET_RAW_RC)


def test_due_picks_the_most_overdue():
    p = Poller(FakeFc(), Values(start=0.0))
    for cmd in p.next_due:
        p.next_due[cmd] = 100.0
    p.next_due[MSP_MOTOR] = 90.0
    assert p.due(100.0) == MSP_MOTOR
    for cmd in p.next_due:
        p.next_due[cmd] = 200.0
    assert p.due(100.0) is None


# ---------- the page server ----------


def test_page_and_data_served_on_localhost():
    v = Values(start=time.monotonic())
    v.on_reply(MSP_SONAR_ALTITUDE, struct.pack("<i", 33), time.monotonic())
    server = sensor_dash.start_page(v, 0)
    port = server.server_address[1]
    try:
        assert server.server_address[0] == "127.0.0.1"
        page = urllib.request.urlopen(f"http://127.0.0.1:{port}/").read().decode()
        assert "Flight dashboard" in page
        data = json.loads(
            urllib.request.urlopen(f"http://127.0.0.1:{port}/data.json").read()
        )
        assert data["range_cm"] == 33
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(f"http://127.0.0.1:{port}/other")
    finally:
        server.shutdown()


def test_csv_path_in_results():
    path = sensor_dash.csv_path(0.0)
    assert path.parent == sensor_dash.RESULTS_DIR
    assert path.name.startswith("sensor_dash_")
