#!/usr/bin/env python3
"""Average the interleaved passes of raw/engine_ladder.txt and print the A/B deltas.

The engine-level tables in NOTES.md are means of the passes recorded in the raw log; run this on
the raw file instead of transcribing numbers by hand.

usage: agg_engine_ladder.py [raw/engine_ladder.txt]

The log is the verbatim stdout of scripts/engine_ladder.sh: `--- <title> ---` section separators,
`=== pass N variant=V md5=...` markers, and the `nib bench` markdown tables that follow them
(`| depth | pp512 (tok/s) | tg128 (tok/s) |`, or the MTP table when WITH_MTP=1).
"""
import re, statistics, sys

path = sys.argv[1] if len(sys.argv) > 1 else "raw/engine_ladder.txt"
SECTION = re.compile(r"^--- (.+?) -+$")
BLOCK = re.compile(r"^=== pass \d+\s+variant=(\w+)\s+md5=(\w+)")
ROW = re.compile(r"^\|\s*(\d+)\s*\|(.+)\|$")

runs = []          # list of dicts: section, variant, md5, header, passes[[[depth, [vals]], ...]]
section, cur, header = None, None, None
for line in open(path):
    line = line.rstrip("\n")
    if SECTION.match(line):
        section = SECTION.match(line).group(1).strip()
        cur = None
        continue
    m = BLOCK.match(line)
    if m:
        # The two interleaved passes of the same variant merge into one entry, so a pass only
        # adds rows to average over.
        cur = next((e for e in runs
                    if e["section"] == section and e["variant"] == m.group(1)), None)
        if cur is None:
            cur = {"section": section, "variant": m.group(1), "md5": m.group(2), "header": None,
                   "passes": []}
            runs.append(cur)
        header = None
        continue
    if line.startswith("| depth") and cur is not None:
        header_now = [c.strip() for c in line.strip().strip("|").split("|")][1:]  # drops "depth"
        if cur["passes"] and not cur["passes"][-1]:
            # `nib bench` with a drafter prints the pp/tg header and then switches to the MTP
            # table: the empty first header belongs to the same pass, not to a new one.
            cur["passes"][-1] = []
        else:
            cur["passes"].append([])
        cur["header"] = header_now
        header = header_now
        continue
    m = ROW.match(line)
    if m and cur is not None and header:
        cells = [float(re.sub(r"±.*$", "", c).strip()) for c in m.group(2).split("|")]
        cur["passes"][-1].append((int(m.group(1)), cells))

if not runs:
    sys.exit(f"no `=== pass` blocks found in {path}")


def means(entry):
    """depth -> [mean of each measured column]"""
    acc = {}
    for p in entry["passes"]:
        for depth, vals in p:
            acc.setdefault(depth, []).append(vals)
    return {d: [statistics.mean(r[i] for r in rows) for i in range(len(rows[0]))]
            for d, rows in acc.items()}


for entry in runs:
    print(f"### {entry['section']} — variant={entry['variant']} md5={entry['md5']} "
          f"passes={len(entry['passes'])}\n")
    cols = entry["header"]
    print("| depth | " + " | ".join(cols) + " |")
    print("|---" * (1 + len(cols)) + "|")
    for depth, vals in sorted(means(entry).items()):
        print(f"| {depth:,} | " + " | ".join(f"{v:,.2f}" for v in vals) + " |")
    print()

sections = sorted({e["section"] for e in runs})
print("## Deltas (every non-prefix variant vs prefix, on means of passes)\n")
for section in sections:
    group = [e for e in runs if e["section"] == section]
    bases = [e for e in group if e["variant"] == "prefix"]
    others = [e for e in group if e["variant"] != "prefix"]
    if not bases or not others:
        continue
    cols = bases[0]["header"]
    base, base_passes = means(bases[0]), len(bases[0]["passes"])
    for other in others:
        alt, alt_passes = means(other), len(other["passes"])
        print(f"### {section}: {other['variant']} vs prefix "
              f"(means of {base_passes} and {alt_passes} passes)\n")
        print("| depth | " + " | ".join(cols) + " |")
        print("|---" * (1 + len(cols)) + "|")
        for depth in sorted(base):
            deltas = [f"{100 * (alt[depth][i] / base[depth][i] - 1):+.2f}%"
                      if base[depth][i] else "n/a"
                      for i in range(len(cols))]
            print(f"| {depth:,} | " + " | ".join(deltas) + " |")
        print()
