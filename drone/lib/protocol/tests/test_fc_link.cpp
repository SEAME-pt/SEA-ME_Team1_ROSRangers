#include <gtest/gtest.h>

#include <algorithm>
#include <vector>

#include "sd/fc_link.hpp"

namespace {

using Bytes = std::vector<std::uint8_t>;

Bytes reply_frame(std::uint8_t cmd, const Bytes &payload, char dir = '>') {
  Bytes out = {'$', 'M', static_cast<std::uint8_t>(dir),
               static_cast<std::uint8_t>(payload.size()), cmd};
  std::uint8_t checksum = static_cast<std::uint8_t>(payload.size()) ^ cmd;
  for (const std::uint8_t b : payload) {
    out.push_back(b);
    checksum ^= b;
  }
  out.push_back(checksum);
  return out;
}

Bytes status_payload(bool armed) {
  Bytes p = {0x7D, 0,    0,  0, 0x23, 0, static_cast<std::uint8_t>(armed),
             0,    0,    0,  0, 0x10, 0, 0,
             0,    0,    30, 0, 0,    0, 0,
             0,    0x28, 0,  4, 3,    0};
  return p;
}

// Recorded from Betaflight 2026.6.2 SITL on 2026-11-16 (#176). MSP_BOXIDS
// page 0 with msp_override_channels_mask = 8: MSP OVERRIDE (50, 0x32) is box
// 22. With mask 0 the FC has no such box.
const Bytes kBoxIdsMask8 = {0x00, 0x01, 0x02, 0x05, 0x03, 0x06, 0x1B,
                            0x0B, 0x2E, 0x38, 0x07, 0x0D, 0x13, 0x1A,
                            0x1E, 0x20, 0x21, 0x22, 0x24, 0x25, 0x2D,
                            0x31, 0x32, 0x33, 0x34, 0x35, 0x39};
const Bytes kBoxIdsMask0 = {0x00, 0x01, 0x02, 0x05, 0x03, 0x06, 0x1B,
                            0x0B, 0x2E, 0x38, 0x07, 0x0D, 0x13, 0x1A,
                            0x1E, 0x20, 0x21, 0x22, 0x24, 0x25, 0x2D,
                            0x31, 0x33, 0x34, 0x35, 0x39};
// A full MSP_BOXIDS page 0 (32 boxes) without MSP OVERRIDE: IDs 0-29, 60, 61.
// The box may be on page 1, so FcLink asks for it.
const Bytes kBoxIdsPage0Full = {0,  1,  2,  3,  4,  5,  6,  7,  8,  9,  10,
                                11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21,
                                22, 23, 24, 25, 26, 27, 28, 29, 60, 61};
// MSP_STATUS with mask 8 and an aux range that keeps MSP OVERRIDE on: bit 22
// (byte 8 = 0x40); and the same FC with it off.
const Bytes kStatusOverrideOn = {0xED, 0x03, 0x00, 0x00, 0x27, 0x00, 0x00,
                                 0x00, 0x40, 0x00, 0x00, 0x00, 0x00, 0x00,
                                 0x00, 0x00, 0x1E, 0x04, 0x03, 0x00, 0x00,
                                 0x00, 0x00, 0x00, 0x04, 0x03, 0x00};
const Bytes kStatusOverrideOff = {0xC2, 0x03, 0x00, 0x00, 0x27, 0x00, 0x00,
                                  0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
                                  0x00, 0x00, 0x1E, 0x04, 0x03, 0x00, 0x00,
                                  0x00, 0x00, 0x00, 0x04, 0x03, 0x00};

// The command of the request written by poll(), or -1 for none.
int poll_cmd(sd::FcLink &fc, std::uint32_t now) {
  std::uint8_t out[sd::msp::kMaxFrame];
  const std::size_t n = fc.poll(now, out, sizeof(out));
  if (n == 0) {
    return -1;
  }
  EXPECT_EQ(n, 6U);
  EXPECT_EQ(out[2], '<');
  return out[4];
}

void answer(sd::FcLink &fc, const Bytes &frame, std::uint32_t now) {
  for (const std::uint8_t b : frame) {
    fc.on_byte(b, now);
  }
}

// #236: answers one of the FC_TELEMETRY polls with a valid reply. False for
// any other command.
bool answer_telemetry_poll(sd::FcLink &fc, int cmd, std::uint32_t now) {
  if (cmd == sd::msp::kSonarAltitude) {
    answer(fc, reply_frame(sd::msp::kSonarAltitude, {100, 0, 0, 0}), now);
  } else if (cmd == sd::msp::kAltitude) {
    answer(fc, reply_frame(sd::msp::kAltitude, Bytes(6, 0)), now);
  } else if (cmd == sd::msp::kRc) {
    answer(fc, reply_frame(sd::msp::kRc, Bytes(36, 0)), now);
  } else if (cmd == sd::msp::kMotor) {
    answer(fc, reply_frame(sd::msp::kMotor, Bytes(16, 0)), now);
  } else if (cmd == sd::msp::kDebug) {
    answer(fc, reply_frame(sd::msp::kDebug, Bytes(16, 0)), now);
  } else {
    return false;
  }
  return true;
}

// Answers every request at once with a valid reply, from t = 0 to `until`.
void run_ideal_fc(sd::FcLink &fc, std::uint32_t until,
                  std::vector<int> *sent = nullptr) {
  for (std::uint32_t t = 0; t <= until; ++t) {
    const int cmd = poll_cmd(fc, t);
    if (cmd < 0) {
      continue;
    }
    if (sent != nullptr) {
      sent->push_back(cmd);
    }
    if (cmd == sd::msp::kAttitude) {
      answer(fc, reply_frame(sd::msp::kAttitude, Bytes(6, 0)), t);
    } else if (cmd == sd::msp::kStatus) {
      answer(fc, reply_frame(sd::msp::kStatus, status_payload(false)), t);
    } else if (cmd == sd::msp::kAnalog) {
      answer(fc, reply_frame(sd::msp::kAnalog, Bytes(9, 0)), t);
    } else if (cmd == sd::msp::kApiVersion) {
      answer(fc, reply_frame(sd::msp::kApiVersion, {0, 1, 47}), t);
    } else if (cmd == sd::msp::kBoxIds) {
      answer(fc, reply_frame(sd::msp::kBoxIds, kBoxIdsMask8), t);
    } else {
      answer_telemetry_poll(fc, cmd, t);
    }
  }
}

// The command of any request written by poll() (RC included), or -1.
int poll_cmd_any(sd::FcLink &fc, std::uint32_t now) {
  std::uint8_t out[sd::msp::kMaxFrame];
  const std::size_t n = fc.poll(now, out, sizeof(out));
  return n == 0 ? -1 : out[4];
}

// One request written by poll(): its command and its whole frame.
int poll_frame(sd::FcLink &fc, std::uint32_t now, Bytes &frame) {
  std::uint8_t out[sd::msp::kMaxFrame];
  const std::size_t n = fc.poll(now, out, sizeof(out));
  frame.assign(out, out + n);
  return n == 0 ? -1 : out[4];
}

} // namespace

TEST(FcLink, PollsAtTheAdr009Rates) {
  sd::FcLink fc;
  std::vector<int> sent;
  run_ideal_fc(fc, 999, &sent); // one second
  int attitude = 0;
  int status = 0;
  int analog = 0;
  for (const int c : sent) {
    attitude += c == sd::msp::kAttitude;
    status += c == sd::msp::kStatus;
    analog += c == sd::msp::kAnalog;
  }
  EXPECT_EQ(attitude, 25);
  EXPECT_EQ(status, 5);
  EXPECT_EQ(analog, 5);
  EXPECT_EQ(fc.counters().replies, fc.counters().requests);
  EXPECT_EQ(fc.counters().timeouts, 0U);
  EXPECT_TRUE(fc.telemetry().has_attitude);
  EXPECT_TRUE(fc.telemetry().has_status);
  EXPECT_TRUE(fc.telemetry().has_analog);
}

TEST(FcLink, OnlyPollRequestsEverLeave) {
  // #101: the gateway alone never sends RC or anything outside the polls.
  sd::FcLink fc;
  std::vector<int> sent;
  run_ideal_fc(fc, 5000, &sent);
  for (const int c : sent) {
    EXPECT_TRUE(c == sd::msp::kAttitude || c == sd::msp::kStatus ||
                c == sd::msp::kAnalog || c == sd::msp::kApiVersion ||
                c == sd::msp::kBoxIds || c == sd::msp::kSonarAltitude ||
                c == sd::msp::kAltitude || c == sd::msp::kRc ||
                c == sd::msp::kMotor || c == sd::msp::kDebug)
        << c;
  }
}

