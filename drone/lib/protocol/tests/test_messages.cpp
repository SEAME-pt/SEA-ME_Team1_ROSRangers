#include <gtest/gtest.h>

#include <algorithm>
#include <cstring>
#include <vector>

#include "sd/frame.hpp"
#include "sd/messages.hpp"
#include "sd/setpoint.hpp"

namespace {

std::vector<std::uint8_t> bytes(const std::uint8_t *p, std::size_t n) {
  return {p, p + n};
}

} // namespace

TEST(Hello, BytesAndRoundTrip) {
  sd::Hello in{1, {}};
  for (std::size_t i = 0; i < sd::kNonceSize; ++i) {
    in.ground_nonce[i] = static_cast<std::uint8_t>(0xA0 + i);
  }
  std::uint8_t buf[sd::kHelloSize];
  ASSERT_EQ(sd::encode_hello(in, buf, sizeof(buf)), sd::kHelloSize);
  EXPECT_EQ(buf[0], 1);
  EXPECT_EQ(buf[1], 0xA0);
  EXPECT_EQ(buf[16], 0xAF);
  sd::Hello out{};
  ASSERT_TRUE(sd::decode_hello(buf, sizeof(buf), out));
  EXPECT_EQ(out.proto, 1);
  EXPECT_EQ(0, std::memcmp(out.ground_nonce, in.ground_nonce, sd::kNonceSize));
}

TEST(HelloAck, BytesAndRoundTrip) {
  sd::HelloAck in{0x11223344, {}, {'v', '0', '.', '1'}};
  in.esp_nonce[0] = 0xEE;
  in.esp_nonce[15] = 0xFF;
  std::uint8_t buf[sd::kHelloAckSize];
  ASSERT_EQ(sd::encode_hello_ack(in, buf, sizeof(buf)), sd::kHelloAckSize);
  EXPECT_EQ(bytes(buf, 4), (std::vector<std::uint8_t>{0x44, 0x33, 0x22, 0x11}));
  EXPECT_EQ(buf[4], 0xEE);
  EXPECT_EQ(buf[19], 0xFF);
  EXPECT_EQ(buf[20], 'v');
  EXPECT_EQ(buf[31], 0);
  sd::HelloAck out{};
  ASSERT_TRUE(sd::decode_hello_ack(buf, sizeof(buf), out));
  EXPECT_EQ(out.session_id, in.session_id);
  EXPECT_EQ(0, std::memcmp(out.esp_nonce, in.esp_nonce, sd::kNonceSize));
  EXPECT_EQ(0, std::memcmp(out.fw_version, in.fw_version, sd::kFwVersionSize));
}

TEST(U8Payload, RoundTrip) {
  std::uint8_t buf[1];
  ASSERT_EQ(sd::encode_u8_payload(
                static_cast<std::uint8_t>(sd::ByeReason::kReplaced), buf, 1),
            1U);
  std::uint8_t out = 0;
  ASSERT_TRUE(sd::decode_u8_payload(buf, 1, out));
  EXPECT_EQ(out, 3);
}

TEST(ConfigKv, BytesAndRoundTrip) {
  const sd::ConfigKv in{0x80, -2};
  std::uint8_t buf[sd::kConfigKvSize];
  ASSERT_EQ(sd::encode_config_kv(in, buf, sizeof(buf)), sd::kConfigKvSize);
  EXPECT_EQ(bytes(buf, sizeof(buf)),
            (std::vector<std::uint8_t>{0x80, 0xFE, 0xFF, 0xFF, 0xFF}));
  sd::ConfigKv out{};
  ASSERT_TRUE(sd::decode_config_kv(buf, sizeof(buf), out));
  EXPECT_EQ(out.key, 0x80);
  EXPECT_EQ(out.value, -2);
}

TEST(ConfigAck, BytesAndRoundTrip) {
  const sd::ConfigAck in{
      0x40, static_cast<std::uint8_t>(sd::ConfigResult::kSafetyParameter), 250};
  std::uint8_t buf[sd::kConfigAckSize];
  ASSERT_EQ(sd::encode_config_ack(in, buf, sizeof(buf)), sd::kConfigAckSize);
  EXPECT_EQ(bytes(buf, sizeof(buf)),
            (std::vector<std::uint8_t>{0x40, 3, 0xFA, 0, 0, 0}));
  sd::ConfigAck out{};
  ASSERT_TRUE(sd::decode_config_ack(buf, sizeof(buf), out));
  EXPECT_EQ(out.key, 0x40);
  EXPECT_EQ(out.result, 3);
  EXPECT_EQ(out.value, 250);
}

