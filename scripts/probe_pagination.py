"""Offline design probe. Run with python scripts/probe_pagination.py."""

import tracemalloc
from time import perf_counter

tracemalloc.start()
start = perf_counter()
# Independent SEARCH cutoffs. B fails and is only reconsidered in a fresh search.
matches = {"A": [1, 2, 3], "C": [1, 2]}
dates = {1: 30, 2: 10, 3: 20}
fixed = sorted((-dates[u], f, -u) for f, ids in matches.items() for u in ids)
print("first", fixed[:2])
matches["A"].append(4)
matches["A"].remove(3)
matches["B"] = [1]
print("next", [(f, -u, -u in matches[f]) for _, f, u in fixed[2:4]])
# 500 retained per folder, 5000 overall. Estimate key storage, excluding IMAP buffers.
keys = sorted(
    (float(-uid), folder, -uid, 700, str(uid).zfill(64))
    for folder in range(10)
    for uid in range(501, 1, -1)
)
print(len(keys), tracemalloc.get_traced_memory(), perf_counter() - start)
# Single-use, fixed TTL, process-local.
tokens = {"page2": (300, fixed[2:])}
print("valid at 299", tokens["page2"][0] > 299)
print("valid at 300", tokens.pop("page2")[0] > 300)
print("after reuse/restart", tokens.get("page2"), {}.get("page2"))