TEST(FcLink, OneRequestAtATimeAndTimeouts) {
  sd::FcLink fc;
  ASSERT_EQ(poll_cmd(fc, 0), sd::msp::kAttitude);
  // No reply: nothing else is sent until the timeout.
  for (std::uint32_t t = 1; t < sd::kReplyTimeoutMs; ++t) {
    EXPECT_EQ(poll_cmd(fc, t), -1) << t;
  }
  // Timeout at 50 ms, then a drain window: nothing is sent, and a late reply
  // to the timed-out request is dropped, not taken as an answer.
  EXPECT_EQ(poll_cmd(fc, sd::kReplyTimeoutMs), -1);
  EXPECT_EQ(fc.counters().timeouts, 1U);
  answer(fc, reply_frame(sd::msp::kAttitude, Bytes(6, 0)), 60);
  EXPECT_FALSE(fc.telemetry().has_attitude);
  EXPECT_EQ(fc.counters().unexpected, 1U);
  for (std::uint32_t t = sd::kReplyTimeoutMs; t < 2 * sd::kReplyTimeoutMs;
       ++t) {
    EXPECT_EQ(poll_cmd(fc, t), -1) << t;
  }
  EXPECT_NE(poll_cmd(fc, 2 * sd::kReplyTimeoutMs), -1);
}

TEST(FcLink, ArmedStateAndFreshness) {
  sd::FcLink fc;
  EXPECT_FALSE(fc.status_fresh(0, 500));
  std::uint32_t t = 0;
  for (; t < 1000; ++t) {
    const int cmd = poll_cmd(fc, t);
    if (cmd == sd::msp::kStatus) {
      answer(fc, reply_frame(sd::msp::kStatus, status_payload(true)), t);
      break;
    }
    if (cmd > 0) {
      answer(fc, reply_frame(static_cast<std::uint8_t>(cmd), Bytes(9, 0)), t);
    }
  }
  ASSERT_TRUE(fc.telemetry().has_status);
  EXPECT_TRUE(fc.telemetry().status.armed);
  EXPECT_TRUE(fc.status_fresh(t + 499, 500));
  EXPECT_FALSE(fc.status_fresh(t + 500, 500));
}

TEST(FcLink, ErrorAndBadRepliesCounted) {
  sd::FcLink fc;
  ASSERT_EQ(poll_cmd(fc, 0), sd::msp::kAttitude);
  answer(fc, reply_frame(sd::msp::kAttitude, {}, '!'), 1);
  EXPECT_EQ(fc.counters().error_replies, 1U);
  ASSERT_NE(poll_cmd(fc, 2), -1);
  Bytes bad = reply_frame(sd::msp::kStatus, status_payload(false));
  bad.back() ^= 1;
  answer(fc, bad, 3);
  EXPECT_EQ(fc.counters().bad_checksum, 1U);
  // The poll at 100 ms finds the bad-checksum request timed out and starts the
  // drain window; the next request goes at 150 ms.
  EXPECT_EQ(poll_cmd(fc, 100), -1);
  EXPECT_EQ(poll_cmd(fc, 149), -1);
  // A short (undecodable) reply to the next request in flight.
  ASSERT_NE(poll_cmd(fc, 150), -1);
  answer(fc, reply_frame(sd::msp::kAttitude, Bytes(2, 0)), 150);
  answer(fc, reply_frame(sd::msp::kStatus, Bytes(2, 0)), 150);
  answer(fc, reply_frame(sd::msp::kAnalog, Bytes(2, 0)), 150);
  EXPECT_GE(fc.counters().unexpected, 1U);
  EXPECT_FALSE(fc.telemetry().has_attitude);
}

TEST(FcLink, SurvivesTheMillisWrap) {
  // millis() wraps after 49.7 days; the schedule must keep running across it.
  sd::FcLink fc;
  std::uint32_t t = 0xFFFFFF00U;
  int sent = 0;
  for (int i = 0; i < 1000; ++i, ++t) {
    const int cmd = poll_cmd(fc, t);
    if (cmd > 0) {
      ++sent;
      answer(fc, reply_frame(static_cast<std::uint8_t>(cmd), Bytes(9, 0)), t);
    }
  }
  EXPECT_GE(sent, 30);
  EXPECT_EQ(fc.counters().timeouts, 0U);
}

TEST(FcLink, ATooLongReplyIsCountedAndTheNextOneIsRead) {
  sd::FcLink fc;
  ASSERT_EQ(poll_cmd(fc, 0), sd::msp::kAttitude);
  const Bytes too_long(sd::msp::kMaxPayload + 1, 0);
  answer(fc, reply_frame(sd::msp::kAttitude, too_long), 1);
  EXPECT_EQ(fc.counters().too_long, 1U);
  EXPECT_FALSE(fc.telemetry().has_attitude);
  // The parser skipped exactly that frame: the good reply after it counts.
  answer(fc, reply_frame(sd::msp::kAttitude, Bytes(6, 0)), 2);
  EXPECT_TRUE(fc.telemetry().has_attitude);
}

TEST(FcLink, PollRefusesASmallBuffer) {
  sd::FcLink fc;
  std::uint8_t out[3];
  EXPECT_EQ(fc.poll(0, out, sizeof(out)), 0U);
  EXPECT_EQ(fc.counters().requests, 0U);
}

// An old status is forgotten after kMaxValueAgeMs, so it never looks fresh
// again, even across the millis() wrap (ADR-024 gate).
TEST(FcLink, OldValuesAreForgotten) {
  sd::FcLink fc;
  std::uint32_t t = 0xFFFFF000U; // the wrap is 4 s ahead
  for (int i = 0; i < 300; ++i, ++t) {
    const int cmd = poll_cmd(fc, t);
    if (cmd == sd::msp::kStatus) {
      answer(fc, reply_frame(sd::msp::kStatus, status_payload(false)), t);
    } else if (cmd > 0) {
      answer(fc, reply_frame(static_cast<std::uint8_t>(cmd), Bytes(9, 0)), t);
    }
  }
  ASSERT_TRUE(fc.telemetry().has_status);
  const std::uint32_t got = fc.telemetry().status_ms;
  // The FC goes silent. 10 s later every value is gone.
  std::uint8_t out[sd::msp::kMaxFrame];
  for (std::uint32_t dt = 0; dt <= sd::kMaxValueAgeMs + 10; dt += 10) {
    fc.poll(got + dt, out, sizeof(out));
  }
  EXPECT_FALSE(fc.telemetry().has_status);
  EXPECT_FALSE(fc.telemetry().has_attitude);
  EXPECT_FALSE(fc.telemetry().has_analog);
  // 2^32 ms later the old status does not come back as fresh.
  EXPECT_FALSE(fc.status_fresh(got + 0x100000000ULL - 1, 500));
  EXPECT_FALSE(fc.status_fresh(got, 500));
}

// BOOT -> NO_SESSION waits for this (#102): the FC answered MSP_API_VERSION.
TEST(FcLink, ReadyOnlyAfterTheFcAnswersApiVersion) {
  sd::FcLink fc;
  std::vector<int> sent;
  EXPECT_FALSE(fc.fc_ready());
  run_ideal_fc(fc, 999, &sent);
  int api = 0;
  for (const int c : sent) {
    api += c == sd::msp::kApiVersion;
  }
  EXPECT_EQ(api, 1); // 1 Hz
  ASSERT_TRUE(fc.fc_ready());
  EXPECT_EQ(fc.telemetry().api_major, 1);
  EXPECT_EQ(fc.telemetry().api_minor, 47);
  // The FC goes silent: after kMaxValueAgeMs it is no longer ready.
  const std::uint32_t got = fc.telemetry().api_version_ms;
  std::uint8_t out[sd::msp::kMaxFrame];
  for (std::uint32_t dt = 0; dt <= sd::kMaxValueAgeMs + 10; dt += 10) {
    fc.poll(got + dt, out, sizeof(out));
  }
  EXPECT_FALSE(fc.fc_ready());
}

TEST(FcLink, ErrorReplyToApiVersionIsNotReady) {
  sd::FcLink fc;
  std::uint32_t t = 0;
  for (; t < 2000; ++t) {
    const int cmd = poll_cmd(fc, t);
    if (cmd == sd::msp::kApiVersion) {
      answer(fc, reply_frame(sd::msp::kApiVersion, {}, '!'), t);
    } else if (cmd > 0) {
      answer(fc, reply_frame(static_cast<std::uint8_t>(cmd), Bytes(9, 0)), t);
    }
  }
  EXPECT_FALSE(fc.fc_ready());
  EXPECT_GE(fc.counters().error_replies, 1U);
}