TEST(Event, EmptyAndFullText) {
  sd::Event in{
      static_cast<std::uint16_t>(sd::EventCode::kSetpointStale), 0, {}};
  std::uint8_t buf[sd::kEventMaxSize];
  ASSERT_EQ(sd::encode_event(in, buf, sizeof(buf)), sd::kEventMinSize);
  EXPECT_EQ(bytes(buf, 2), (std::vector<std::uint8_t>{0x01, 0x01}));

  in.text_len = sd::kEventTextMax;
  std::memset(in.text, 'x', sd::kEventTextMax);
  ASSERT_EQ(sd::encode_event(in, buf, sizeof(buf)), sd::kEventMaxSize);
  sd::Event out{};
  ASSERT_TRUE(sd::decode_event(buf, sd::kEventMaxSize, out));
  EXPECT_EQ(out.code, 0x0101);
  EXPECT_EQ(out.text_len, sd::kEventTextMax);
  EXPECT_EQ(0, std::memcmp(out.text, in.text, sd::kEventTextMax));
}

TEST(Event, TooLongRefused) {
  sd::Event in{0, sd::kEventTextMax + 1, {}};
  std::uint8_t buf[sd::kEventMaxSize + 1] = {};
  EXPECT_EQ(sd::encode_event(in, buf, sizeof(buf)), 0U);
  sd::Event out{};
  EXPECT_FALSE(sd::decode_event(buf, sd::kEventMaxSize + 1, out));
  EXPECT_FALSE(sd::decode_event(buf, sd::kEventMinSize - 1, out));
  in.text_len = 4;
  EXPECT_EQ(sd::encode_event(in, buf, sd::kEventMinSize + 3), 0U);
}

TEST(State, BytesAndRoundTrip) {
  const sd::State in{static_cast<std::uint8_t>(sd::EspState::kStreaming),
                     1,
                     0x01020304,
                     0x05060708,
                     -1,
                     900,
                     359,
                     1110,
                     -300,
                     300,
                     200,
                     0,
                     7,
                     0xBEEF};
  std::uint8_t buf[sd::kStateSize];
  ASSERT_EQ(sd::encode_state(in, buf, sizeof(buf)), sd::kStateSize);
  const std::vector<std::uint8_t> want{
      3,    1,    0x04, 0x03, 0x02, 0x01, 0x08, 0x07, 0x06, 0x05,
      0xFF, 0xFF, 0x84, 0x03, 0x67, 0x01, 0x56, 0x04, 0xD4, 0xFE,
      0x2C, 0x01, 200,  0,    7,    0,    0xEF, 0xBE};
  EXPECT_EQ(bytes(buf, sizeof(buf)), want);
  sd::State out{};
  ASSERT_TRUE(sd::decode_state(buf, sizeof(buf), out));
  EXPECT_EQ(out.esp_state, in.esp_state);
  EXPECT_EQ(out.last_ctrl_seq, in.last_ctrl_seq);
  EXPECT_EQ(out.last_ctrl_t_send_us, in.last_ctrl_t_send_us);
  EXPECT_EQ(out.roll, in.roll);
  EXPECT_EQ(out.heading, in.heading);
  EXPECT_EQ(out.vbat, in.vbat);
  EXPECT_EQ(out.flow_x, in.flow_x);
  EXPECT_EQ(out.flow_y, in.flow_y);
  EXPECT_EQ(out.flow_quality, in.flow_quality);
  EXPECT_EQ(out.rx_rejected, in.rx_rejected);
  EXPECT_EQ(out.msp_errors, in.msp_errors);
}

