#!/usr/bin/env bash
# Pull each pinned model with Ollama and print the sha256 of the model file it stored.
#
#   scripts/pull_models.sh [--no-verify] [configs/systems/<name>.yaml ...]
#
# Without arguments it pulls the three benchmark systems. Ollama names each file after its
# sha256; the script hashes the file and checks that name (about a minute per 9B model), unless
# --no-verify is given. Copy the printed `model_file_sha256:` line into the config.
# Set OLLAMA or CURL to use another ollama or curl program.
set -euo pipefail

OLLAMA=${OLLAMA:-ollama}
CURL=${CURL:-curl}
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
part=$(mktemp)
trap 'rm -f "$log" "$part"' EXIT

# Ollama stops with "no Location header in response" on small files that Hugging Face serves
# without a redirect to its download servers, such as the LICENSE of SEA-LION. Known bug, seen in
# 0.40.22 to 0.40.26: https://github.com/ollama/ollama/issues/20912
# A pull skips files that are already in Ollama's store, so put the missing small ones there.
# Ollama does not hash the files it skips, so each one is checked here.
fetch_small_files() {
  local name=${1#hf.co/}
  local url="https://huggingface.co/v2/${name%:*}"
  local store="${OLLAMA_MODELS:-$HOME/.ollama/models}/blobs"
  local digests digest file actual
  digests=$("$CURL" -fsSL "$url/manifests/${name##*:}" |
    grep -Eo 'sha256:[0-9a-f]{64}' | sort -u) || return 1
  for digest in $digests; do
    file="$store/${digest/:/-}"
    if [ -e "$file" ]; then continue; fi
    # A file over 1 MB is left to Ollama; the next pull reports it if that fails too.
    "$CURL" -fsSL --max-filesize 1000000 -o "$part" "$url/blobs/$digest" || continue
    actual=$(sha256sum <"$part" | cut -d' ' -f1)
    if [ "sha256:$actual" != "$digest" ]; then
      echo "damaged download: expected $digest, got sha256:$actual" >&2
      return 1
    fi
    install -m 644 "$part" "$file" || return 1
    echo "  fetched ${digest:7:12} directly"
  done
}

pull() {
  "$OLLAMA" pull "$1" >"$log" 2>&1
}

for config in "${configs[@]}"; do
  model=$(sed -n 's/^model:[[:space:]]*\([^[:space:]#]*\).*/\1/p' "$config")
  if [ -z "$model" ]; then
    echo "no model in $config" >&2
    exit 1
  fi
  echo "$config"
  echo "  pulling $model"
  if ! pull "$model"; then
    if [[ $model != hf.co/* ]] || ! grep -q "no Location header" "$log" ||
      ! fetch_small_files "$model" || ! pull "$model"; then
      echo "ollama pull $model failed:" >&2
      tail -n 5 "$log" >&2
      exit 1
    fi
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
