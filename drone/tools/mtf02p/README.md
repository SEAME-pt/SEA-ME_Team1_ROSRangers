# mtf02p: MTF-02P bench logs (#200)

`mtf02p_analyze.py` reads the three bench logs of [MTF-02P Bench Results](../../../docs/PraticalPlan/05%20Hardware/MTF-02P%20Bench%20Results.md) and prints one Markdown table each. With `--plots DIR` it also writes `height.png`, `baro_rest.png` and `flow.png`.

| Option | Log columns | What it gives |
|---|---|---|
| `--height` | `real_cm,t_s,rangefinder_cm,fc_altitude_cm` | Per measured height: the rangefinder's mean, error and spread, and the baro (`MSP_ALTITUDE`) |
| `--baro` | `t_s,fc_altitude_cm,rangefinder_cm` | Baro at rest: mean, spread, min–max and drift (end − start) |
| `--flow` | `t_s,step,msg,quality,a,b` | Per pass along the floor line: flow sums, the median height, the scale (\|sum\| × height ÷ `--line-mm`), the cross-axis share and the quality |

```bash
python3 drone/tools/mtf02p/mtf02p_analyze.py --height h.csv --baro b.csv --flow f.csv --plots out/
```

Unit tests: `drone/tests/tools/test_mtf02p.py` (`pytest drone/tests/tools`; the plot test needs `matplotlib`, from `drone/tools/bench/requirements.txt`).