// Every fixed-size decoder refuses one byte short, one byte long and nullptr;
// every encoder refuses a buffer one byte short.
TEST(Messages, WrongSizesRefused) {
  std::uint8_t buf[64] = {};
  sd::Hello h{};
  sd::HelloAck ha{};
  sd::ConfigKv kv{};
  sd::ConfigAck ca{};
  sd::State st{};
  std::uint8_t b = 0;
  for (const int d : {-1, 1}) {
    EXPECT_FALSE(sd::decode_hello(buf, sd::kHelloSize + d, h));
    EXPECT_FALSE(sd::decode_hello_ack(buf, sd::kHelloAckSize + d, ha));
    EXPECT_FALSE(sd::decode_u8_payload(buf, 1 + d, b));
    EXPECT_FALSE(sd::decode_config_kv(buf, sd::kConfigKvSize + d, kv));
    EXPECT_FALSE(sd::decode_config_ack(buf, sd::kConfigAckSize + d, ca));
    EXPECT_FALSE(sd::decode_state(buf, sd::kStateSize + d, st));
  }
  sd::Event ev{};
  EXPECT_FALSE(sd::decode_hello(nullptr, sd::kHelloSize, h));
  EXPECT_FALSE(sd::decode_hello_ack(nullptr, sd::kHelloAckSize, ha));
  EXPECT_FALSE(sd::decode_u8_payload(nullptr, 1, b));
  EXPECT_FALSE(sd::decode_config_kv(nullptr, sd::kConfigKvSize, kv));
  EXPECT_FALSE(sd::decode_config_ack(nullptr, sd::kConfigAckSize, ca));
  EXPECT_FALSE(sd::decode_event(nullptr, sd::kEventMinSize, ev));
  EXPECT_FALSE(sd::decode_state(nullptr, sd::kStateSize, st));

  EXPECT_EQ(sd::encode_hello(h, buf, sd::kHelloSize - 1), 0U);
  EXPECT_EQ(sd::encode_hello_ack(ha, buf, sd::kHelloAckSize - 1), 0U);
  EXPECT_EQ(sd::encode_u8_payload(0, buf, 0), 0U);
  EXPECT_EQ(sd::encode_config_kv(kv, buf, sd::kConfigKvSize - 1), 0U);
  EXPECT_EQ(sd::encode_config_ack(ca, buf, sd::kConfigAckSize - 1), 0U);
  EXPECT_EQ(sd::encode_event(ev, buf, sd::kEventMinSize - 1), 0U);
  EXPECT_EQ(sd::encode_state(st, buf, sd::kStateSize - 1), 0U);
}

TEST(Messages, EncodersRefuseANullOutput) {
  sd::Hello h{};
  sd::HelloAck ha{};
  sd::ConfigKv kv{};
  sd::ConfigAck ca{};
  sd::Event ev{};
  sd::State st{};
  sd::Setpoint sp{};
  EXPECT_EQ(sd::encode_hello(h, nullptr, 64), 0U);
  EXPECT_EQ(sd::encode_hello_ack(ha, nullptr, 64), 0U);
  EXPECT_EQ(sd::encode_u8_payload(0, nullptr, 64), 0U);
  EXPECT_EQ(sd::encode_config_kv(kv, nullptr, 64), 0U);
  EXPECT_EQ(sd::encode_config_ack(ca, nullptr, 64), 0U);
  EXPECT_EQ(sd::encode_event(ev, nullptr, 64), 0U);
  EXPECT_EQ(sd::encode_state(st, nullptr, 64), 0U);
  EXPECT_EQ(sd::encode_setpoint(sp, nullptr, 64), 0U);
}

