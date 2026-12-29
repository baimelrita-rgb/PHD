# DARPA OpTC: process-creation events

`process_create/2019-09-DD.parquet`: every eCAR `PROCESS/CREATE` event of 129 Windows 10 hosts, 17-25 Sep 2019
(5,080,377 rows; files follow US Eastern days, `ts` is a UTC instant). Hosts: all 29 clients named in the official
red-team report plus 100 random others (seed 20261229; list in `selection.json`).

Rebuild: `pip install -r requirements.txt`, `python scripts/download_optc.py`, `python scripts/build_optc.py`.
One host-day was compared row by row with its full source file: identical (`scripts/check_extract.py`).

**Sources.** Data: DARPA OpTC, public release (github.com/FiveDirections/OpTC-data), read from the unofficial parquet
mirror `equalNull/labelled-optc-sepDD` on Hugging Face, which has no dataset card. Ground truth: official report in `ground_truth/`.

**Know before use**
- `is_malicious` comes from the mirror, not from DARPA. Its method is undocumented; validate against the report.
- Telemetry and red team are real, but the hosts are an evaluation testbed, not an organisation's employees.
- 22 of the 29 attacked hosts have at most 4 labelled rows. See `QUALITY.json`.
- Host coverage differs by day (55 hosts on 17 Sep, 127 on 18-22 Sep, 129 on 23-25 Sep); 25 Sep ends at 18:38 UTC.
- 90 exact duplicate rows and 2,257 empty command lines are kept as in the source.
- Labels contain noise: on hosts 0974 and 0402 one run of `C:\ncr\DeleteArchiveSecurity.bat` is marked malicious, although the same
  scheduled command appears about 1.2 million times as benign across all 129 hosts.
- Attacks are short: malicious rows fall in only 37 host-hours, at most 4 distinct hours per host.
- Encoded PowerShell is not attack-only: 760 benign rows on 127 hosts.
