# Step 3 (fixed): host encoder with per-host input projections + observability mask

| method | n | raw AP | raw F1 | +logic (pred. hist) AP | +logic (pred. hist) F1 | +logic (oracle hist) AP | CVR raw | bag AUC | train s |
|---|---|---|---|---|---|---|---|---|---|
| mil_max [hostfix] | 24 | 0.414 ± 0.166 | 0.365 ± 0.147 | 0.419 ± 0.167 | 0.359 ± 0.157 | 0.417 ± 0.166 | 0.059 ± 0.176 | 0.953 ± 0.040 | 35 |
| nesy [hostfix] | 24 | 0.455 ± 0.125 | 0.408 ± 0.121 | 0.462 ± 0.127 | 0.398 ± 0.134 | 0.457 ± 0.127 | 0.252 ± 0.282 | 0.948 ± 0.060 | 186 |

Per-tactic window AP (raw encoder output)

| method | credential_access | discovery | execution | exfiltration | initial_access | privilege_escalation | reconnaissance |
|---|---|---|---|---|---|---|---|
| mil_max [hostfix] | 0.035 ± 0.018 | 0.224 ± 0.220 | 0.357 ± 0.313 | 0.806 ± 0.347 | 0.237 ± 0.226 | 0.751 ± 0.401 | 0.841 ± 0.356 |
| nesy [hostfix] | 0.023 ± 0.013 | 0.158 ± 0.159 | 0.581 ± 0.392 | 0.871 ± 0.329 | 0.190 ± 0.214 | 0.792 ± 0.406 | 0.930 ± 0.216 |

Reference (flat, L=60):
| method | n | raw AP | raw F1 | +logic (pred. hist) AP | +logic (pred. hist) F1 | +logic (oracle hist) AP | CVR raw | bag AUC | train s |
|---|---|---|---|---|---|---|---|---|---|
| mil_max [main] | 24 | 0.453 ± 0.111 | 0.392 ± 0.101 | 0.457 ± 0.114 | 0.372 ± 0.092 | 0.457 ± 0.114 | 0.057 ± 0.108 | 0.951 ± 0.065 | 12 |
| mil_nor [main] | 24 | 0.046 ± 0.045 | 0.003 ± 0.002 | 0.053 ± 0.054 | 0.003 ± 0.006 | 0.044 ± 0.037 | 0.007 ± 0.010 | 0.731 ± 0.078 | 12 |
| nesy [main] | 24 | 0.448 ± 0.145 | 0.389 ± 0.128 | 0.464 ± 0.145 | 0.410 ± 0.140 | 0.456 ± 0.148 | 0.194 ± 0.196 | 0.961 ± 0.046 | 79 |
| sup [main] | 24 | 0.686 ± 0.084 | 0.640 ± 0.128 | 0.684 ± 0.091 | 0.476 ± 0.207 | 0.670 ± 0.093 | 0.349 ± 0.185 | 0.962 ± 0.039 | 11 |

Per-tactic window AP (raw encoder output)

| method | credential_access | discovery | execution | exfiltration | initial_access | privilege_escalation | reconnaissance |
|---|---|---|---|---|---|---|---|
| mil_max [main] | 0.018 ± 0.014 | 0.281 ± 0.247 | 0.449 ± 0.319 | 0.869 ± 0.328 | 0.293 ± 0.244 | 0.619 ± 0.479 | 1.000 ± 0.000 |
| mil_nor [main] | 0.007 ± 0.003 | 0.037 ± 0.104 | 0.017 ± 0.026 | 0.518 ± 0.265 | 0.036 ± 0.104 | 0.029 ± 0.101 | 0.147 ± 0.180 |
| nesy [main] | 0.012 ± 0.009 | 0.210 ± 0.232 | 0.530 ± 0.368 | 0.868 ± 0.328 | 0.263 ± 0.225 | 0.680 ± 0.429 | 0.940 ± 0.182 |
| sup [main] | 0.109 ± 0.077 | 0.551 ± 0.312 | 0.969 ± 0.071 | 0.873 ± 0.330 | 0.412 ± 0.153 | 1.000 ± 0.000 | 1.000 ± 0.000 |