// Spec §3 sizes: each type is OK at its size and refused one byte off.
TEST(CheckPayload, EveryTypeHasItsSize) {
  using sd::MsgType;
  using sd::PayloadCheck;
  const std::uint8_t buf[sd::kMaxPayload] = {}; // mode 0 for SETPOINT
  const struct {
    MsgType type;
    std::size_t size;
  } fixed[] = {
      {MsgType::kHello, sd::kHelloSize},
      {MsgType::kHelloAck, sd::kHelloAckSize},
      {MsgType::kArmControlRequest, 1},
      {MsgType::kArmControlAck, 1},
      {MsgType::kResumeAck, 1},
      {MsgType::kBye, 1},
      {MsgType::kConfigGet, sd::kConfigKvSize},
      {MsgType::kConfigSet, sd::kConfigKvSize},
      {MsgType::kConfigAck, sd::kConfigAckSize},
      {MsgType::kSetpoint, sd::kSetpointSize},
      {MsgType::kState, sd::kStateSize},
  };
  for (const auto &t : fixed) {
    const auto type = static_cast<std::uint8_t>(t.type);
    EXPECT_EQ(sd::check_payload(type, buf, t.size), PayloadCheck::kOk)
        << int(type);
    EXPECT_EQ(sd::check_payload(type, buf, t.size - 1), PayloadCheck::kBadSize)
        << int(type);
    EXPECT_EQ(sd::check_payload(type, buf, t.size + 1), PayloadCheck::kBadSize)
        << int(type);
  }
  const auto resume = static_cast<std::uint8_t>(MsgType::kResumeRequest);
  EXPECT_EQ(sd::check_payload(resume, buf, 0), PayloadCheck::kOk);
  EXPECT_EQ(sd::check_payload(resume, buf, 1), PayloadCheck::kBadSize);

  const auto event = static_cast<std::uint8_t>(MsgType::kEvent);
  EXPECT_EQ(sd::check_payload(event, buf, 1), PayloadCheck::kBadSize);
  EXPECT_EQ(sd::check_payload(event, buf, 2), PayloadCheck::kOk);
  EXPECT_EQ(sd::check_payload(event, buf, 66), PayloadCheck::kOk);
  EXPECT_EQ(sd::check_payload(event, buf, 67), PayloadCheck::kBadSize);

  // A size is given but there is no payload.
  EXPECT_EQ(sd::check_payload(event, nullptr, 2), PayloadCheck::kBadSize);
}

TEST(CheckPayload, UnknownTypesAndModesRefused) {
  using sd::PayloadCheck;
  std::uint8_t sp[sd::kSetpointSize] = {};
  for (const int type : {0x00, 0x08, 0x23, 0x41, 0x61, 0x83, 0x99, 0xff}) {
    EXPECT_EQ(sd::check_payload(static_cast<std::uint8_t>(type), sp, 1),
              PayloadCheck::kUnknownType)
        << type;
  }
  const auto setpoint = static_cast<std::uint8_t>(sd::MsgType::kSetpoint);
  for (const std::uint8_t mode : {0, 1}) {
    sp[0] = mode;
    EXPECT_EQ(sd::check_payload(setpoint, sp, sizeof(sp)), PayloadCheck::kOk);
  }
  for (const std::uint8_t mode : {2, 0xff}) {
    sp[0] = mode;
    EXPECT_EQ(sd::check_payload(setpoint, sp, sizeof(sp)),
              PayloadCheck::kBadMode);
  }
}

// Spec §3.1 (2026-11-05): the numbers are the wire format.
TEST(Codes, MatchSpecSection31) {
  EXPECT_EQ(static_cast<int>(sd::EspState::kBoot), 0);
  EXPECT_EQ(static_cast<int>(sd::EspState::kNoSession), 1);
  EXPECT_EQ(static_cast<int>(sd::EspState::kSessionIdle), 2);
  EXPECT_EQ(static_cast<int>(sd::EspState::kStreaming), 3);
  EXPECT_EQ(static_cast<int>(sd::EspState::kLinkFailsafe), 4);
  EXPECT_EQ(static_cast<int>(sd::AckResult::kOk), 0);
  EXPECT_EQ(static_cast<int>(sd::AckResult::kWrongState), 1);
  EXPECT_EQ(static_cast<int>(sd::AckResult::kMaskMismatch), 2);
  EXPECT_EQ(static_cast<int>(sd::AckResult::kResumeConditionNotMet), 3);
  EXPECT_EQ(static_cast<int>(sd::ConfigResult::kOk), 0);
  EXPECT_EQ(static_cast<int>(sd::ConfigResult::kUnknownKey), 1);
  EXPECT_EQ(static_cast<int>(sd::ConfigResult::kReadOnly), 2);
  EXPECT_EQ(static_cast<int>(sd::ConfigResult::kSafetyParameter), 3);
  EXPECT_EQ(static_cast<int>(sd::ConfigResult::kOutOfRange), 4);
  EXPECT_EQ(static_cast<int>(sd::ConfigResult::kControlEnabled), 5);
  EXPECT_EQ(static_cast<int>(sd::ByeReason::kNormal), 0);
  EXPECT_EQ(static_cast<int>(sd::ByeReason::kTimeout), 1);
  EXPECT_EQ(static_cast<int>(sd::ByeReason::kProtocolError), 2);
  EXPECT_EQ(static_cast<int>(sd::ByeReason::kReplaced), 3);
  EXPECT_EQ(static_cast<int>(sd::EventCode::kSetpointStale), 0x0101);
  EXPECT_EQ(static_cast<int>(sd::EventCode::kLinkFailsafeEntered), 0x0102);
  EXPECT_EQ(static_cast<int>(sd::EventCode::kLinkResumed), 0x0103);
  EXPECT_EQ(static_cast<int>(sd::EventCode::kFailsafeOutputActive), 0x0104);
  EXPECT_EQ(static_cast<int>(sd::EventCode::kHoldFailsafe), 0x0105);
  EXPECT_EQ(static_cast<int>(sd::EventCode::kFcLinkLost), 0x0201);
  EXPECT_EQ(static_cast<int>(sd::EventCode::kFcLinkRestored), 0x0202);
  EXPECT_EQ(static_cast<int>(sd::AckResult::kFcNotAnswering), 4);
  EXPECT_EQ(static_cast<int>(sd::MsgType::kFcHealth), 0x81);
  EXPECT_EQ(static_cast<int>(sd::MsgType::kFcTelemetry), 0x82);
  EXPECT_EQ(static_cast<int>(sd::MsgType::kConfigAck), 0x22);
}

