# KB v2 observability mask from ATT&CK data components (no labels)

| method | n | raw AP | raw F1 | +logic (pred. hist) AP | +logic (pred. hist) F1 | +logic (oracle hist) AP | CVR raw | bag AUC | train s |
|---|---|---|---|---|---|---|---|---|---|
| mil_max [obsmask] | 24 | 0.177 ± 0.179 | 0.150 ± 0.154 | 0.181 ± 0.181 | 0.148 ± 0.155 | 0.176 ± 0.177 | 0.402 ± 0.432 | 0.813 ± 0.145 | 37 |
| nesy [obsmask] | 24 | 0.210 ± 0.139 | 0.142 ± 0.137 | 0.196 ± 0.147 | 0.082 ± 0.110 | 0.176 ± 0.150 | 0.696 ± 0.374 | 0.701 ± 0.148 | 155 |

Per-tactic window AP (raw encoder output)

| method | credential_access | discovery | execution | exfiltration | initial_access | privilege_escalation | reconnaissance |
|---|---|---|---|---|---|---|---|
| mil_max [obsmask] | 0.019 ± 0.016 | 0.123 ± 0.240 | 0.156 ± 0.252 | 0.787 ± 0.347 | 0.118 ± 0.200 | 0.129 ± 0.330 | 0.495 ± 0.491 |
| nesy [obsmask] | 0.009 ± 0.010 | 0.024 ± 0.080 | 0.041 ± 0.153 | 0.872 ± 0.330 | 0.047 ± 0.138 | 0.722 ± 0.429 | 0.370 ± 0.476 |
