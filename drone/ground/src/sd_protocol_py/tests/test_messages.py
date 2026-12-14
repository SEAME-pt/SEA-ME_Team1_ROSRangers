import pytest

from sd_protocol import (
    CONFIG_ACK_SIZE,
    CONFIG_KV_SIZE,
    EVENT_MAX_SIZE,
    EVENT_MIN_SIZE,
    EVENT_TEXT_MAX,
    FC_HEALTH_SIZE,
    FC_TELEMETRY_SIZE,
    FW_VERSION_SIZE,
    HELLO_ACK_SIZE,
    HELLO_SIZE,
    NONCE_SIZE,
    RANGE_NONE,
    STATE_SIZE,
    AckResult,
    ByeReason,
    ConfigAck,
    ConfigKv,
    ConfigResult,
    EspState,
    Event,
    EventCode,
    FcHealth,
    FcMode,
    FcTelemetry,
    Hello,
    HelloAck,
    MsgType,
    OverrideActive,
    Role,
    State,
    Transport,
    decode_config_ack,
    decode_config_kv,
    decode_event,
    decode_fc_health,
    decode_fc_telemetry,
    decode_hello,
    decode_hello_ack,
    decode_state,
    decode_u8_payload,
    encode_config_ack,
    encode_config_kv,
    encode_event,
    encode_fc_health,
    encode_fc_telemetry,
    encode_hello,
    encode_hello_ack,
    encode_state,
    encode_u8_payload,
    receives,
    transport_of,
)

# Same cases and expected bytes as drone/lib/protocol/tests/test_messages.cpp.


def test_code_values_match_the_cpp():
    # Spec §3.1 (v1.1): a change here must change messages.hpp too.
    assert [int(v) for v in AckResult] == [0, 1, 2, 3, 4]
    assert [int(v) for v in ByeReason] == [0, 1, 2, 3]
    assert [int(v) for v in ConfigResult] == [0, 1, 2, 3, 4, 5]
    assert ConfigResult.SAFETY_PARAMETER == 3
    assert ConfigResult.OUT_OF_RANGE == 4
    assert ConfigResult.CONTROL_ENABLED == 5
    assert [int(v) for v in EspState] == [0, 1, 2, 3, 4]
    assert [int(v) for v in OverrideActive] == [0, 1, 2]
    assert [int(v) for v in EventCode] == [
        0x0101,
        0x0102,
        0x0103,
        0x0104,
        0x0105,
        0x0201,
        0x0202,
    ]


def test_sizes_match_the_spec():
    assert (HELLO_SIZE, HELLO_ACK_SIZE, CONFIG_KV_SIZE, CONFIG_ACK_SIZE) == (
        17,
        32,
        5,
        6,
    )
    assert (EVENT_MIN_SIZE, EVENT_MAX_SIZE, STATE_SIZE) == (2, 66, 28)


def test_hello_bytes_and_round_trip():
    m = Hello(1, bytes(range(0xA0, 0xA0 + NONCE_SIZE)))
    buf = encode_hello(m)
    assert len(buf) == HELLO_SIZE
    assert (buf[0], buf[1], buf[16]) == (1, 0xA0, 0xAF)
    assert decode_hello(buf) == m


def test_hello_ack_bytes_and_round_trip():
    nonce = bytearray(NONCE_SIZE)
    nonce[0], nonce[15] = 0xEE, 0xFF
    m = HelloAck(0x11223344, bytes(nonce), b"v0.1".ljust(FW_VERSION_SIZE, b"\0"))
    buf = encode_hello_ack(m)
    assert len(buf) == HELLO_ACK_SIZE
    assert buf[:4] == bytes([0x44, 0x33, 0x22, 0x11])
    assert (buf[4], buf[19], buf[20], buf[31]) == (0xEE, 0xFF, ord("v"), 0)
    assert decode_hello_ack(buf) == m


def test_u8_payload_round_trip():
    buf = encode_u8_payload(ByeReason.REPLACED)
    assert buf == b"\x03"
    assert decode_u8_payload(buf) == 3


def test_config_kv_bytes_and_round_trip():
    m = ConfigKv(0x80, -2)
    buf = encode_config_kv(m)
    assert buf == bytes([0x80, 0xFE, 0xFF, 0xFF, 0xFF])
    assert decode_config_kv(buf) == m


def test_config_ack_bytes_and_round_trip():
    m = ConfigAck(0x40, ConfigResult.READ_ONLY, 250)
    buf = encode_config_ack(m)
    assert buf == bytes([0x40, 2, 0xFA, 0, 0, 0])
    assert decode_config_ack(buf) == m


def test_event_empty_and_full_text():
    buf = encode_event(Event(EventCode.SETPOINT_STALE))
    assert buf == bytes([0x01, 0x01])
    assert decode_event(buf) == Event(0x0101, b"")

    m = Event(EventCode.SETPOINT_STALE, b"x" * EVENT_TEXT_MAX)
    buf = encode_event(m)
    assert len(buf) == EVENT_MAX_SIZE
    assert decode_event(buf) == m