TEST(Transport, MatchesSpecSection2) {
  sd::Transport t = sd::Transport::kUdp;
  for (const int type : {0x01, 0x07, 0x20, 0x22, 0x40, 0x5F}) {
    ASSERT_TRUE(sd::transport_of(static_cast<std::uint8_t>(type), t)) << type;
    EXPECT_EQ(t, sd::Transport::kTcp) << type;
  }
  for (const int type : {0x60, 0x7F, 0x80, 0x9F}) {
    ASSERT_TRUE(sd::transport_of(static_cast<std::uint8_t>(type), t)) << type;
    EXPECT_EQ(t, sd::Transport::kUdp) << type;
  }
  for (const int type : {0x00, 0xA0, 0xFF}) {
    EXPECT_FALSE(sd::transport_of(static_cast<std::uint8_t>(type), t)) << type;
  }
}

// #152, spec §2: each side receives only what the other side sends.
TEST(Role, ReceivesOnlyWhatTheOtherSideSends) {
  using sd::MsgType;
  using sd::Role;
  const auto t = [](MsgType m) { return static_cast<std::uint8_t>(m); };
  for (const MsgType m :
       {MsgType::kSetpoint, MsgType::kArmControlRequest,
        MsgType::kResumeRequest, MsgType::kConfigGet, MsgType::kConfigSet}) {
    EXPECT_TRUE(sd::receives(Role::kEsp, t(m))) << int(t(m));
    EXPECT_FALSE(sd::receives(Role::kGround, t(m))) << int(t(m));
  }
  for (const MsgType m :
       {MsgType::kState, MsgType::kArmControlAck, MsgType::kResumeAck,
        MsgType::kConfigAck, MsgType::kEvent}) {
    EXPECT_TRUE(sd::receives(Role::kGround, t(m))) << int(t(m));
    EXPECT_FALSE(sd::receives(Role::kEsp, t(m))) << int(t(m));
  }
  EXPECT_TRUE(sd::receives(Role::kEsp, t(MsgType::kBye)));
  EXPECT_TRUE(sd::receives(Role::kGround, t(MsgType::kBye)));
  // Handshake frames and unknown types are never accepted in a session.
  for (const int type : {0x01, 0x02, 0x00, 0x99, 0xFF}) {
    EXPECT_FALSE(sd::receives(Role::kEsp, static_cast<std::uint8_t>(type)));
    EXPECT_FALSE(sd::receives(Role::kGround, static_cast<std::uint8_t>(type)));
  }
}

