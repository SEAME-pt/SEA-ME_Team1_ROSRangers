# sim2real: the sim-to-real command sequence (#244)

The Module 1 sim-to-real report ([Sim-to-Real Report](../../../docs/PraticalPlan/03%20Architecture/Sim-to-Real%20Report.md)) sends one fixed command sequence through every run and compares what reaches the FC.

| File | What |
|---|---|
| `sequence.py` | The sequence (level, roll / pitch / yaw-rate steps of ±300 and ±1000 stick units, back to level; 22 s at 50 Hz) and the RC channels the ESP sends for each step (`setpoint_to_rc()` from `sd_protocol`) |
| `player.py` | Run 3 sender logic, used by `ground_link.py`'s key `p`: the active step at each moment and the sends log (`t_send_s, step, cmd_*`) |
| `merge.py` | Run 3 (drone): joins the sender's log and the `MSP_RC` log of `msp_check.py --usb rc --log` on time (both `time.monotonic()` on the same laptop) into one run log for `analyze.py` |
| `analyze.py` | Reads a run log (CSV) and prints the command → FC latency over the steps that change the command (median and max; p99 only from 100 steps up), the send rate and the missing readings; `--plot out.png` draws sent against read back per axis |

Run 2 (Betaflight SITL) is the test `drone/tests/sitl/test_sim2real_sequence.py`: it runs in CI's `betaflight-sitl` job and with `make test-sitl`, and writes its log to `$SIM2REAL_OUT` (default `results/sim2real/`, git-ignored).

```bash
python3 drone/tools/sim2real/analyze.py results/sim2real/bf_sitl_<date>.csv --plot bf_sitl.png
```

Unit tests: `drone/tests/tools/test_sim2real.py` (`pytest drone/tests/tools`).

Run 3 on the drone (props off, safety pilot, after #236). Decided on #244: the sequence goes through `ground_link.py` under the bench exception to REQ-SAF-023, and the operator ARMs first (`p` never arms):

```bash
python3 drone/tools/bench/msp_check.py --usb rc --rate 50 --log reads.csv   # terminal 1: the FC over USB
python3 drone/tools/bench/ground_link.py --sends-log sends.csv               # terminal 2
#   n, wait 2 s, a (operator ARM), then p: plays the sequence (22 s), logs each send
python3 drone/tools/sim2real/analyze.py sends.csv --reads reads.csv --axes yaw --plot run3.png   # mask 8: yaw only
python3 drone/tools/sim2real/merge.py sends.csv reads.csv -o run3.csv      # optional: one file, one reading per send
```

`player.py` is the sender's logic: which step is active when, and the sends-log row. With mask 8 only yaw reaches the FC; the report reads yaw only until #104 allows more axes.
