"""Compare one extracted host-day with a full copy of the source file, row by row."""
import sys, duckdb
full, part = sys.argv[1:3]
C = "timestamp,hostname,principal,pid,ppid,image_path,parent_image_path,command_line,is_malicious"
c = duckdb.connect()
a = f"select {C} from '{full}' where object='PROCESS' and action='CREATE'"; b = f"select {C} from '{part}'"
n = [c.execute(f"select count(*) from ({x})").fetchone()[0] for x in (a, b)]
d = [c.execute(f"select count(*) from (({x}) except all ({y}))").fetchone()[0] for x, y in ((a, b), (b, a))]
print("rows", n, "differences", d); assert n[0] == n[1] and d == [0, 0]