// FC_HEALTH (0x81, spec v1.4, #179): byte layout, round trip, receive checks.
TEST(FcHealth, BytesAndRoundTrip) {
  sd::FcHealth m{1,    0, 0x00010020, 12, 40, 180, 3,   1234,
                 1233, 5, 2,          1,  0,  7,   600, 9};
  std::uint8_t buf[sd::kFcHealthSize + 4] = {};
  ASSERT_EQ(sd::encode_fc_health(m, buf, sizeof buf), sd::kFcHealthSize);
  const std::uint8_t expected[sd::kFcHealthSize] = {
      1,    0,    0x20, 0x00, 0x01, 0x00, 12,   0,    40, 0, 180, 0, 3, 0,
      0xd2, 0x04, 0,    0,    0xd1, 0x04, 0,    0,    5,  0, 0,   0, 2, 0,
      1,    0,    0,    0,    7,    0,    0x58, 0x02, 0,  0, 9,   0, 0, 0};
  EXPECT_EQ(std::memcmp(buf, expected, sd::kFcHealthSize), 0);
  sd::FcHealth back{};
  ASSERT_TRUE(sd::decode_fc_health(buf, sd::kFcHealthSize, back));
  EXPECT_EQ(back.arming_disable_flags, 0x00010020U);
  EXPECT_EQ(back.reply_age_ms, 3);
  EXPECT_EQ(back.requests, 1234U);
  EXPECT_EQ(back.rc_sent, 600U);
  EXPECT_EQ(back.rc_replaced, 9U);
  EXPECT_FALSE(sd::decode_fc_health(buf, sd::kFcHealthSize - 1, back));
  EXPECT_EQ(sd::encode_fc_health(m, buf, sd::kFcHealthSize - 1), 0U);
}

TEST(FcHealth, ReceiveChecks) {
  const auto t = static_cast<std::uint8_t>(sd::MsgType::kFcHealth);
  std::uint8_t buf[sd::kFcHealthSize] = {};
  EXPECT_EQ(sd::check_payload(t, buf, sd::kFcHealthSize),
            sd::PayloadCheck::kOk);
  EXPECT_EQ(sd::check_payload(t, buf, sd::kFcHealthSize - 1),
            sd::PayloadCheck::kBadSize);
  sd::Transport tr{};
  ASSERT_TRUE(sd::transport_of(t, tr));
  EXPECT_EQ(tr, sd::Transport::kUdp); // telemetry range 0x80-0x9F
  EXPECT_TRUE(sd::receives(sd::Role::kGround, t));
  EXPECT_FALSE(sd::receives(sd::Role::kEsp, t)); // the ESP never takes it back
}

