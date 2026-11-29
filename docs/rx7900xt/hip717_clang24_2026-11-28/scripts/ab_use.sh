#!/bin/bash
# A/B switch for the nib server binary.  Swaps $DEPLOY/bin/nib between the zero-spill build
# (nib.fixed) and the pre-fix build (nib.pre-fix).  The change only takes effect after the service
# is restarted:  sudo systemctl restart "$SERVICE"
#
#   DEPLOY=<deployment root, the directory that holds bin/nib> SERVICE=<nib systemd unit> \
#   ./ab_use.sh fixed|pre-fix|status
set -euo pipefail

DEPLOY=${DEPLOY:?set DEPLOY to the deployment root (the directory holding bin/nib)}
SERVICE=${SERVICE:?set SERVICE to the systemd unit that runs the nib server}
which_variant=${1:?usage: ab_use.sh fixed|pre-fix|status}
BIN=$DEPLOY/bin/nib

case "$which_variant" in
  fixed)   src=$DEPLOY/bin/nib.fixed ;;
  pre-fix) src=$DEPLOY/bin/nib.pre-fix ;;
  status)
    md5sum "$BIN" "$DEPLOY"/bin/nib.fixed "$DEPLOY"/bin/nib.pre-fix
    exit 0 ;;
  *) echo "usage: ab_use.sh fixed|pre-fix|status"; exit 1 ;;
esac

if cmp -s "$src" "$BIN"; then
  echo "already running the $which_variant build; no restart needed"
  exit 0
fi

cmp -s "$BIN" "$DEPLOY"/bin/nib.fixed && cp "$BIN" "$DEPLOY"/bin/nib.keep-fixed
cmp -s "$BIN" "$DEPLOY"/bin/nib.pre-fix && cp "$BIN" "$DEPLOY"/bin/nib.keep-pre-fix
install -m 0775 "$src" "$BIN"
echo "installed: $which_variant  (restart $SERVICE to pick it up)"
md5sum "$BIN"
