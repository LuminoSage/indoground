#!/usr/bin/env bash
# Pull each pinned model with Ollama and print the sha256 of the model file it stored.
#
#   scripts/pull_models.sh [--no-verify] [configs/systems/<name>.yaml ...]
#
# Without arguments it pulls the three benchmark systems. Ollama names each file after its
# sha256; the script hashes the file and checks that name (about a minute per 9B model), unless
# --no-verify is given. Copy the printed `model_file_sha256:` line into the config.
# Set OLLAMA to use another ollama program.
set -euo pipefail

OLLAMA=${OLLAMA:-ollama}
verify=1
configs=()
for arg in "$@"; do
  case "$arg" in
    --no-verify) verify=0 ;;
    -*) echo "unknown option: $arg" >&2; exit 2 ;;
    *) configs+=("$arg") ;;
  esac
done
if [ ${#configs[@]} -eq 0 ]; then
  root=$(cd "$(dirname "$0")/.." && pwd)
  for name in sahabat9b_q8 gemma2_9b_q8 sealion3_9b_q8; do
    configs+=("$root/configs/systems/$name.yaml")
  done
fi

log=$(mktemp)
trap 'rm -f "$log"' EXIT

for config in "${configs[@]}"; do
  model=$(sed -n 's/^model:[[:space:]]*\([^[:space:]#]*\).*/\1/p' "$config")
  if [ -z "$model" ]; then
    echo "no model in $config" >&2
    exit 1
  fi
  echo "$config"
  echo "  pulling $model"
  if ! "$OLLAMA" pull "$model" >"$log" 2>&1; then
    echo "ollama pull $model failed:" >&2
    tail -n 5 "$log" >&2
    exit 1
  fi

  modelfile=$("$OLLAMA" show --modelfile "$model" | tr -d '\r')
  file=$(sed -n 's/^FROM[[:space:]]*\(.*sha256-[0-9a-f]\{64\}\)[[:space:]]*$/\1/p' <<<"$modelfile" | sed -n 1p)
  digest=${file##*sha256-}
  if [ ${#digest} -ne 64 ]; then
    echo "ollama does not say which file it uses for $model" >&2
    exit 1
  fi
  if [ "$verify" -eq 1 ]; then
    # Read from stdin: sha256sum changes its output format for paths with a backslash.
    actual=$(sha256sum <"$file" | cut -d' ' -f1)
    if [ "$actual" != "$digest" ]; then
      echo "damaged model file for $model: expected sha256 $digest, got $actual" >&2
      exit 1
    fi
    echo "  file hash verified"
  fi

  pinned=$(grep -Eo '[0-9a-f]{64}' "$config" | sort -u || true)
  if [ -z "$pinned" ]; then
    echo "  no sha256 in the config to compare with"
  elif grep -qx "$digest" <<<"$pinned"; then
    echo "  matches the sha256 in the config"
  else
    echo "$model has sha256 $digest, which is not the one in $config" >&2
    exit 1
  fi
  echo "  model_file_sha256: $digest"
done
