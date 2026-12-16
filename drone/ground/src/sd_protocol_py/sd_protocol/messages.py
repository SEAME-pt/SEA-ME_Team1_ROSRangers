"""Payload codecs for the spec §3 messages other than SETPOINT (setpoint.py).

Python twin of lib/protocol messages.hpp. Same contract as encode_setpoint and
decode_setpoint: decode checks the size only (None for a wrong size), values are
not range-checked. Encode raises ValueError for fields that do not fit.
"""

import struct
from dataclasses import dataclass
from enum import IntEnum, IntFlag

from sd_protocol.crypto import NONCE_SIZE
from sd_protocol.frame import MsgType

# --- Code values: Protocol Spec v0 §3.1 (v1.1, decided on #142, 2026-11-05).
# Change here and in messages.hpp together. Values are part of the wire format:
# never renumber or reuse.


class AckResult(IntEnum):
    """ARM_CONTROL_ACK.result and RESUME_ACK.result."""

    OK = 0
    WRONG_STATE = 1
    MASK_MISMATCH = 2
    RESUME_CONDITION_NOT_MET = 3
    FC_NOT_ANSWERING = 4  # ARM/RESUME refused: FC silent or RC not acked for 1 s


class ByeReason(IntEnum):
    NORMAL = 0
    TIMEOUT = 1
    PROTOCOL_ERROR = 2
    REPLACED = 3  # replaced by a new session


class ConfigResult(IntEnum):
    """CONFIG_ACK.result."""

    OK = 0
    UNKNOWN_KEY = 1
    READ_ONLY = 2  # CONFIG_SET on an Info key (0x01-0x3F)
    SAFETY_PARAMETER = 3  # CONFIG_SET on a Safety key (0x40-0x7F): firmware only
    OUT_OF_RANGE = 4  # never clamped (spec §7.3)
    CONTROL_ENABLED = 5  # any CONFIG_SET while STREAMING (OD-16)


class EspState(IntEnum):
    """STATE.esp_state. A stale setpoint is an event, not a state."""

    BOOT = 0
    NO_SESSION = 1
    SESSION_IDLE = 2
    STREAMING = 3
    LINK_FAILSAFE = 4


class OverrideActive(IntEnum):
    """STATE.override_active (spec §3.1, #176). Only ON means the FC takes the
    ESP's RC channels: treat UNKNOWN like OFF."""

    OFF = 0
    ON = 1
    UNKNOWN = 2  # box list not read, no MSP OVERRIDE box, or MSP_STATUS > 500 ms old


class EventCode(IntEnum):
    """EVENT.code, grouped by range: 0x00xx system, 0x01xx link, 0x02xx FC / MSP."""

    SETPOINT_STALE = 0x0101
    LINK_FAILSAFE_ENTERED = 0x0102
    LINK_RESUMED = 0x0103
    FAILSAFE_OUTPUT_ACTIVE = 0x0104  # new session while the ADR-004 output runs
    HOLD_FAILSAFE = 0x0105  # v1.7: link lost with HOLD, the ESP holds until the pilot
    FC_LINK_LOST = 0x0201  # no FC reply for 250 ms (#179, D1)
    FC_LINK_RESTORED = 0x0202  # after 250 ms of FC replies with no timeout (#188)


class Transport(IntEnum):
    """Spec §2: 0x01-0x5F travel on TCP, 0x60-0x9F on UDP."""

    UDP = 0
    TCP = 1


def transport_of(msg_type: int) -> Transport | None:
    """The transport a type belongs to (spec §2). None outside both ranges."""
    if 0x01 <= msg_type <= 0x5F:
        return Transport.TCP
    if 0x60 <= msg_type <= 0x9F:
        return Transport.UDP
    return None


class Role(IntEnum):
    """The side a Receiver works for (#152)."""

    ESP = 0
    GROUND = 1