TEST(FcLink, RcGoesFirstAndIsAcknowledged) {
  sd::FcLink fc;
  const std::uint16_t ch[sd::msp::kRcChannels] = {1100, 1200, 1300, 1400,
                                                  1500, 1600, 1700, 1800};
  fc.set_rc(ch);
  Bytes frame;
  ASSERT_EQ(poll_frame(fc, 0, frame), sd::msp::kSetRawRc);
  ASSERT_EQ(frame.size(), 6U + 16U);
  EXPECT_EQ(frame[3], 16); // 8 channels, u16 little-endian
  EXPECT_EQ(frame[5] | frame[6] << 8, 1100);
  EXPECT_EQ(frame[19] | frame[20] << 8, 1800);
  EXPECT_EQ(poll_cmd(fc, 1), -1); // one request at a time
  answer(fc, reply_frame(sd::msp::kSetRawRc, {}), 2);
  EXPECT_EQ(fc.counters().replies, 1U);
  EXPECT_EQ(fc.counters().rc_sent, 1U);
  EXPECT_EQ(fc.counters().unexpected, 0U);
  // Sent once: the next request is a poll.
  EXPECT_EQ(poll_cmd(fc, 3), sd::msp::kAttitude);
}

TEST(FcLink, OnlyTheLatestRcIsSent) {
  sd::FcLink fc;
  ASSERT_EQ(poll_cmd(fc, 0), sd::msp::kAttitude); // in flight, no reply yet
  std::uint16_t ch[sd::msp::kRcChannels] = {1500, 1500, 1000, 1500,
                                            1500, 1500, 1500, 1500};
  fc.set_rc(ch);
  ch[0] = 1900;
  fc.set_rc(ch); // replaces the one not sent yet
  EXPECT_EQ(fc.counters().rc_replaced, 1U);
  answer(fc, reply_frame(sd::msp::kAttitude, Bytes(6, 0)), 5);
  Bytes frame;
  ASSERT_EQ(poll_frame(fc, 6, frame), sd::msp::kSetRawRc);
  EXPECT_EQ(frame[5] | frame[6] << 8, 1900);
}

TEST(FcLink, StopRcSendsNothing) {
  sd::FcLink fc;
  const std::uint16_t ch[sd::msp::kRcChannels] = {1500, 1500, 1000, 1500,
                                                  1500, 1500, 1500, 1500};
  fc.set_rc(ch);
  fc.stop_rc();
  EXPECT_EQ(poll_cmd(fc, 0), sd::msp::kAttitude);
  EXPECT_EQ(fc.counters().rc_sent, 0U);
}

TEST(FcLink, RcAt50HzLeavesTheAdr009Polls) {
  // An FC that answers at once: 50 RC frames a second and every poll on time.
  sd::FcLink fc;
  const std::uint16_t ch[sd::msp::kRcChannels] = {1500, 1500, 1000, 1500,
                                                  1500, 1500, 1500, 1500};
  int attitude = 0;
  for (std::uint32_t t = 0; t < 1000; ++t) {
    if (t % 20 == 0) {
      fc.set_rc(ch);
    }
    for (int i = 0; i < 2; ++i) { // RC and a poll may both be due this ms
      Bytes frame;
      const int cmd = poll_frame(fc, t, frame);
      if (cmd < 0) {
        break;
      }
      attitude += cmd == sd::msp::kAttitude;
      const Bytes reply = cmd == sd::msp::kSetRawRc ? Bytes{}
                          : cmd == sd::msp::kStatus ? status_payload(false)
                                                    : Bytes(9, 0);
      answer(fc, reply_frame(static_cast<std::uint8_t>(cmd), reply), t);
    }
  }
  EXPECT_EQ(fc.counters().rc_sent, 50U);
  EXPECT_EQ(fc.counters().rc_replaced, 0U);
  EXPECT_EQ(attitude, 25);
  EXPECT_EQ(fc.counters().timeouts, 0U);
}

TEST(FcLink, ASilentFcDoesNotStarveThePolls) {
  // The FC stops answering: RC keeps timing out, but polls still go out, so
  // the FC is seen again as soon as it answers (safety review of #102 PR 2).
  sd::FcLink fc;
  const std::uint16_t ch[sd::msp::kRcChannels] = {1500, 1500, 1000, 1500,
                                                  1500, 1500, 1500, 1500};
  int polls = 0;
  int rc = 0;
  for (std::uint32_t t = 0; t < 3000; ++t) {
    if (t % 20 == 0) {
      fc.set_rc(ch);
    }
    const int cmd = poll_cmd_any(fc, t);
    polls += cmd > 0 && cmd != sd::msp::kSetRawRc;
    rc += cmd == sd::msp::kSetRawRc;
  }
  EXPECT_GE(polls, 10); // at least every other cycle of 100 ms
  EXPECT_GE(rc, 10);    // RC still goes out between them
  // The FC answers again: its values come back.
  for (std::uint32_t t = 3000; t < 3500; ++t) {
    if (t % 20 == 0) {
      fc.set_rc(ch);
    }
    const int cmd = poll_cmd_any(fc, t);
    if (cmd == sd::msp::kApiVersion) {
      answer(fc, reply_frame(sd::msp::kApiVersion, {0, 1, 47}), t);
    } else if (cmd == sd::msp::kStatus) {
      answer(fc, reply_frame(sd::msp::kStatus, status_payload(false)), t);
    } else if (cmd > 0) {
      answer(fc,
             reply_frame(static_cast<std::uint8_t>(cmd),
                         cmd == sd::msp::kSetRawRc ? Bytes{} : Bytes(9, 0)),
             t);
    }
  }
  EXPECT_TRUE(fc.telemetry().has_status);
  EXPECT_TRUE(fc.telemetry().has_attitude);
}

// #179 D1: the FC is alive while it answers our requests, lost after 250 ms.
TEST(FcLink, AliveWhileTheFcAnswersLostAfter250Ms) {
  sd::FcLink fc;
  EXPECT_FALSE(fc.fc_alive(0)); // nothing answered yet
  ASSERT_EQ(poll_cmd(fc, 0), sd::msp::kAttitude);
  answer(fc, reply_frame(sd::msp::kAttitude, Bytes(6, 0)), 3);
  EXPECT_TRUE(fc.fc_alive(3));
  EXPECT_TRUE(fc.fc_alive(3 + sd::kFcLostMs - 1));
  EXPECT_FALSE(fc.fc_alive(3 + sd::kFcLostMs));
}

TEST(FcLink, AnErrorReplyStillMeansAlive) {
  sd::FcLink fc;
  ASSERT_EQ(poll_cmd(fc, 0), sd::msp::kAttitude);
  answer(fc, reply_frame(sd::msp::kAttitude, {}, '!'), 2);
  EXPECT_TRUE(fc.fc_alive(2)); // the FC refused, but it is there
}

TEST(FcLink, AReplyNobodyAskedForIsNotAlive) {
  sd::FcLink fc;
  answer(fc, reply_frame(sd::msp::kAttitude, Bytes(6, 0)), 1); // no request
  EXPECT_FALSE(fc.fc_alive(1));
  EXPECT_EQ(fc.counters().unexpected, 1U);
}

TEST(FcLink, AliveNeverComesBackAcrossTheMillisWrap) {
  sd::FcLink fc;
  ASSERT_EQ(poll_cmd(fc, 0), sd::msp::kAttitude);
  answer(fc, reply_frame(sd::msp::kAttitude, Bytes(6, 0)), 1);
  std::uint8_t out[sd::msp::kMaxFrame];
  // The FC goes silent; polls keep timing out for longer than the value age.
  for (std::uint32_t t = 2; t <= sd::kMaxValueAgeMs + 200; t += 10) {
    fc.poll(t, out, sizeof out);
  }
  EXPECT_FALSE(fc.fc_alive(sd::kMaxValueAgeMs + 200));
  // 2^32 ms after the last reply the clock reads the same value again.
  EXPECT_FALSE(fc.fc_alive(1));
}

// --- #188: RC accepted, and alive with hysteresis
// -----------------------------

namespace {

enum class Answer { kNone, kGood, kError };

// RC at 50 Hz from `from` to `to` (1 ms steps); each request gets what
// `policy(cmd, t)` says.
template <typename Policy>
void run_fc(sd::FcLink &fc, std::uint32_t from, std::uint32_t to, Policy policy,
            bool send_rc = true) {
  const std::uint16_t ch[sd::msp::kRcChannels] = {1500, 1500, 1000, 1500,
                                                  1500, 1500, 1500, 1500};
  for (std::uint32_t t = from; t < to; ++t) {
    if (send_rc && t % 20 == 0) {
      fc.set_rc(ch);
    }
    for (int i = 0; i < 2; ++i) { // RC and a poll may both be due this ms
      Bytes frame;
      const int cmd = poll_frame(fc, t, frame);
      if (cmd < 0) {
        break;
      }
      const Answer a = policy(cmd, t);
      if (a == Answer::kNone) {
        break;
      }
      const Bytes payload = a == Answer::kError || cmd == sd::msp::kSetRawRc
                                ? Bytes{}
                            : cmd == sd::msp::kStatus ? status_payload(false)
                            : cmd == sd::msp::kApiVersion ? Bytes{0, 1, 47}
                                                          : Bytes(9, 0);
      answer(fc,
             reply_frame(static_cast<std::uint8_t>(cmd), payload,
                         a == Answer::kError ? '!' : '>'),
             t);
    }
  }
}

Answer all_good(int, std::uint32_t) { return Answer::kGood; }

} // namespace

