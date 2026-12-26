#!/usr/bin/env bash
# Locks a folder before it is kept as a GitHub artifact, and unlocks it again.
#
#   scripts/private_artifact.sh lock DIR     DIR/... becomes DIR.locked/archive.enc, or a plain copy without ARCHIVE_KEY
#   scripts/private_artifact.sh unlock DIR   DIR/archive.enc is unpacked in DIR; a plain folder is left as it is
#
# Anyone signed in to GitHub can download a public repository's artifacts, and
# these hold every edition with its tips. A wrong or missing key stops the run:
# going on would publish a site without its earlier weeks.
set -euo pipefail

action=$1
dir=$2

if [ "$action" = lock ]; then
  rm -rf "$dir.locked"
  mkdir -p "$dir.locked"
  if [ -z "${ARCHIVE_KEY:-}" ]; then
    echo "::warning title=Archive not encrypted::Set the secret ARCHIVE_KEY: anyone signed in to GitHub can download $(basename "$dir")."
    cp -r "$dir/." "$dir.locked/"
  else
    tar -czf - -C "$dir" . | openssl enc -aes-256-cbc -pbkdf2 -iter 600000 -salt -pass env:ARCHIVE_KEY -out "$dir.locked/archive.enc"
  fi
elif [ "$action" = unlock ]; then
  if [ -f "$dir/archive.enc" ]; then
    if [ -z "${ARCHIVE_KEY:-}" ]; then
      echo "::error::$dir is encrypted and the secret ARCHIVE_KEY is not set."
      exit 1
    fi
    plain=$(mktemp)
    if ! openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -pass env:ARCHIVE_KEY -in "$dir/archive.enc" -out "$plain" || ! tar -xzf "$plain" -C "$dir"; then
      rm -f "$plain"
      echo "::error::$dir could not be decrypted: ARCHIVE_KEY is not the key it was encrypted with."
      exit 1
    fi
    rm -f "$plain" "$dir/archive.enc"
  fi
else
  echo "usage: $0 lock|unlock DIR" >&2
  exit 2
fi