# Spec §2 (v1.7): what each side receives, i.e. what the other side sends. BYE
# goes both ways. HELLO and HELLO_ACK are pre-session: receive_handshake().
_RECEIVES = {
    Role.ESP: frozenset(
        {
            MsgType.SETPOINT,
            MsgType.ARM_CONTROL_REQUEST,
            MsgType.RESUME_REQUEST,
            MsgType.BYE,
            MsgType.CONFIG_GET,
            MsgType.CONFIG_SET,
        }
    ),
    Role.GROUND: frozenset(
        {
            MsgType.STATE,
            MsgType.FC_HEALTH,
            MsgType.FC_TELEMETRY,
            MsgType.ARM_CONTROL_ACK,
            MsgType.RESUME_ACK,
            MsgType.BYE,
            MsgType.CONFIG_ACK,
            MsgType.EVENT,
        }
    ),
}


def receives(role: Role, msg_type: int) -> bool:
    """True if `role` receives `msg_type` in a session (spec §2). False for HELLO,
    HELLO_ACK and unknown types."""
    return msg_type in _RECEIVES[Role(role)]


# --- Payloads.

FW_VERSION_SIZE = 12
EVENT_TEXT_MAX = 64

HELLO_SIZE = 1 + NONCE_SIZE
HELLO_ACK_SIZE = 4 + NONCE_SIZE + FW_VERSION_SIZE
CONFIG_KV_SIZE = 5
CONFIG_ACK_SIZE = 6
EVENT_MIN_SIZE = 2
EVENT_MAX_SIZE = 2 + EVENT_TEXT_MAX
STATE_SIZE = 28
FC_HEALTH_SIZE = 42
FC_TELEMETRY_SIZE = 48
AGE_MAX = 0xFFFE  # FC_HEALTH ages saturate here
AGE_UNKNOWN = 0xFFFF  # never received, or expired (10 s)
ARMED_UNKNOWN = 0xFF  # no fresh MSP_STATUS

_HELLO = struct.Struct(f"<B{NONCE_SIZE}s")
_HELLO_ACK = struct.Struct(f"<I{NONCE_SIZE}s{FW_VERSION_SIZE}s")
_CONFIG_KV = struct.Struct("<Bi")
_CONFIG_ACK = struct.Struct("<BBi")
_EVENT_CODE = struct.Struct("<H")
# esp_state, override_active, last_ctrl_seq, last_ctrl_t_send_us, roll, pitch,
# heading, vbat, flow_x, flow_y, flow_quality, flow_status, rx_rejected, msp_errors
_STATE = struct.Struct("<BBIIhhHHhhBBHH")


def _check_size(name: str, value: bytes, size: int) -> None:
    if len(value) != size:
        raise ValueError(f"{name} must be {size} bytes, got {len(value)}")


@dataclass(frozen=True)
class Hello:
    """HELLO (0x01)."""

    proto: int
    ground_nonce: bytes  # NONCE_SIZE bytes


@dataclass(frozen=True)
class HelloAck:
    """HELLO_ACK (0x02)."""

    session_id: int
    esp_nonce: bytes  # NONCE_SIZE bytes
    fw_version: bytes  # FW_VERSION_SIZE raw bytes, not NUL-terminated


@dataclass(frozen=True)
class ConfigKv:
    """CONFIG_GET (0x20) and CONFIG_SET (0x21): same payload."""

    key: int
    value: int


@dataclass(frozen=True)
class ConfigAck:
    """CONFIG_ACK (0x22), reply to CONFIG_GET and CONFIG_SET."""

    key: int
    result: int  # ConfigResult
    value: int


@dataclass(frozen=True)
class Event:
    """EVENT (0x40). The text is payload_len - 2 bytes, up to EVENT_TEXT_MAX."""

    code: int  # EventCode
    text: bytes = b""  # not NUL-terminated


@dataclass(frozen=True)
class State:
    """STATE (0x80)."""

    esp_state: int  # EspState
    override_active: int
    last_ctrl_seq: int
    last_ctrl_t_send_us: int
    roll: int  # 0.1 deg
    pitch: int  # 0.1 deg
    heading: int  # deg
    vbat: int  # 0.01 V
    flow_x: int
    flow_y: int
    flow_quality: int
    flow_status: int  # ThoneFlow §8.1
    rx_rejected: int
    msp_errors: int


def encode_hello(m: Hello) -> bytes:
    _check_size("ground_nonce", m.ground_nonce, NONCE_SIZE)
    return _HELLO.pack(m.proto, m.ground_nonce)