TEST(FcLink, RcAcceptedAfterOneSecondOfGoodAcks) {
  sd::FcLink fc;
  run_fc(fc, 0, 900, all_good);
  EXPECT_FALSE(fc.rc_accepted(899)); // first ack at t=0: not 1 s yet
  run_fc(fc, 900, 1100, all_good);
  EXPECT_TRUE(fc.rc_accepted(1099));
  EXPECT_FALSE(fc.rc_accepted(1099 + sd::kRcMaxGapMs)); // no ack for 100 ms
}

TEST(FcLink, PollsAnsweredButRcNotIsNeverAccepted) {
  sd::FcLink fc;
  run_fc(fc, 0, 3000, [](int cmd, std::uint32_t) {
    return cmd == sd::msp::kSetRawRc ? Answer::kNone : Answer::kGood;
  });
  EXPECT_TRUE(fc.fc_alive(2999)); // #183's rule alone would let ARM through
  EXPECT_FALSE(fc.rc_accepted(2999));
}

TEST(FcLink, RcRefusedWithErrorIsNeverAccepted) {
  sd::FcLink fc;
  run_fc(fc, 0, 3000, [](int cmd, std::uint32_t) {
    return cmd == sd::msp::kSetRawRc ? Answer::kError : Answer::kGood;
  });
  EXPECT_TRUE(fc.fc_alive(2999));
  EXPECT_FALSE(fc.rc_accepted(2999));
}

TEST(FcLink, OneMissedRcAckRestartsTheSecond) {
  sd::FcLink fc;
  run_fc(fc, 0, 1500, all_good);
  ASSERT_TRUE(fc.rc_accepted(1499));
  bool dropped = false;
  run_fc(fc, 1500, 1600, [&dropped](int cmd, std::uint32_t) {
    if (cmd == sd::msp::kSetRawRc && !dropped) {
      dropped = true; // one RC request goes unanswered
      return Answer::kNone;
    }
    return Answer::kGood;
  });
  EXPECT_FALSE(fc.rc_accepted(1599));
  run_fc(fc, 1600, 2700, all_good);
  EXPECT_TRUE(fc.rc_accepted(2699)); // 1 s of good acks again
}

TEST(FcLink, RcStoppedThenRestartedNeedsAnotherSecond) {
  sd::FcLink fc;
  run_fc(fc, 0, 1500, all_good);
  ASSERT_TRUE(fc.rc_accepted(1499));
  run_fc(fc, 1500, 3000, all_good, false); // the ADR-004 output stopped
  EXPECT_FALSE(fc.rc_accepted(2999));
  run_fc(fc, 3000, 3500, all_good);
  EXPECT_FALSE(fc.rc_accepted(3499)); // back, but only 0.5 s of acks
  run_fc(fc, 3500, 4100, all_good);
  EXPECT_TRUE(fc.rc_accepted(4099));
}

TEST(FcLink, RcAcceptedNeverComesBackAcrossTheMillisWrap) {
  // The FC goes silent while RC is accepted. 2^32 ms after the last ack the
  // clock reads the same value again, which must not look like a fresh ack.
  sd::FcLink fc;
  run_fc(fc, 0, 1500, all_good);
  ASSERT_TRUE(fc.rc_accepted(1499));
  std::uint8_t out[sd::msp::kMaxFrame];
  const std::uint32_t silent_until = 1500 + sd::kMaxValueAgeMs + 200;
  for (std::uint32_t t = 1500; t <= silent_until; t += 10) {
    fc.poll(t, out, sizeof out);
  }
  EXPECT_FALSE(fc.rc_accepted(silent_until));
  EXPECT_FALSE(fc.rc_accepted(1499)); // the same clock reading as before
}

TEST(FcLink, FcComesBackOnlyAfter250MsOfReplies) {
  sd::FcLink fc;
  run_fc(fc, 0, 100, all_good);
  EXPECT_FALSE(fc.fc_up(false, 99)); // answering for < 250 ms
  EXPECT_TRUE(fc.fc_up(true, 99));   // already up: stays up while alive
  run_fc(fc, 100, 300, all_good);
  EXPECT_TRUE(fc.fc_up(false, 299));
}

TEST(FcLink, AHalfAnsweringFcNeverComesBack) {
  // Every other request of each kind goes unanswered: alive in short windows
  // (#183 review), but never 250 ms without a timeout, so no RESTORED
  // flapping, and RC is never accepted.
  sd::FcLink fc;
  int n[256] = {};
  bool up = false;
  int changes = 0;
  for (std::uint32_t t = 0; t < 3000; t += 10) {
    run_fc(fc, t, t + 10, [&n](int cmd, std::uint32_t) {
      return ++n[cmd & 0xFF] % 2 ? Answer::kGood : Answer::kNone;
    });
    const bool now_up = fc.fc_up(up, t + 9);
    changes += now_up != up;
    up = now_up;
  }
  EXPECT_EQ(changes, 0);
  EXPECT_FALSE(fc.rc_accepted(2999));
}

TEST(FcLink, ASilenceWithoutATimeoutStillNeeds250MsToComeBack) {
  // Nothing in flight for 400 ms (a stalled loop): no timeout is counted, but
  // the FC was lost, so it comes back only after 250 ms of replies again.
  sd::FcLink fc;
  run_fc(fc, 0, 400, all_good);
  ASSERT_TRUE(fc.fc_up(false, 399));
  EXPECT_FALSE(fc.fc_alive(400 + sd::kFcLostMs)); // nobody polled meanwhile
  run_fc(fc, 800, 850, all_good);
  EXPECT_FALSE(fc.fc_up(false, 849));
  run_fc(fc, 850, 1100, all_good);
  EXPECT_TRUE(fc.fc_up(false, 1099));
}

TEST(FcLink, OneRefusedRcRestartsTheSecond) {
  sd::FcLink fc;
  run_fc(fc, 0, 1500, all_good);
  ASSERT_TRUE(fc.rc_accepted(1499));
  bool refused = false;
  run_fc(fc, 1500, 1600, [&refused](int cmd, std::uint32_t) {
    if (cmd == sd::msp::kSetRawRc && !refused) {
      refused = true; // one '!' reply to RC
      return Answer::kError;
    }
    return Answer::kGood;
  });
  EXPECT_FALSE(fc.rc_accepted(1599));
  run_fc(fc, 1600, 2700, all_good);
  EXPECT_TRUE(fc.rc_accepted(2699));
}

TEST(FcLink, APollTimeoutDoesNotRestartTheRcSecond) {
  sd::FcLink fc;
  run_fc(fc, 0, 1500, all_good);
  ASSERT_TRUE(fc.rc_accepted(1499));
  bool dropped = false;
  run_fc(fc, 1500, 1600, [&dropped](int cmd, std::uint32_t) {
    if (cmd != sd::msp::kSetRawRc && !dropped) {
      dropped = true; // one poll unanswered, every RC acked
      return Answer::kNone;
    }
    return Answer::kGood;
  });
  EXPECT_TRUE(fc.rc_accepted(1599));
}

// --- #176: STATE.override_active from MSP_BOXIDS + MSP_STATUS ---------------

namespace {

// An FC that answers every poll at once: MSP_BOXIDS with `boxes`, MSP_STATUS
// with `status`. From `from` to `until` (ms).
void run_fc(sd::FcLink &fc, std::uint32_t from, std::uint32_t until,
            const Bytes &boxes, const Bytes &status) {
  for (std::uint32_t t = from; t <= until; ++t) {
    const int cmd = poll_cmd(fc, t);
    if (cmd == sd::msp::kBoxIds) {
      answer(fc, reply_frame(sd::msp::kBoxIds, boxes), t);
    } else if (cmd == sd::msp::kStatus) {
      answer(fc, reply_frame(sd::msp::kStatus, status), t);
    } else if (cmd == sd::msp::kAttitude) {
      answer(fc, reply_frame(sd::msp::kAttitude, Bytes(6, 0)), t);
    } else if (cmd == sd::msp::kAnalog) {
      answer(fc, reply_frame(sd::msp::kAnalog, Bytes(9, 0)), t);
    } else if (cmd == sd::msp::kApiVersion) {
      answer(fc, reply_frame(sd::msp::kApiVersion, {0, 1, 48}), t);
    } else {
      answer_telemetry_poll(fc, cmd, t);
    }
  }
}

} // namespace

