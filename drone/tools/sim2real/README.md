# sim2real: the sim-to-real command sequence (#244)

The Module 1 sim-to-real report ([Sim-to-Real Report](../../../docs/PraticalPlan/03%20Architecture/Sim-to-Real%20Report.md)) sends one fixed command sequence through every run and compares what reaches the FC.

| File | What |
|---|---|
| `sequence.py` | The sequence (level, roll / pitch / yaw-rate steps of ±300 and ±1000 stick units, back to level; 22 s at 50 Hz) and the RC channels the ESP sends for each step (`setpoint_to_rc()` from `sd_protocol`) |
| `analyze.py` | Reads a run log (CSV) and prints the command → FC latency per step (median, p99, max), the send rate and the missing readings; `--plot out.png` draws sent against read back per axis |

Run 2 (Betaflight SITL) is the test `drone/tests/sitl/test_sim2real_sequence.py`: it runs in CI's `betaflight-sitl` job and with `make test-sitl`, and writes its log to `$SIM2REAL_OUT` (default `results/sim2real/`, git-ignored).

```bash
python3 drone/tools/sim2real/analyze.py results/sim2real/bf_sitl_<date>.csv --plot bf_sitl.png
```

Unit tests: `drone/tests/tools/test_sim2real.py` (`pytest drone/tests/tools`).
