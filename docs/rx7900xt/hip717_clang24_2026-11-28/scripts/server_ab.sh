#!/usr/bin/env bash
# Server-level A/B for the RelBias unroll cap: start the server with the deployment flags on one
# binary, run srv_bench.py (prefill ladder + decode) against it, shut it down.  Run once per
# variant; the only difference between the two runs is BIN.
#
#   BIN=<nib binary> MODEL=<model.gguf> MTP=<mtp.safetensors> MMPROJ=<mmproj.gguf> \
#   TAG=prefix|fixed [OUT_DIR=<raw dir>] [PORT=8080] ./server_ab.sh
#
# Each variant costs one model load (~65 s) plus the ladder; the ladder prompts are built with a
# fresh random head per round, so the prefix cache cannot inflate the numbers.
set -uo pipefail
: "${BIN:?set BIN to the nib binary to serve}"
: "${MODEL:?set MODEL to the .gguf model path}"
: "${MTP:?set MTP to the mtp .safetensors path}"
: "${MMPROJ:?set MMPROJ to the mmproj .gguf path}"
: "${TAG:?set TAG to a label for the output json (prefix|fixed)}"

HERE=$(cd "$(dirname "$0")" && pwd)
OUT_DIR=${OUT_DIR:-"$HERE/../raw"}
PORT=${PORT:-8081}
CTX=${CTX:-132768}
SLOTS=${SLOTS:-2}
KV=${KV:-q4_1}
PAGES=${PAGES:-224}
GPU=${GPU:-0}
SIZES=${SIZES:-1024,4096,8192,16384,32768,49152}
ROUNDS=${ROUNDS:-3}
OUT_STEM=${OUT_STEM:-ladder}
URL="http://127.0.0.1:$PORT"

mkdir -p "$OUT_DIR"
# Refuse to bench somebody else's server: the deployment already listens on 8081, and a probe
# aimed at whatever answers there is worthless (it happened once).
if curl -sf "$URL/health" > /dev/null 2>&1; then
    echo "port $PORT is already serving; pick a free PORT=" ; exit 1
fi
echo "== serving $(md5sum "$BIN" | cut -d" " -f1) on :$PORT (ctx=$CTX slots=$SLOTS kv=$KV pages=$PAGES)"
HIP_VISIBLE_DEVICES=$GPU "$BIN" serve -m "$MODEL" --mtp "$MTP" --mmproj "$MMPROJ" \
    --slots "$SLOTS" -c "$CTX" --kv-type "$KV" --sparse-pages "$PAGES" \
    --host 127.0.0.1 --port "$PORT" > "$OUT_DIR/server_$TAG.log" 2>&1 &
srv=$!
trap 'kill $srv 2>/dev/null; wait $srv 2>/dev/null' EXIT

for _ in $(seq 1 90); do
    if curl -sf "$URL/health" > /dev/null 2>&1; then break; fi
    sleep 2
done
curl -sf "$URL/health" > /dev/null || { echo "server did not come up; see $OUT_DIR/server_$TAG.log"; exit 1; }
echo "== up after model load; serving:"; curl -sf "$URL/health"; echo
curl -sf "$URL/health" | grep -q '"gpu_name"' || { echo "health has no gpu_name: not a nib server on :$PORT"; exit 1; }

python3 "$HERE/srv_bench.py" "$URL" --sizes "$SIZES" --rounds "$ROUNDS" --json "$OUT_DIR/${OUT_STEM}_$TAG.json"