TEST(FcLink, OverrideFollowsMspStatusFromTheSitlRecording) {
  sd::FcLink fc;
  EXPECT_EQ(fc.override_state(0), sd::OverrideState::kUnknown);
  run_fc(fc, 0, 1000, kBoxIdsMask8, kStatusOverrideOff);
  ASSERT_TRUE(fc.has_boxes());
  EXPECT_EQ(fc.override_box(), 22);
  EXPECT_EQ(fc.override_state(1000), sd::OverrideState::kOff);
  run_fc(fc, 1001, 1400, kBoxIdsMask8, kStatusOverrideOn);
  EXPECT_EQ(fc.override_state(1400), sd::OverrideState::kOn);
  run_fc(fc, 1401, 1800, kBoxIdsMask8, kStatusOverrideOff);
  EXPECT_EQ(fc.override_state(1800), sd::OverrideState::kOff);
}

TEST(FcLink, OverrideUnknownBeforeTheBoxList) {
  // MSP_STATUS says bit 22 is on, but without the box list nobody knows
  // which mode that is: never 1 (#176 acceptance criterion).
  sd::FcLink fc;
  for (std::uint32_t t = 0; t <= 1000; ++t) {
    const int cmd = poll_cmd(fc, t);
    if (cmd == sd::msp::kStatus) {
      answer(fc, reply_frame(sd::msp::kStatus, kStatusOverrideOn), t);
    } else if (cmd >= 0 && cmd != sd::msp::kBoxIds) {
      answer(fc, reply_frame(static_cast<std::uint8_t>(cmd), {0, 1, 48}), t);
    }
  }
  EXPECT_TRUE(fc.status_fresh(1000, 500));
  EXPECT_FALSE(fc.has_boxes());
  EXPECT_EQ(fc.override_state(1000), sd::OverrideState::kUnknown);
}

TEST(FcLink, OverrideUnknownWhenTheFcHasNoOverrideBox) {
  // msp_override_channels_mask = 0: Betaflight leaves MSP OVERRIDE out.
  sd::FcLink fc;
  run_fc(fc, 0, 1000, kBoxIdsMask0, kStatusOverrideOn);
  EXPECT_TRUE(fc.has_boxes());
  EXPECT_EQ(fc.override_box(), -1);
  EXPECT_EQ(fc.override_state(1000), sd::OverrideState::kUnknown);
}

TEST(FcLink, OverrideUnknownWhenTheStatusIsOld) {
  sd::FcLink fc;
  run_fc(fc, 0, 1000, kBoxIdsMask8, kStatusOverrideOn);
  ASSERT_EQ(fc.override_state(1000), sd::OverrideState::kOn);
  const std::uint32_t last = fc.telemetry().status_ms;
  EXPECT_EQ(fc.override_state(last + 499), sd::OverrideState::kOn);
  EXPECT_EQ(fc.override_state(last + 500), sd::OverrideState::kUnknown);
}

TEST(FcLink, BoxListIsForgottenAfterAnFcSilence) {
  // A reboot (> kFcLostMs of silence) may bring another box list: the old one
  // is dropped, and override_active is unknown until it is read again.
  sd::FcLink fc;
  run_fc(fc, 0, 1000, kBoxIdsMask8, kStatusOverrideOn);
  ASSERT_TRUE(fc.has_boxes());
  std::uint32_t t = 1001;
  for (; t < 1400; ++t) {
    (void)poll_cmd(fc, t); // the FC is silent
  }
  // The FC is back, with mask 0 now: only its STATUS has come so far.
  for (;; ++t) {
    const int cmd = poll_cmd(fc, t);
    if (cmd == sd::msp::kStatus) {
      answer(fc, reply_frame(sd::msp::kStatus, kStatusOverrideOn), t);
      break;
    }
  }
  EXPECT_FALSE(fc.has_boxes());
  EXPECT_EQ(fc.override_state(t), sd::OverrideState::kUnknown);
  run_fc(fc, t + 1, t + 1200, kBoxIdsMask0, kStatusOverrideOn);
  EXPECT_EQ(fc.override_box(), -1);
  EXPECT_EQ(fc.override_state(t + 1200), sd::OverrideState::kUnknown);
}

TEST(FcLink, OverrideBoxOnTheSecondPage) {
  // More than 32 active boxes: page 0 is full without box 50, so the next
  // request asks for page 1, where it is the 4th entry (box 35, extra byte).
  sd::FcLink fc;
  Bytes page0;
  for (std::uint8_t i = 0; i < 32; ++i) {
    page0.push_back(i < 30 ? i : static_cast<std::uint8_t>(i + 30));
  }
  const Bytes page1 = {51, 52, 53, 50, 57};
  Bytes status = kStatusOverrideOff;
  status[15] = 1;                           // one extra mode byte ...
  status.insert(status.begin() + 16, 0x08); // ... with bit 35 on
  int pages = 0;
  for (std::uint32_t t = 0; t <= 1000; ++t) {
    Bytes req;
    const int cmd = poll_frame(fc, t, req);
    if (cmd == sd::msp::kBoxIds) {
      const bool page1_req = req[3] == 1 && req[5] == 1;
      EXPECT_EQ(page1_req, pages == 1) << "request " << pages;
      answer(fc, reply_frame(sd::msp::kBoxIds, page1_req ? page1 : page0), t);
      ++pages;
    } else if (cmd == sd::msp::kStatus) {
      answer(fc, reply_frame(sd::msp::kStatus, status), t);
    } else if (cmd >= 0) {
      answer(fc,
             reply_frame(static_cast<std::uint8_t>(cmd),
                         {0, 1, 48, 0, 0, 0, 0, 0, 0}),
             t);
    }
  }
  EXPECT_EQ(pages, 2);
  EXPECT_EQ(fc.override_box(), 35);
  EXPECT_EQ(fc.override_state(1000), sd::OverrideState::kOn);
}

TEST(FcLink, OverrideUnknownWhenTheStatusHasNoBitForTheBox) {
  // The box list puts MSP OVERRIDE at box 35 (page 1), but MSP_STATUS sends
  // only the first 4 mode bytes (boxes 0-31): unknown, never "off".
  sd::FcLink fc;
  const Bytes page1 = {51, 52, 53, 50, 57};
  int pages = 0;
  for (std::uint32_t t = 0; t <= 1000; ++t) {
    Bytes req; // page 1 is asked with a payload, so not poll_cmd()
    const int cmd = poll_frame(fc, t, req);
    if (cmd == sd::msp::kBoxIds) {
      const Bytes &page = pages == 0 ? kBoxIdsPage0Full : page1;
      answer(fc, reply_frame(sd::msp::kBoxIds, page), t);
      ++pages;
    } else if (cmd == sd::msp::kStatus) {
      answer(fc, reply_frame(sd::msp::kStatus, kStatusOverrideOff), t);
    } else if (cmd >= 0) {
      answer(fc,
             reply_frame(static_cast<std::uint8_t>(cmd),
                         {0, 1, 48, 0, 0, 0, 0, 0, 0}),
             t);
    }
  }
  ASSERT_EQ(fc.override_box(), 35);
  EXPECT_TRUE(fc.status_fresh(1000, 500));
  EXPECT_EQ(fc.override_state(1000), sd::OverrideState::kUnknown);
}

TEST(FcLink, BoxListExpiresWhenNotReadFor10Seconds) {
  // The FC answers every poll but MSP_BOXIDS: after kMaxValueAgeMs the old
  // list is dropped and override_active is unknown, never a stale "on".
  sd::FcLink fc;
  run_fc(fc, 0, 1000, kBoxIdsMask8, kStatusOverrideOn);
  ASSERT_EQ(fc.override_state(1000), sd::OverrideState::kOn);
  const std::uint32_t read_at = 1000;
  std::uint32_t t = 1001;
  for (; t <= read_at + sd::kMaxValueAgeMs + 1000; ++t) {
    const int cmd = poll_cmd(fc, t);
    if (cmd == sd::msp::kStatus) {
      answer(fc, reply_frame(sd::msp::kStatus, kStatusOverrideOn), t);
    } else if (cmd >= 0 && cmd != sd::msp::kBoxIds) {
      answer(fc,
             reply_frame(static_cast<std::uint8_t>(cmd),
                         {0, 1, 48, 0, 0, 0, 0, 0, 0}),
             t);
    }
  }
  EXPECT_TRUE(fc.fc_alive(t - 1));
  EXPECT_FALSE(fc.has_boxes());
  EXPECT_EQ(fc.override_state(t - 1), sd::OverrideState::kUnknown);
}

TEST(FcLink, ALostBoxIdsPageRestartsFromPageZero) {
  // Page 0 is full, the page-1 request times out: the next MSP_BOXIDS asks
  // for page 0 again, not page 1 forever (#198 review).
  sd::FcLink fc;
  Bytes page0;
  for (std::uint8_t i = 0; i < 32; ++i) {
    page0.push_back(i);
  }
  std::vector<int> pages; // the page of each MSP_BOXIDS request
  for (std::uint32_t t = 0; t <= 2500; ++t) {
    Bytes req;
    const int cmd = poll_frame(fc, t, req);
    if (cmd == sd::msp::kBoxIds) {
      const int page = req[3] == 1 ? req[5] : 0;
      pages.push_back(page);
      if (page == 0) {
        answer(fc, reply_frame(sd::msp::kBoxIds, page0), t);
      } // page 1: no answer, it times out
    } else if (cmd >= 0) {
      answer(fc,
             reply_frame(static_cast<std::uint8_t>(cmd),
                         {0, 1, 48, 0, 0, 0, 0, 0, 0}),
             t);
    }
  }
  ASSERT_GE(pages.size(), 3U);
  EXPECT_EQ(pages[0], 0);
  EXPECT_EQ(pages[1], 1);
  EXPECT_EQ(pages[2], 0);
  EXPECT_FALSE(fc.has_boxes());
}

