#!/usr/bin/env python3
"""Regenerate the Server A/B tables of NOTES.md straight from raw/*.json.

Every number in the Server A/B / Cross-check sections of NOTES.md is a field of a committed
capture; run this after re-running any probe so notes and raw cannot drift apart again (they did
once, see the "Provenance" note in NOTES.md).  It prints markdown tables, nothing else.

usage: agg_server_ab.py [path/to/raw]

Captures are paired by filename stem: `X_prefix.json` (spilling build) next to `X_fixed*.json`
(zero-spill build).  A stem with only `fixed` captures is reported as a single-build sample.
Field names come from srv_bench.py (sizes[]/decode[]), srv_conc.py and srv_probe.py (items[]).
"""
import json, os, re, statistics, sys

RAW = os.path.abspath(sys.argv[1] if len(sys.argv) > 1
                      else os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "raw"))
VARIANT = re.compile(r"^(prefix|fixed\d*)$")


def split_variant(fn):
    """`conc_fixed_10k.json` -> ('conc_10k', 'fixed'); the variant token may sit anywhere in the
    name, and the pair key is the name with that token removed."""
    parts = fn[:-5].split("_")
    for i, p in enumerate(parts):
        if VARIANT.match(p):
            return "_".join(parts[:i] + parts[i + 1:]), p
    return None, None


def captures():
    pairs = {}
    for fn in sorted(os.listdir(RAW)):
        if not fn.endswith(".json"):
            continue
        key, variant = split_variant(fn)
        if key:
            pairs.setdefault(key, {})[variant] = json.load(open(os.path.join(RAW, fn)))
    return pairs


def tok_map(d):
    return {s["prompt_tokens"]: s for s in d.get("sizes", [])}


def bench_table(stem, variants):
    print(f"### {stem} (srv_bench.py)\n")
    order = (["prefix"] if "prefix" in variants else []) + sorted(v for v in variants if v != "prefix")
    fixed = [v for v in order if v != "prefix"]
    toks = sorted({t for d in variants.values() for t in tok_map(d)})
    print("| prompt tok | " + " | ".join(f"{v} ms" for v in order)
          + " | " + " | ".join(f"{v} tok/s" for v in order)
          + " | " + " | ".join(f"{v} vs base" for v in fixed) + " |")
    print("|---" * (2 + 2 * len(order) + len(fixed)) + "|")
    for t in toks:
        cells, tps = [], {}
        for v in order:
            s = tok_map(variants[v]).get(t)
            cells.append(f"{s['prompt_ms_median']:,.2f}" if s else "n/a")
            tps[v] = s["prefill_tps_best"] if s else None
        deltas = []
        for v in fixed:
            deltas.append(f"{100*(tps[v]/tps['prefix']-1):+.2f}%"
                          if tps.get(v) and tps.get("prefix") else "n/a")
        print("| " + f"{t:,} | " + " | ".join(cells) + " | "
              + " | ".join(f"{tps[v]:,.1f}" if tps[v] else "n/a" for v in order)
              + " | " + " | ".join(deltas) + " |")
    for v in order:
        dec = variants[v].get("decode") or []
        if dec:
            print(f"decode {v}: best={dec[0]['best']:.2f} mean={dec[0]['mean']:.2f} tok/s "
                  f"(seed {variants[v].get('seed', 'n/a')})")
    print()


def conc_table(stem, variants):
    order = (["prefix"] if "prefix" in variants else []) + sorted(v for v in variants if v != "prefix")
    fixed = [v for v in order if v != "prefix"]
    print(f"### {stem} (srv_conc.py, aggregate prefill tok/s of "
          f"{variants[order[0]]['n']} simultaneous requests)\n")
    print("| target | achieved prompt tok | rounds | "
          + " | ".join(f"{v} median" for v in order)
          + " | " + " | ".join(f"{v} best" for v in order)
          + " | " + " | ".join(f"{v} vs base" for v in fixed) + " |")
    print("|---" * (3 + 2 * len(order) + len(fixed)) + "|")
    ref = variants[order[0]]
    cells = [f"{variants[v]['median']:,.1f}" for v in order]
    bests = [f"{variants[v]['best']:,.1f}" for v in order]
    deltas = [f"{100*(variants[v]['median']/variants['prefix']['median']-1):+.2f}%" for v in fixed] \
        if "prefix" in variants else ["n/a"] * len(fixed)
    print(f"| {ref['target_tokens']:,} | {ref['rounds'][0]['prompt_tokens']:,} | {len(ref['rounds'])} | "
          + " | ".join(cells) + " | " + " | ".join(bests) + " | " + " | ".join(deltas) + " |")
    print()


def probe_table(stem, variants):
    order = (["prefix"] if "prefix" in variants else []) + sorted(v for v in variants if v != "prefix")
    print(f"### {stem} (srv_probe.py, temperature=0, 64 completion tokens)\n")
    print("| prompt | " + " | ".join(f"{v} sha256 (2 repeats)" for v in order)
          + " | " + " | ".join(f"{v} prompt ms" for v in order)
          + " | " + " | ".join(f"{v} decode tok/s" for v in order)
          + " | " + " | ".join(f"{v} mtp tok/round" for v in order) + " |")
    print("|---" * (1 + 3 * len(order)) + "|")
    grouped = {v: {} for v in variants}
    for v, d in variants.items():
        for it in d["items"]:
            grouped[v].setdefault(it["prompt"], []).append(it)
    med = lambda xs, k: statistics.median(x[k] for x in xs)
    prompts = sorted({p for v in grouped.values() for p in v})
    identical = all(
        {x["sha256"] for x in grouped[order[0]][p]} == {x["sha256"] for x in grouped[v][p]}
        and len({x["sha256"] for x in grouped[v][p]}) == 1
        for v in order for p in prompts
        if all(p in grouped[w] for w in order) and len(grouped[order[0]][p]) == len(grouped[v][p]))
    for p in prompts:
        shas = ["-".join(sorted({x["sha256"][:16] for x in grouped[v][p]})) if p in grouped[v] else "n/a"
                for v in order]
        ms = [f"{med(grouped[v][p], 'prompt_ms'):,.2f}" if p in grouped[v] else "n/a" for v in order]
        dec = [f"{med(grouped[v][p], 'decode_tps'):,.2f}" if p in grouped[v] else "n/a" for v in order]
        tpr = [f"{med(grouped[v][p], 'mtp_tok_per_round'):.3f}" if p in grouped[v] else "n/a"
               for v in order]
        print(f"| p{p} | " + " | ".join(shas + ms + dec + tpr) + " |")
    print(f"completion sha256 across builds and repeats: "
          f"{'IDENTICAL' if identical else 'DIFFER'} "
          f"({len(prompts)} prompts x {max(len(grouped[v][p]) for v in order for p in prompts if p in grouped[v])} "
          "repeats)\n")


if __name__ == "__main__":
    print(f"# regenerated from {RAW}\n")
    def kind(d):
        if "items" in d:
            return "probe"
        if "rounds" in d and any("agg_prefill_tps" in r for r in d["rounds"]):
            return "conc"
        return "bench"

    for stem, variants in sorted(captures().items()):
        kinds = {kind(v) for v in variants.values()}
        assert len(kinds) == 1, f"mixed captures under stem {stem}"
        {"probe": probe_table, "conc": conc_table, "bench": bench_table}[kinds.pop()](stem, variants)