def decode_hello(payload: bytes) -> Hello | None:
    if len(payload) != HELLO_SIZE:
        return None
    return Hello(*_HELLO.unpack(payload))


def encode_hello_ack(m: HelloAck) -> bytes:
    _check_size("esp_nonce", m.esp_nonce, NONCE_SIZE)
    _check_size("fw_version", m.fw_version, FW_VERSION_SIZE)
    return _HELLO_ACK.pack(m.session_id, m.esp_nonce, m.fw_version)


def decode_hello_ack(payload: bytes) -> HelloAck | None:
    if len(payload) != HELLO_ACK_SIZE:
        return None
    return HelloAck(*_HELLO_ACK.unpack(payload))


def encode_u8_payload(v: int) -> bytes:
    """One-byte payloads: ARM_CONTROL_REQUEST.mask, ARM_CONTROL_ACK.result,
    RESUME_ACK.result, BYE.reason. RESUME_REQUEST has an empty payload.
    """
    return bytes([v])


def decode_u8_payload(payload: bytes) -> int | None:
    if len(payload) != 1:
        return None
    return payload[0]


def encode_config_kv(m: ConfigKv) -> bytes:
    return _CONFIG_KV.pack(m.key, m.value)


def decode_config_kv(payload: bytes) -> ConfigKv | None:
    if len(payload) != CONFIG_KV_SIZE:
        return None
    return ConfigKv(*_CONFIG_KV.unpack(payload))


def encode_config_ack(m: ConfigAck) -> bytes:
    return _CONFIG_ACK.pack(m.key, m.result, m.value)


def decode_config_ack(payload: bytes) -> ConfigAck | None:
    if len(payload) != CONFIG_ACK_SIZE:
        return None
    return ConfigAck(*_CONFIG_ACK.unpack(payload))


def encode_event(m: Event) -> bytes:
    if len(m.text) > EVENT_TEXT_MAX:
        raise ValueError(
            f"event text is {len(m.text)} bytes, the limit is {EVENT_TEXT_MAX}"
        )
    return _EVENT_CODE.pack(m.code) + bytes(m.text)


def decode_event(payload: bytes) -> Event | None:
    if not EVENT_MIN_SIZE <= len(payload) <= EVENT_MAX_SIZE:
        return None
    (code,) = _EVENT_CODE.unpack_from(payload)
    return Event(code, bytes(payload[EVENT_MIN_SIZE:]))


# fc_alive, armed, arming_disable_flags, status/attitude/analog/reply age (ms),
# requests, replies, timeouts, bad_checksum, too_long, error_replies,
# unexpected, rc_sent, rc_replaced
_FC_HEALTH = struct.Struct("<BBIHHHHIIIHHHHII")


@dataclass(frozen=True)
class FcHealth:
    """FC_HEALTH (0x81, spec v1.4, #179): the ESP<->FC link as the ESP sees it."""

    fc_alive: int  # 1: an FC reply within 250 ms
    armed: int  # 0, 1, or ARMED_UNKNOWN
    arming_disable_flags: int  # 0 when unknown
    status_age_ms: int  # AGE_UNKNOWN: never received or expired
    attitude_age_ms: int
    analog_age_ms: int
    reply_age_ms: int  # since the last reply to one of the ESP's requests
    requests: int
    replies: int
    timeouts: int
    bad_checksum: int  # the u16 counters saturate at 0xFFFF
    too_long: int
    error_replies: int
    unexpected: int
    rc_sent: int
    rc_replaced: int  # RC overwritten before it was sent (#123)


def encode_fc_health(m: FcHealth) -> bytes:
    return _FC_HEALTH.pack(*(getattr(m, f) for f in FcHealth.__dataclass_fields__))


def decode_fc_health(payload: bytes) -> FcHealth | None:
    if len(payload) != FC_HEALTH_SIZE:
        return None
    return FcHealth(*_FC_HEALTH.unpack(payload))


# range_cm, alt_cm, vario_cms, rc[8], motor[4], debug[4], amperage_ca,
# mah_drawn, modes, reserved (0), max_age_ms
_FC_TELEMETRY = struct.Struct("<hih8H4H4hhHBBH")