// #252: an FC that answers every request 19 ms after it was sent, as the drone
// does with Betaflight's SERIAL task at 100 Hz. 2026-11-26 link test: 83
// requests in 1.55 s (~54 a second, ~19 ms each), 79 of them RC. An RC answer
// then arrives just after the next RC is due, so without #252 no poll fits.
// RC at 50 Hz from `start`. By default: box list with MSP OVERRIDE on box 22,
// override on.
namespace {

struct SlowFc {
  std::uint32_t start = 0; // the first ms (near 0xFFFFFFFF tests the wrap)
  std::uint32_t duration = 30000;
  std::uint32_t warm_up = 3000; // checks start after this
  int silent_cmd = -1;          // this command goes unanswered ...
  int silent_count = -1;        // ... this many times after the warm-up (-1:
                                // always, from the start)
  int error_cmd = -1;           // this command is answered with '!'
  // MSP_BOXIDS pages in order; a page past the end is answered with '!'.
  std::vector<Bytes> pages = {kBoxIdsMask8};
  Bytes status = kStatusOverrideOn;
};

struct SlowFcRun {
  std::uint32_t worst_status_age = 0; // after the warm-up
  std::uint32_t unknown_override_ms = 0;
  std::uint32_t not_accepted_ms = 0; // rc_accepted() false
  std::uint32_t longest_rc_gap = 0;  // between two RC frames sent
};

SlowFcRun run_slow_fc(sd::FcLink &fc, const SlowFc &setup) {
  constexpr std::uint32_t kAnswerMs = 19;
  const std::uint16_t ch[sd::msp::kRcChannels] = {1500, 1500, 1000, 1500,
                                                  1500, 1500, 1500, 1500};
  SlowFcRun run;
  int pending = -1;         // the command waiting for its answer
  std::size_t page_req = 0; // the MSP_BOXIDS page asked for
  int silent_left = setup.silent_count;
  std::uint32_t sent_at = 0;
  bool rc_seen = false;
  std::uint32_t last_rc = 0;
  for (std::uint32_t i = 0; i <= setup.duration; ++i) {
    const std::uint32_t t = setup.start + i; // wraps like millis()
    if (i % 20 == 0) {
      fc.set_rc(ch);
    }
    if (pending >= 0 && t - sent_at >= kAnswerMs) {
      Bytes payload;
      bool error = pending == setup.error_cmd;
      if (pending == sd::msp::kStatus) {
        payload = setup.status;
      } else if (pending == sd::msp::kBoxIds) {
        if (page_req < setup.pages.size()) {
          payload = setup.pages[page_req];
        } else {
          error = true;
        }
      } else if (pending == sd::msp::kApiVersion) {
        payload = {0, 1, 48};
      } else if (pending != sd::msp::kSetRawRc) {
        payload = Bytes(9, 0);
      }
      bool silent = pending == setup.silent_cmd && setup.silent_count < 0;
      if (pending == setup.silent_cmd && silent_left > 0 &&
          i >= setup.warm_up) {
        silent = true;
        --silent_left;
      }
      if (!silent) {
        const char dir = error ? '!' : '>';
        if (error) {
          payload.clear();
        }
        answer(fc,
               reply_frame(static_cast<std::uint8_t>(pending), payload, dir),
               t);
      }
      pending = -1;
    }
    if (pending < 0) {
      Bytes req;
      const int cmd = poll_frame(fc, t, req);
      if (cmd >= 0) {
        pending = cmd;
        // A paged request has a 1-byte payload (size req[3]) with the page.
        page_req = 0;
        if (cmd == sd::msp::kBoxIds && req[3] == 1) {
          page_req = req[5];
        }
        sent_at = t;
        if (cmd == sd::msp::kSetRawRc) {
          if (rc_seen) {
            run.longest_rc_gap = std::max(run.longest_rc_gap, t - last_rc);
          }
          rc_seen = true;
          last_rc = t;
        }
      }
    }
    if (i < setup.warm_up) {
      continue;
    }
    run.worst_status_age =
        std::max(run.worst_status_age, t - fc.telemetry().status_ms);
    if (fc.override_state(t) == sd::OverrideState::kUnknown) {
      ++run.unknown_override_ms;
    }
    if (!fc.rc_accepted(t)) {
      ++run.not_accepted_ms;
    }
  }
  return run;
}

} // namespace

TEST(FcLink, ASlowFcKeepsOverrideKnownWhileRcStreams) {
  // Before #252 the status went 1-3 s stale here and override stayed unknown.
  sd::FcLink fc;
  const SlowFcRun run = run_slow_fc(fc, SlowFc{});
  EXPECT_LT(run.worst_status_age, sd::kOverrideStatusMaxAgeMs);
  EXPECT_EQ(run.unknown_override_ms, 0U);
  // The box list is read again before it would be forgotten (10 s).
  EXPECT_TRUE(fc.has_boxes());
  // RC still flows: no gap reaches kRcMaxGapMs, so ARM / RESUME stay possible.
  EXPECT_LT(run.longest_rc_gap, sd::kRcMaxGapMs);
  EXPECT_EQ(run.not_accepted_ms, 0U);
  EXPECT_GE(fc.counters().rc_sent, 1350U); // of 1501 RC sets in 30 s
  EXPECT_EQ(fc.counters().timeouts, 0U);
}

TEST(FcLink, ASlowFcKeepsOverrideKnownAcrossTheMillisWrap) {
  sd::FcLink fc;
  SlowFc setup;
  setup.start = 0xFFFFFFFFU - 15000U; // wraps half way through the 30 s
  const SlowFcRun run = run_slow_fc(fc, setup);
  EXPECT_LT(run.worst_status_age, sd::kOverrideStatusMaxAgeMs);
  EXPECT_EQ(run.unknown_override_ms, 0U);
  EXPECT_EQ(run.not_accepted_ms, 0U);
}

TEST(FcLink, ASlowFcReadsABoxListLongerThanOnePage) {
  // 32 boxes on page 0 without MSP OVERRIDE: page 1 must get a slot too, or
  // the list is never read again and override turns unknown after 10 s.
  sd::FcLink fc;
  SlowFc setup;
  setup.pages = {kBoxIdsPage0Full, {51, 52, 53, 50, 57}}; // MSP OVERRIDE: 35
  setup.status = kStatusOverrideOff;
  setup.status[15] = 1; // one extra mode byte ...
  setup.status.insert(setup.status.begin() + 16, 0x08); // ... bit 35 on
  const SlowFcRun run = run_slow_fc(fc, setup);
  EXPECT_EQ(fc.override_box(), 35);
  EXPECT_EQ(run.unknown_override_ms, 0U);
  EXPECT_EQ(run.not_accepted_ms, 0U);
}

TEST(FcLink, AnFcSilentOnStatusCostsRcAboutAsMuchAsBefore252) {
  // An FC that answers RC but never MSP_STATUS. A failed urgent request costs
  // RC a timeout and a drain (~120 ms gap, #188 needs 1 s of acks), so from
  // the 2nd failure in a row that kind backs off, up to kUrgentBackoffMs.
  // This same run on the code before #252 (dev at af455e9): 17 timeouts, RC
  // not accepted for 15803 ms (the normal status poll times out too); with
  // #252 and no back-off: 139 and every ms. The limits are this code's
  // numbers: 3 timeouts and 501 ms more than before #252, the price of
  // retrying one lost status reply at once (#254 review).
  sd::FcLink fc;
  SlowFc setup;
  setup.silent_cmd = sd::msp::kStatus;
  const SlowFcRun run = run_slow_fc(fc, setup);
  EXPECT_LE(fc.counters().timeouts, 20U);
  EXPECT_LE(run.not_accepted_ms, 16304U);
  // No status: never known, on every checked ms.
  EXPECT_EQ(run.unknown_override_ms, setup.duration - setup.warm_up + 1);
}

TEST(FcLink, AnFcRefusingStatusIsNoWorseThanBefore252) {
  // The same with every MSP_STATUS answered '!': the failures back off too
  // (#254 review), and an error costs no timeout.
  sd::FcLink fc;
  SlowFc setup;
  setup.error_cmd = sd::msp::kStatus;
  const SlowFcRun run = run_slow_fc(fc, setup);
  EXPECT_EQ(fc.counters().timeouts, 0U);
  EXPECT_EQ(run.not_accepted_ms, 0U);
  EXPECT_EQ(run.unknown_override_ms, setup.duration - setup.warm_up + 1);
}