def test_event_too_long_refused():
    with pytest.raises(ValueError):
        encode_event(Event(0, b"x" * (EVENT_TEXT_MAX + 1)))
    assert decode_event(bytes(EVENT_MAX_SIZE + 1)) is None
    assert decode_event(bytes(EVENT_MIN_SIZE - 1)) is None


def test_state_bytes_and_round_trip():
    m = State(
        EspState.STREAMING, 1, 0x01020304, 0x05060708,
        -1, 900, 359, 1110, -300, 300, 200, 0, 7, 0xBEEF,
    )  # fmt: skip
    want = bytes([
        3, 1, 0x04, 0x03, 0x02, 0x01, 0x08, 0x07, 0x06, 0x05,
        0xFF, 0xFF, 0x84, 0x03, 0x67, 0x01, 0x56, 0x04, 0xD4, 0xFE,
        0x2C, 0x01, 200, 0, 7, 0, 0xEF, 0xBE,
    ])  # fmt: skip
    assert encode_state(m) == want
    assert decode_state(want) == m


def test_wrong_nonce_or_fw_version_size_refused():
    with pytest.raises(ValueError):
        encode_hello(Hello(1, bytes(NONCE_SIZE - 1)))
    with pytest.raises(ValueError):
        encode_hello_ack(HelloAck(1, bytes(NONCE_SIZE), b"v0.1"))


@pytest.mark.parametrize("d", [-1, 1])
def test_wrong_sizes_refused(d):
    # Every fixed-size decoder refuses one byte short and one byte long.
    assert decode_hello(bytes(HELLO_SIZE + d)) is None
    assert decode_hello_ack(bytes(HELLO_ACK_SIZE + d)) is None
    assert decode_u8_payload(bytes(1 + d)) is None
    assert decode_config_kv(bytes(CONFIG_KV_SIZE + d)) is None
    assert decode_config_ack(bytes(CONFIG_ACK_SIZE + d)) is None
    assert decode_state(bytes(STATE_SIZE + d)) is None


@pytest.mark.parametrize(
    "msg_type, transport",
    [
        (0x00, None),
        (0x01, Transport.TCP),
        (0x5F, Transport.TCP),
        (0x60, Transport.UDP),
        (0x9F, Transport.UDP),
        (0xA0, None),
        (0xFF, None),
    ],
)
def test_transport_of_follows_spec_section_2(msg_type, transport):
    assert transport_of(msg_type) is transport
    assert [int(t) for t in Transport] == [0, 1]


# #152, spec §2: each side receives only what the other side sends
# (Role.ReceivesOnlyWhatTheOtherSideSends in test_messages.cpp).
_ESP_RECEIVES = (
    MsgType.SETPOINT,
    MsgType.ARM_CONTROL_REQUEST,
    MsgType.RESUME_REQUEST,
    MsgType.CONFIG_GET,
    MsgType.CONFIG_SET,
)
_GROUND_RECEIVES = (
    MsgType.STATE,
    MsgType.ARM_CONTROL_ACK,
    MsgType.RESUME_ACK,
    MsgType.CONFIG_ACK,
    MsgType.EVENT,
)


def test_receives_only_what_the_other_side_sends():
    for t in _ESP_RECEIVES:
        assert receives(Role.ESP, t) and not receives(Role.GROUND, t), t
    for t in _GROUND_RECEIVES:
        assert receives(Role.GROUND, t) and not receives(Role.ESP, t), t
    assert receives(Role.ESP, MsgType.BYE) and receives(Role.GROUND, MsgType.BYE)
    # Handshake frames and unknown types are never accepted in a session.
    for t in (0x01, 0x02, 0x00, 0x99, 0xFF):
        assert not receives(Role.ESP, t) and not receives(Role.GROUND, t), t


def test_every_type_has_a_receiving_side_except_the_handshake():
    for t in MsgType:
        handshake = t in (MsgType.HELLO, MsgType.HELLO_ACK)
        assert (receives(Role.ESP, t) or receives(Role.GROUND, t)) is not handshake


def test_unknown_role_refused():
    with pytest.raises(ValueError):
        receives(2, MsgType.BYE)


# FC_HEALTH (0x81, spec v1.4, #179): the same bytes as the C++ test
# FcHealth.BytesAndRoundTrip, so the twins cannot drift.
FC_HEALTH_REF = FcHealth(
    1, 0, 0x00010020, 12, 40, 180, 3, 1234, 1233, 5, 2, 1, 0, 7, 600, 9
)
FC_HEALTH_BYTES = bytes(
    [1, 0, 0x20, 0x00, 0x01, 0x00, 12, 0, 40, 0, 180, 0, 3, 0,
     0xD2, 0x04, 0, 0, 0xD1, 0x04, 0, 0, 5, 0, 0, 0, 2, 0,
     1, 0, 0, 0, 7, 0, 0x58, 0x02, 0, 0, 9, 0, 0, 0]
)  # fmt: skip


