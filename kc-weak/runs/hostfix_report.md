# Step 3 (fixed): host encoder + label-derived observability mask, 5 seeds

| method | n | raw AP | raw F1 | +logic (pred. hist) AP | +logic (pred. hist) F1 | +logic (oracle hist) AP | CVR raw | bag AUC | train s |
|---|---|---|---|---|---|---|---|---|---|
| mil_max [hostfix] | 40 | 0.403 ± 0.157 | 0.350 ± 0.140 | 0.407 ± 0.158 | 0.311 ± 0.176 | 0.397 ± 0.172 | 0.187 ± 0.297 | 0.950 ± 0.046 | 33 |
| nesy [hostfix] | 40 | 0.426 ± 0.150 | 0.359 ± 0.151 | 0.431 ± 0.155 | 0.334 ± 0.176 | 0.424 ± 0.156 | 0.268 ± 0.273 | 0.941 ± 0.068 | 171 |

Per-tactic window AP (raw encoder output)

| method | credential_access | discovery | execution | exfiltration | initial_access | privilege_escalation | reconnaissance |
|---|---|---|---|---|---|---|---|
| mil_max [hostfix] | 0.036 ± 0.020 | 0.242 ± 0.262 | 0.293 ± 0.317 | 0.832 ± 0.341 | 0.232 ± 0.226 | 0.813 ± 0.356 | 0.754 ± 0.390 |
| nesy [hostfix] | 0.024 ± 0.016 | 0.164 ± 0.189 | 0.494 ± 0.407 | 0.871 ± 0.329 | 0.212 ± 0.236 | 0.716 ± 0.444 | 0.885 ± 0.286 |