TEST(FcLink, OneLostStatusReplyKeepsOverrideKnown) {
  // #254 review: one lost reply is retried at once, not after a back-off.
  sd::FcLink fc;
  SlowFc setup;
  setup.silent_cmd = sd::msp::kStatus;
  setup.silent_count = 1;
  const SlowFcRun run = run_slow_fc(fc, setup);
  EXPECT_EQ(fc.counters().timeouts, 1U);
  EXPECT_LT(run.worst_status_age, sd::kOverrideStatusMaxAgeMs);
  EXPECT_EQ(run.unknown_override_ms, 0U);
}

TEST(FcLink, ARefusedBoxListPageDoesNotStopRc) {
  // #254 review: page 0 is full without MSP OVERRIDE and page 1 is answered
  // '!'. Before the fix box_page_ stayed 1, MSP_BOXIDS went before RC on
  // every poll and RC stopped for good.
  sd::FcLink fc;
  SlowFc setup;
  setup.pages = {kBoxIdsPage0Full};
  const SlowFcRun run = run_slow_fc(fc, setup);
  EXPECT_LT(run.longest_rc_gap, sd::kRcMaxGapMs);
  EXPECT_EQ(run.not_accepted_ms, 0U);
  EXPECT_GE(fc.counters().rc_sent, 1350U); // of 1501 RC sets in 30 s
  EXPECT_GE(fc.counters().error_replies, 1U);
}

// --- #236: FC_TELEMETRY polls, values, ages and mode bits ------------------

namespace {

// MSP_STATUS like kStatusOverrideOff with the flight mode flags `flags`
// (bit n = box n of MSP_BOXIDS; bit 0 = ARM).
Bytes status_with_flags(std::uint32_t flags) {
  Bytes status = kStatusOverrideOff;
  for (std::size_t i = 0; i < 4; ++i) {
    status[6 + i] = static_cast<std::uint8_t>((flags >> (8 * i)) & 0xFF);
  }
  return status;
}

// kBoxIdsMask8 positions: ARM 0, ANGLE 1, ALTHOLD 4, FAILSAFE 6, POSHOLD 7,
// MSP OVERRIDE 22.
constexpr std::uint32_t kBitArm = 1U << 0;
constexpr std::uint32_t kBitAngle = 1U << 1;
constexpr std::uint32_t kBitAltHold = 1U << 4;
constexpr std::uint32_t kBitFailsafe = 1U << 6;
constexpr std::uint32_t kBitPosHold = 1U << 7;
constexpr std::uint32_t kBitOverride = 1U << 22;

// The reply payloads of the FC in TelemetryValues: range 123 cm, altitude
// 98 cm and vario -5 cm/s, RC 1000 + 100 * i, motors 1100 + i, debug -1..-4,
// 2.50 A and 56 mAh.
Bytes payload_for(int cmd) {
  if (cmd == sd::msp::kSonarAltitude) {
    return {123, 0, 0, 0};
  }
  if (cmd == sd::msp::kAltitude) {
    return {98, 0, 0, 0, 0xFB, 0xFF};
  }
  if (cmd == sd::msp::kRc) {
    Bytes p;
    for (std::uint16_t i = 0; i < 8; ++i) {
      const std::uint16_t us = static_cast<std::uint16_t>(1000 + 100 * i);
      p.push_back(static_cast<std::uint8_t>(us & 0xFF));
      p.push_back(static_cast<std::uint8_t>(us >> 8));
    }
    return p;
  }
  if (cmd == sd::msp::kMotor) {
    Bytes p;
    for (std::uint16_t i = 0; i < 8; ++i) {
      const std::uint16_t v = static_cast<std::uint16_t>(1100 + i);
      p.push_back(static_cast<std::uint8_t>(v & 0xFF));
      p.push_back(static_cast<std::uint8_t>(v >> 8));
    }
    return p;
  }
  if (cmd == sd::msp::kDebug) {
    return {0xFF, 0xFF, 0xFE, 0xFF, 0xFD, 0xFF, 0xFC, 0xFF,
            0,    0,    0,    0,    0,    0,    0,    0};
  }
  if (cmd == sd::msp::kAnalog) {
    return {111, 56, 0, 0, 0, 250, 0, 0x56, 0x04};
  }
  if (cmd == sd::msp::kAttitude) {
    return Bytes(6, 0);
  }
  if (cmd == sd::msp::kBoxIds) {
    return kBoxIdsMask8;
  }
  if (cmd == sd::msp::kStatus) {
    return status_with_flags(kBitArm | kBitAngle | kBitAltHold | kBitPosHold |
                             kBitOverride);
  }
  return {0, 1, 48}; // MSP_API_VERSION
}

} // namespace

TEST(FcLinkTelemetry, PollsEachValueAt10Hz) {
  sd::FcLink fc;
  std::vector<int> sent;
  run_ideal_fc(fc, 999, &sent); // one second
  for (const int cmd : {sd::msp::kSonarAltitude, sd::msp::kAltitude,
                        sd::msp::kRc, sd::msp::kMotor, sd::msp::kDebug}) {
    EXPECT_EQ(std::count(sent.begin(), sent.end(), cmd), 10) << cmd;
  }
  // Start-up order unchanged: attitude, status, analog, API version, box list
  // first, then the FC_TELEMETRY polls.
  ASSERT_GE(sent.size(), 10U);
  EXPECT_EQ(sent[0], sd::msp::kAttitude);
  EXPECT_EQ(sent[3], sd::msp::kApiVersion);
  EXPECT_EQ(sent[4], sd::msp::kBoxIds);
  EXPECT_EQ(sent[5], sd::msp::kSonarAltitude);
  EXPECT_EQ(fc.counters().timeouts, 0U);
}

TEST(FcLinkTelemetry, NothingReceivedYet) {
  sd::FcLink fc;
  const sd::FcTelemetry m = fc.fc_telemetry(0);
  EXPECT_EQ(m.range_cm, sd::kRangeUnknown);
  EXPECT_EQ(m.alt_cm, 0);
  EXPECT_EQ(m.vario_cms, 0);
  for (std::size_t i = 0; i < sd::kFcTelemetryRc; ++i) {
    EXPECT_EQ(m.rc[i], 0) << i;
  }
  EXPECT_EQ(m.motor[0], 0);
  EXPECT_EQ(m.debug[0], 0);
  EXPECT_EQ(m.amperage_ca, 0);
  EXPECT_EQ(m.mah_drawn, 0);
  EXPECT_EQ(m.modes, 0);
  EXPECT_EQ(m.max_age_ms, sd::kAgeUnknown);
}

TEST(FcLinkTelemetry, TelemetryValuesAndTheOldestAge) {
  sd::FcLink fc;
  for (std::uint32_t t = 0; t <= 1000; ++t) {
    const int cmd = poll_cmd(fc, t);
    if (cmd >= 0) {
      answer(fc, reply_frame(static_cast<std::uint8_t>(cmd), payload_for(cmd)),
             t);
    }
  }
  const sd::FcTelemetry m = fc.fc_telemetry(1000);
  EXPECT_EQ(m.range_cm, 123);
  EXPECT_EQ(m.alt_cm, 98);
  EXPECT_EQ(m.vario_cms, -5);
  for (std::size_t i = 0; i < sd::kFcTelemetryRc; ++i) {
    EXPECT_EQ(m.rc[i], 1000 + 100 * i) << i;
  }
  for (std::size_t i = 0; i < sd::kFcTelemetryMotors; ++i) {
    EXPECT_EQ(m.motor[i], 1100 + i) << i;
  }
  for (std::size_t i = 0; i < sd::kFcTelemetryDebug; ++i) {
    EXPECT_EQ(m.debug[i], -1 - static_cast<int>(i)) << i;
  }
  EXPECT_EQ(m.amperage_ca, 250);
  EXPECT_EQ(m.mah_drawn, 56);
  EXPECT_EQ(m.modes, sd::kModeArmed | sd::kModeAngle | sd::kModeAltHold |
                         sd::kModePosHold | sd::kModeMspOverride);
  // The oldest value: MSP_STATUS and MSP_ANALOG at 5 Hz.
  const sd::FcValues &v = fc.telemetry();
  const std::uint32_t oldest =
      std::max({1000 - v.range_ms, 1000 - v.altitude_ms, 1000 - v.rc_ms,
                1000 - v.motors_ms, 1000 - v.debug_ms, 1000 - v.analog_ms,
                1000 - v.status_ms});
  EXPECT_EQ(m.max_age_ms, oldest);
  EXPECT_LE(m.max_age_ms, sd::kStatusPeriodMs);
  // Saturated at kAgeMax while the values are still kept (under 10 s).
  EXPECT_EQ(fc.fc_telemetry(1000 + 9000).max_age_ms,
            std::min<std::uint32_t>(sd::kAgeMax, 9000 + oldest));
  EXPECT_EQ(fc.fc_telemetry(v.status_ms + 0x10000).max_age_ms, sd::kAgeMax);
}