FC_TELEMETRY_RC = 8  # rc[0..7]: the first 8 channels of MSP_RC
FC_TELEMETRY_MOTORS = 4  # motor[0..3]: the first 4 of MSP_MOTOR
FC_TELEMETRY_DEBUG = 4  # debug[0..3]: the first 4 of MSP_DEBUG
RANGE_NONE = -1  # FC_TELEMETRY.range_cm: no rangefinder reading


class FcMode(IntFlag):
    """FC_TELEMETRY.modes (spec v1.7, #236): Betaflight flight modes, from
    MSP_STATUS mapped through the MSP_BOXIDS list."""

    ARMED = 1 << 0
    ANGLE = 1 << 1
    ALTHOLD = 1 << 2
    POSHOLD = 1 << 3
    MSP_OVERRIDE = 1 << 4
    FAILSAFE = 1 << 5


@dataclass(frozen=True)
class FcTelemetry:
    """FC_TELEMETRY (0x82, spec v1.7, #236): what the FC measures and uses, as
    the ESP last read it over MSP. Values not received yet: range_cm RANGE_NONE,
    the others 0, max_age_ms AGE_UNKNOWN. The reserved byte is sent as 0 and
    ignored on receive."""

    range_cm: int  # rangefinder height, cm; RANGE_NONE = no reading
    alt_cm: int  # FC altitude estimate, cm
    vario_cms: int  # vertical speed, cm/s
    rc: tuple[int, ...]  # FC_TELEMETRY_RC channels the FC is using, us
    motor: tuple[int, ...]  # FC_TELEMETRY_MOTORS motor outputs
    debug: tuple[int, ...]  # FC_TELEMETRY_DEBUG Betaflight debug values
    amperage_ca: int  # 0.01 A
    mah_drawn: int
    modes: int  # FcMode bits
    max_age_ms: int  # oldest value, AGE_MAX saturated, AGE_UNKNOWN never received


def encode_fc_telemetry(m: FcTelemetry) -> bytes:
    """Raises ValueError if rc, motor or debug has the wrong length."""
    arrays = (
        ("rc", m.rc, FC_TELEMETRY_RC),
        ("motor", m.motor, FC_TELEMETRY_MOTORS),
        ("debug", m.debug, FC_TELEMETRY_DEBUG),
    )
    for name, values, count in arrays:
        if len(values) != count:
            raise ValueError(f"{name} must have {count} values, got {len(values)}")
    reserved = 0
    return _FC_TELEMETRY.pack(
        m.range_cm,
        m.alt_cm,
        m.vario_cms,
        *m.rc,
        *m.motor,
        *m.debug,
        m.amperage_ca,
        m.mah_drawn,
        m.modes,
        reserved,
        m.max_age_ms,
    )


def decode_fc_telemetry(payload: bytes) -> FcTelemetry | None:
    if len(payload) != FC_TELEMETRY_SIZE:
        return None
    v = _FC_TELEMETRY.unpack(payload)
    rc_end = 3 + FC_TELEMETRY_RC
    motor_end = rc_end + FC_TELEMETRY_MOTORS
    debug_end = motor_end + FC_TELEMETRY_DEBUG
    amperage_ca, mah_drawn, modes, _reserved, max_age_ms = v[debug_end:]
    return FcTelemetry(
        range_cm=v[0],
        alt_cm=v[1],
        vario_cms=v[2],
        rc=v[3:rc_end],
        motor=v[rc_end:motor_end],
        debug=v[motor_end:debug_end],
        amperage_ca=amperage_ca,
        mah_drawn=mah_drawn,
        modes=modes,
        max_age_ms=max_age_ms,
    )


def encode_state(m: State) -> bytes:
    return _STATE.pack(
        m.esp_state,
        m.override_active,
        m.last_ctrl_seq,
        m.last_ctrl_t_send_us,
        m.roll,
        m.pitch,
        m.heading,
        m.vbat,
        m.flow_x,
        m.flow_y,
        m.flow_quality,
        m.flow_status,
        m.rx_rejected,
        m.msp_errors,
    )


def decode_state(payload: bytes) -> State | None:
    if len(payload) != STATE_SIZE:
        return None
    return State(*_STATE.unpack(payload))
