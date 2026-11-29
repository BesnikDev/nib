#!/usr/bin/env bash
# Engine-level ladder A/B for the RelBias unroll cap: `nib bench` run against the pre-fix and
# the fixed nib binary, interleaved, with the deployment flags.  Needs the GPU to itself; each
# invocation loads the model (~60 s), so two passes are a ~15 minute run.
#
#   BIN_PREFIX=<pre-fix nib> BIN_FIXED=<fixed nib> MODEL=<model.gguf> \
#   [MTP=<mtp.safetensors>] [WITH_MTP=1] ./engine_ladder.sh [depths] [reps] [pp] [tg]
#
# WITH_MTP=1 prints the MTP decode table (tg / avg_acc / avg_m / draft+verify ms) instead of the
# pp/tg table: `nib bench` with a drafter takes the MTP path and does not report pp.
set -uo pipefail
: "${BIN_PREFIX:?set BIN_PREFIX to the pre-fix nib binary}"
: "${BIN_FIXED:?set BIN_FIXED to the spilling nib binary}"
: "${MODEL:?set MODEL to the .gguf model path}"

DEPTHS=${1:-0,4096,16384,65536,114688}
REPS=${2:-2}
PP=${3:-512}
TG=${4:-128}
CTX=${CTX:-132768}
KV=${KV:-q4_1}
PAGES=${PAGES:-224}
GPU=${GPU:-0}

MTPFLAG=()
if [ -n "${MTP:-}" ] && [ "${WITH_MTP:-0}" = "1" ]; then MTPFLAG=(--mtp "$MTP"); fi

for pass in 1 2; do
  for pair in "prefix:$BIN_PREFIX" "fixed:$BIN_FIXED"; do
    who=${pair%%:*}; bin=${pair#*:}
    echo "=== pass $pass  variant=$who  md5=$(md5sum "$bin" | cut -d" " -f1)"
    echo "\$ nib bench -m \$MODEL --kv-type $KV --sparse-pages $PAGES -c $CTX -p $PP -n $TG -r $REPS -d $DEPTHS ${MTPFLAG[*]+--mtp \$MTP}"
    HIP_VISIBLE_DEVICES=$GPU "$bin" bench -m "$MODEL" "${MTPFLAG[@]}" \
        --kv-type "$KV" --sparse-pages "$PAGES" -c "$CTX" -p "$PP" -n "$TG" -r "$REPS" -d "$DEPTHS" \
        2>&1 | grep -E "GPU: AMD|^\|"
    sleep 15
  done
done