TEST(FcLinkTelemetry, RangeOutOfI16IsClampedAndNegativeIsUnknown) {
  const std::vector<std::pair<Bytes, std::int16_t>> cases = {
      {{0xFE, 0xFF, 0xFF, 0xFF}, sd::kRangeUnknown}, // -2: hardware failure
      {{0xFF, 0xFF, 0xFF, 0xFF}, sd::kRangeUnknown}, // -1: out of range
      {{0x40, 0x9C, 0x00, 0x00}, 32767},             // 40000 cm
      {{0x00, 0x00, 0x00, 0x00}, 0}};
  for (const auto &c : cases) {
    sd::FcLink fc;
    for (std::uint32_t t = 0; t <= 300; ++t) {
      const int cmd = poll_cmd(fc, t);
      if (cmd == sd::msp::kSonarAltitude) {
        answer(fc, reply_frame(sd::msp::kSonarAltitude, c.first), t);
      } else if (cmd >= 0) {
        answer(fc,
               reply_frame(static_cast<std::uint8_t>(cmd), payload_for(cmd)),
               t);
      }
    }
    ASSERT_TRUE(fc.telemetry().has_range);
    EXPECT_EQ(fc.fc_telemetry(300).range_cm, c.second);
  }
}

TEST(FcLinkTelemetry, ValuesAreForgottenAfter10Seconds) {
  sd::FcLink fc;
  run_ideal_fc(fc, 1000);
  ASSERT_TRUE(fc.telemetry().has_range);
  ASSERT_TRUE(fc.telemetry().has_altitude);
  ASSERT_TRUE(fc.telemetry().has_rc);
  ASSERT_TRUE(fc.telemetry().has_motors);
  ASSERT_TRUE(fc.telemetry().has_debug);
  ASSERT_NE(fc.fc_telemetry(1000).max_age_ms, sd::kAgeUnknown);
  // The FC goes silent: poll() expires the values after kMaxValueAgeMs.
  const std::uint32_t t = 1001 + sd::kMaxValueAgeMs + 200;
  std::uint8_t out[sd::msp::kMaxFrame];
  fc.poll(t, out, sizeof(out));
  EXPECT_FALSE(fc.telemetry().has_range);
  EXPECT_FALSE(fc.telemetry().has_altitude);
  EXPECT_FALSE(fc.telemetry().has_rc);
  EXPECT_FALSE(fc.telemetry().has_motors);
  EXPECT_FALSE(fc.telemetry().has_debug);
  const sd::FcTelemetry m = fc.fc_telemetry(t);
  EXPECT_EQ(m.range_cm, sd::kRangeUnknown);
  EXPECT_EQ(m.max_age_ms, sd::kAgeUnknown);
  EXPECT_EQ(m.modes, 0);
}

TEST(FcLinkTelemetry, AShortReplyIsNotAValue) {
  sd::FcLink fc;
  for (std::uint32_t t = 0; t <= 300; ++t) {
    const int cmd = poll_cmd(fc, t);
    if (cmd == sd::msp::kRc) {
      answer(fc, reply_frame(sd::msp::kRc, Bytes(15, 0)), t); // < 8 channels
    } else if (cmd >= 0) {
      answer(fc, reply_frame(static_cast<std::uint8_t>(cmd), payload_for(cmd)),
             t);
    }
  }
  EXPECT_FALSE(fc.telemetry().has_rc);
  EXPECT_GE(fc.counters().unexpected, 1U);
  EXPECT_EQ(fc.fc_telemetry(300).max_age_ms, sd::kAgeUnknown);
}

TEST(FcLinkTelemetry, ModeBitsFollowTheBoxList) {
  sd::FcLink fc;
  // Status before any box list: only ARMED is known.
  for (std::uint32_t t = 0; t <= 300; ++t) {
    const int cmd = poll_cmd(fc, t);
    if (cmd == sd::msp::kStatus) {
      answer(fc,
             reply_frame(sd::msp::kStatus,
                         status_with_flags(kBitArm | kBitAngle | kBitAltHold)),
             t);
    } else if (cmd >= 0 && cmd != sd::msp::kBoxIds) {
      answer(fc, reply_frame(static_cast<std::uint8_t>(cmd), payload_for(cmd)),
             t);
    }
  }
  EXPECT_FALSE(fc.has_boxes());
  EXPECT_EQ(fc.modes(), sd::kModeArmed);

  // Box list read: every bit at the position the list gives.
  run_fc(fc, 301, 1300, kBoxIdsMask8,
         status_with_flags(kBitAngle | kBitPosHold | kBitFailsafe));
  ASSERT_TRUE(fc.has_boxes());
  EXPECT_EQ(fc.modes(), sd::kModeAngle | sd::kModePosHold | sd::kModeFailsafe);
  run_fc(fc, 1301, 1700, kBoxIdsMask8,
         status_with_flags(kBitArm | kBitAltHold | kBitOverride));
  EXPECT_EQ(fc.modes(),
            sd::kModeArmed | sd::kModeAltHold | sd::kModeMspOverride);
  EXPECT_EQ(fc.fc_telemetry(1700).modes, fc.modes());

  // An FC without the MSP OVERRIDE box (mask 0): bit 22 is another box.
  sd::FcLink fc0;
  run_fc(fc0, 0, 1000, kBoxIdsMask0, status_with_flags(kBitOverride));
  ASSERT_TRUE(fc0.has_boxes());
  EXPECT_EQ(fc0.modes(), 0);
}

TEST(FcLinkTelemetry, BoxesOnTwoPages) {
  // Page 0 full (IDs 0-29, 60, 61: ANGLE 1, ALTHOLD 3, POSHOLD 11, FAILSAFE
  // 27) without MSP OVERRIDE, which is on page 1 (box 35).
  sd::FcLink fc;
  const Bytes page1 = {51, 52, 53, 50, 57};
  Bytes status = status_with_flags((1U << 3) | (1U << 11));
  status[15] = 1;                           // one extra mode byte ...
  status.insert(status.begin() + 16, 0x08); // ... with bit 35 on
  int pages = 0;
  for (std::uint32_t t = 0; t <= 1000; ++t) {
    Bytes req;
    const int cmd = poll_frame(fc, t, req);
    if (cmd == sd::msp::kBoxIds) {
      const bool page1_req = req[3] == 1 && req[5] == 1;
      answer(
          fc,
          reply_frame(sd::msp::kBoxIds, page1_req ? page1 : kBoxIdsPage0Full),
          t);
      ++pages;
    } else if (cmd == sd::msp::kStatus) {
      answer(fc, reply_frame(sd::msp::kStatus, status), t);
    } else if (cmd >= 0) {
      answer(fc, reply_frame(static_cast<std::uint8_t>(cmd), payload_for(cmd)),
             t);
    }
  }
  EXPECT_EQ(pages, 2);
  EXPECT_EQ(fc.override_box(), 35);
  EXPECT_EQ(fc.modes(),
            sd::kModeAltHold | sd::kModePosHold | sd::kModeMspOverride);
}

TEST(FcLinkTelemetry, AFullPageWithEveryBoxIsTheWholeList) {
  // 32 boxes on page 0 with all five looked up: no page 1 request.
  sd::FcLink fc;
  Bytes page0 = kBoxIdsPage0Full;
  page0[28] = sd::msp::kBoxMspOverride;
  int pages = 0;
  for (std::uint32_t t = 0; t <= 500; ++t) {
    Bytes req;
    const int cmd = poll_frame(fc, t, req);
    if (cmd == sd::msp::kBoxIds) {
      EXPECT_EQ(req[3], 0) << "page 0 only, no payload";
      answer(fc, reply_frame(sd::msp::kBoxIds, page0), t);
      ++pages;
    } else if (cmd >= 0) {
      answer(fc, reply_frame(static_cast<std::uint8_t>(cmd), payload_for(cmd)),
             t);
    }
  }
  EXPECT_EQ(pages, 1);
  EXPECT_EQ(fc.override_box(), 28);
}

TEST(FcLinkTelemetry, ADebugReplyOfAnotherLengthIsRefused) {
  // Betaflight 2026.6 sends 8 x i16 (16 bytes); 18 bytes is not that format.
  sd::FcLink fc;
  for (std::uint32_t t = 0; t <= 300; ++t) {
    const int cmd = poll_cmd(fc, t);
    if (cmd == sd::msp::kDebug) {
      answer(fc, reply_frame(sd::msp::kDebug, Bytes(18, 1)), t);
    } else if (cmd >= 0) {
      answer(fc, reply_frame(static_cast<std::uint8_t>(cmd), payload_for(cmd)),
             t);
    }
  }
  EXPECT_FALSE(fc.telemetry().has_debug);
  EXPECT_GE(fc.counters().unexpected, 1U);
}
