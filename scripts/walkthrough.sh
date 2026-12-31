#!/bin/sh
# Run one check, as NAME or NAME:ARGUMENT. Print its log only when it fails.
name=${1%%:*}
arg=${1#"$name"}
arg=${arg#:}
python=python3
# The monitor must work with the Python that macOS ships.
if [ "$name" = monitor ]; then python=/usr/bin/python3; fi
log=$(mktemp) || exit 1
trap 'rm -f "$log"' EXIT
if "$python" -B "scripts/check-$name.py" ${arg:+"$arg"} >"$log" 2>&1; then
  echo "ok $1"
else
  echo "FAILED $1"
  cat "$log"
  exit 1
fi