// FC_TELEMETRY (0x82, spec v1.7, #236): byte layout, round trip, receive
// checks.
TEST(FcTelemetry, BytesAndRoundTrip) {
  sd::FcTelemetry m{};
  m.range_cm = 100; // 0x0064
  m.alt_cm = -2;    // 0xFFFFFFFE
  m.vario_cms = -5; // 0xFFFB
  const std::uint16_t rc[sd::kFcTelemetryRc] = {1500, 1500, 1500, 1500,
                                                1900, 1500, 2000, 1000};
  std::copy(rc, rc + sd::kFcTelemetryRc, m.rc);
  m.motor[0] = 1100; // 0x044C
  m.motor[3] = 2047; // 0x07FF
  m.debug[1] = -1;
  m.debug[2] = 300;     // 0x012C
  m.amperage_ca = 1234; // 0x04D2
  m.mah_drawn = 56;
  m.modes = sd::kModeArmed | sd::kModeAngle | sd::kModeAltHold |
            sd::kModePosHold | sd::kModeMspOverride; // 0x1F
  m.max_age_ms = 87;
  std::uint8_t buf[sd::kFcTelemetrySize + 4];
  std::memset(buf, 0xEE, sizeof buf);
  ASSERT_EQ(sd::encode_fc_telemetry(m, buf, sizeof buf), sd::kFcTelemetrySize);
  const std::uint8_t expected[sd::kFcTelemetrySize] = {
      0x64, 0x00,                                     // range_cm
      0xFE, 0xFF, 0xFF, 0xFF,                         // alt_cm
      0xFB, 0xFF,                                     // vario_cms
      0xDC, 0x05, 0xDC, 0x05, 0xDC, 0x05, 0xDC, 0x05, // rc[0..3]
      0x6C, 0x07, 0xDC, 0x05, 0xD0, 0x07, 0xE8, 0x03, // rc[4..7]
      0x4C, 0x04, 0x00, 0x00, 0x00, 0x00, 0xFF, 0x07, // motor[0..3]
      0x00, 0x00, 0xFF, 0xFF, 0x2C, 0x01, 0x00, 0x00, // debug[0..3]
      0xD2, 0x04,                                     // amperage_ca
      0x38, 0x00,                                     // mah_drawn
      0x1F, 0x00,                                     // modes, reserved
      0x57, 0x00};                                    // max_age_ms
  EXPECT_EQ(std::memcmp(buf, expected, sd::kFcTelemetrySize), 0);
  EXPECT_EQ(buf[sd::kFcTelemetrySize], 0xEE); // nothing written past it
  sd::FcTelemetry back{};
  ASSERT_TRUE(sd::decode_fc_telemetry(buf, sd::kFcTelemetrySize, back));
  EXPECT_EQ(back.range_cm, 100);
  EXPECT_EQ(back.alt_cm, -2);
  EXPECT_EQ(back.vario_cms, -5);
  for (std::size_t i = 0; i < sd::kFcTelemetryRc; ++i) {
    EXPECT_EQ(back.rc[i], rc[i]) << i;
  }
  EXPECT_EQ(back.motor[0], 1100);
  EXPECT_EQ(back.motor[3], 2047);
  EXPECT_EQ(back.debug[1], -1);
  EXPECT_EQ(back.debug[2], 300);
  EXPECT_EQ(back.amperage_ca, 1234);
  EXPECT_EQ(back.mah_drawn, 56);
  EXPECT_EQ(back.modes, 0x1F);
  EXPECT_EQ(back.max_age_ms, 87);
  // The reserved byte is ignored on receive.
  buf[45] = 0xAA;
  ASSERT_TRUE(sd::decode_fc_telemetry(buf, sd::kFcTelemetrySize, back));
  EXPECT_EQ(back.modes, 0x1F);
  EXPECT_FALSE(sd::decode_fc_telemetry(buf, sd::kFcTelemetrySize - 1, back));
  EXPECT_FALSE(sd::decode_fc_telemetry(buf, sd::kFcTelemetrySize + 1, back));
  EXPECT_FALSE(sd::decode_fc_telemetry(nullptr, sd::kFcTelemetrySize, back));
  EXPECT_EQ(sd::encode_fc_telemetry(m, buf, sd::kFcTelemetrySize - 1), 0U);
  EXPECT_EQ(sd::encode_fc_telemetry(m, nullptr, sd::kFcTelemetrySize), 0U);
}

TEST(FcTelemetry, ModeBitsMatchTheContract) {
  EXPECT_EQ(sd::kModeArmed, 0x01);
  EXPECT_EQ(sd::kModeAngle, 0x02);
  EXPECT_EQ(sd::kModeAltHold, 0x04);
  EXPECT_EQ(sd::kModePosHold, 0x08);
  EXPECT_EQ(sd::kModeMspOverride, 0x10);
  EXPECT_EQ(sd::kModeFailsafe, 0x20);
  EXPECT_EQ(sd::kRangeUnknown, -1);
}

TEST(FcTelemetry, ReceiveChecks) {
  const auto t = static_cast<std::uint8_t>(sd::MsgType::kFcTelemetry);
  std::uint8_t buf[sd::kFcTelemetrySize + 1] = {};
  EXPECT_EQ(sd::check_payload(t, buf, sd::kFcTelemetrySize),
            sd::PayloadCheck::kOk);
  EXPECT_EQ(sd::check_payload(t, buf, sd::kFcTelemetrySize - 1),
            sd::PayloadCheck::kBadSize);
  EXPECT_EQ(sd::check_payload(t, buf, sd::kFcTelemetrySize + 1),
            sd::PayloadCheck::kBadSize);
  sd::Transport tr{};
  ASSERT_TRUE(sd::transport_of(t, tr));
  EXPECT_EQ(tr, sd::Transport::kUdp);
  EXPECT_TRUE(sd::receives(sd::Role::kGround, t));
  EXPECT_FALSE(sd::receives(sd::Role::kEsp, t));
}