def test_fc_health_bytes_and_round_trip():
    assert encode_fc_health(FC_HEALTH_REF) == FC_HEALTH_BYTES
    assert len(FC_HEALTH_BYTES) == FC_HEALTH_SIZE == 42
    assert decode_fc_health(FC_HEALTH_BYTES) == FC_HEALTH_REF
    assert decode_fc_health(FC_HEALTH_BYTES[:-1]) is None


def test_fc_health_codes_and_direction():
    assert MsgType.FC_HEALTH == 0x81
    assert AckResult.FC_NOT_ANSWERING == 4
    assert transport_of(MsgType.FC_HEALTH) is Transport.UDP
    assert receives(Role.GROUND, MsgType.FC_HEALTH)
    assert not receives(Role.ESP, MsgType.FC_HEALTH)


# FC_TELEMETRY (0x82, spec v1.7, #236): bytes written by hand from the spec
# table, little-endian, so an offset mistake shows up here.
FC_TELEMETRY_REF = FcTelemetry(
    range_cm=100,
    alt_cm=98,
    vario_cms=-5,
    rc=(1500, 1500, 1500, 1500, 1900, 1500, 2000, 1000),
    motor=(1100, 1120, 1080, 1090),
    debug=(-1, 0, 300, -300),
    amperage_ca=1234,
    mah_drawn=56,
    modes=0x1F,
    max_age_ms=40,
)
FC_TELEMETRY_BYTES = bytes(
    [0x64, 0x00,                          # range_cm 100
     0x62, 0x00, 0x00, 0x00,              # alt_cm 98
     0xFB, 0xFF,                          # vario_cms -5
     0xDC, 0x05, 0xDC, 0x05, 0xDC, 0x05, 0xDC, 0x05,  # rc[0..3] 1500
     0x6C, 0x07, 0xDC, 0x05, 0xD0, 0x07, 0xE8, 0x03,  # rc[4..7] 1900 1500 2000 1000
     0x4C, 0x04, 0x60, 0x04, 0x38, 0x04, 0x42, 0x04,  # motor 1100 1120 1080 1090
     0xFF, 0xFF, 0x00, 0x00, 0x2C, 0x01, 0xD4, 0xFE,  # debug -1 0 300 -300
     0xD2, 0x04,                          # amperage_ca 1234
     0x38, 0x00,                          # mah_drawn 56
     0x1F, 0x00,                          # modes, reserved
     0x28, 0x00]                          # max_age_ms 40
)  # fmt: skip


def test_fc_telemetry_bytes_and_round_trip():
    assert len(FC_TELEMETRY_BYTES) == FC_TELEMETRY_SIZE == 48
    assert encode_fc_telemetry(FC_TELEMETRY_REF) == FC_TELEMETRY_BYTES
    assert decode_fc_telemetry(FC_TELEMETRY_BYTES) == FC_TELEMETRY_REF
    assert decode_fc_telemetry(FC_TELEMETRY_BYTES[:-1]) is None
    assert decode_fc_telemetry(FC_TELEMETRY_BYTES + b"\0") is None


def test_fc_telemetry_reserved_byte_ignored():
    with_reserved = bytearray(FC_TELEMETRY_BYTES)
    with_reserved[45] = 0xAA
    assert decode_fc_telemetry(bytes(with_reserved)) == FC_TELEMETRY_REF


def test_fc_telemetry_nothing_received_yet():
    empty = FcTelemetry(RANGE_NONE, 0, 0, (0,) * 8, (0,) * 4, (0,) * 4, 0, 0, 0, 0xFFFF)
    payload = encode_fc_telemetry(empty)
    assert payload[:2] == b"\xff\xff"
    assert payload[-2:] == b"\xff\xff"
    assert decode_fc_telemetry(payload) == empty


@pytest.mark.parametrize("field", ["rc", "motor", "debug"])
def test_fc_telemetry_wrong_array_length_refused(field):
    values = getattr(FC_TELEMETRY_REF, field)
    bad = FcTelemetry(**{**FC_TELEMETRY_REF.__dict__, field: values[:-1]})
    with pytest.raises(ValueError):
        encode_fc_telemetry(bad)


def test_fc_telemetry_codes_and_direction():
    assert MsgType.FC_TELEMETRY == 0x82
    assert transport_of(MsgType.FC_TELEMETRY) is Transport.UDP
    assert receives(Role.GROUND, MsgType.FC_TELEMETRY)
    assert not receives(Role.ESP, MsgType.FC_TELEMETRY)
    assert [int(m) for m in FcMode] == [1, 2, 4, 8, 16, 32]
    assert FcMode.ARMED | FcMode.MSP_OVERRIDE == 0x11
