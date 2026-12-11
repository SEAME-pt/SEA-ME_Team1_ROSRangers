# sim2real: the sim-to-real command sequence (#244)

The Module 1 sim-to-real report ([Sim-to-Real Report](../../../docs/PraticalPlan/03%20Architecture/Sim-to-Real%20Report.md)) sends one fixed command sequence through every run and compares what reaches the FC.

| File | What |
|---|---|
| `sequence.py` | The sequence (level, roll / pitch / yaw-rate steps of ±300 and ±1000 stick units, back to level; 22 s at 50 Hz) and the RC channels the ESP sends for each step (`setpoint_to_rc()` from `sd_protocol`) |
| `player.py` | Run 3 sender logic, used by `ground_link.py`'s key `p`: the active step at each moment and the sends log (`t_send_s, step, cmd_*`) |
| `run1_steps.py` | Run 1 (PX4 SITL): writes the sequence in degrees as JSON (`/control/attitude_setpoint` signs), for `make sim-sequence`, whose scenario cannot import `sequence.py` |
| `merge.py` | Optional, for reading by eye: joins a sends log and an `msp_check.py --usb rc --log` file on time into one file, one reading per send. `analyze.py --reads` does the timing from the raw readings directly |
| `analyze.py` | Reads a run log (CSV), or a sends log with `--reads` (run 3), and prints the command → FC latency over the steps that change the command (median and max; p99 only from 100 steps up), the send rate and the missing readings; `--plot out.png` draws sent against read back per axis |

Run 1 (PX4 SITL) is `make sim-sequence` in `drone/ground/` (needs `env/sim.env` and the PX4 image, as `make sim-hold`): no controller, no `mission_node`; `sends.csv`, `px4_in.csv`, `response.csv` and `summary.md` (one timing row per change of the command) in `drone/ground/logs/sim-sequence/<start time>/`. The scenario and its checks: `drone/ground/src/simulation/sim_smoke/sim_smoke/sequence_*.py`.

Run 2 (Betaflight SITL) is the test `drone/tests/sitl/test_sim2real_sequence.py`: it runs in CI's `betaflight-sitl` job and with `make test-sitl`, and writes its log to `$SIM2REAL_OUT` (default `results/sim2real/`, git-ignored).

```bash
python3 drone/tools/sim2real/analyze.py results/sim2real/bf_sitl_<date>.csv --plot bf_sitl.png
```

Unit tests: `drone/tests/tools/test_sim2real.py` (`pytest drone/tests/tools`).

Run 3 on the drone (props off, FC disarmed with SA off, safety pilot at the radio, SD in the ground-control position; #236 is set up since 2026-12-02; its `diff all` and the ADR-010 entry are still to come). Decided on #244: the sequence goes through `ground_link.py`. It complies with REQ-SAF-023 as written: the operator sends the ESP ARM (`a`), and `p` never does. [Safety Rules](../../../docs/PraticalPlan/05%20Hardware/Safety%20Rules.md) #14 and #18 apply.

```bash
python3 drone/tools/bench/msp_check.py --usb rc --rate 50 --log reads.csv   # terminal 1: the FC over USB
python3 drone/tools/bench/ground_link.py --sends-log sends.csv               # terminal 2
#   n, wait 2 s, a (the operator's ESP ARM), wait for STREAMING, then p: plays the sequence (22 s)
#   and logs each send to a new sends_<date>_<time>.csv
python3 drone/tools/sim2real/analyze.py sends_<date>_<time>.csv --reads reads.csv --axes yaw --plot run3.png   # mask 8: yaw only
python3 drone/tools/sim2real/merge.py sends_<date>_<time>.csv reads.csv -o run3.csv   # optional: one file, one reading per send, to read by eye
```

`player.py` is the sender's logic: which step is active when, and the sends-log row. With mask 8 only yaw reaches the FC; the report reads yaw only; roll and pitch would need mask 11 on the bench, the safety pilot's call (#244).
