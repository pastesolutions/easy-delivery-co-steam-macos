#!/bin/sh
# Run against temporary profiles and synthetic fixtures without launching the game.
set -eu
project=$(CDPATH='' cd -P -- "$(dirname -- "$0")/.." && pwd)
cd "$project"
work=$(mktemp -d)
work=$(cd "$work" && pwd -P)
trap 'rm -rf "$work"' EXIT
export TMPDIR="$work"
if [ -z "${EDC_LZ4:-}" ] && command -v brew >/dev/null 2>&1; then
    prefix=$(brew --prefix lz4 2>/dev/null || true)
    if [ -n "$prefix" ]; then export EDC_LZ4="$prefix/lib/liblz4.dylib"; fi
fi
sh tests/discovery.sh
sh tests/launcher.sh
python3 -B -m unittest discover -s tests
for mode in 0 1; do
    clang++ -fsyntax-only -std=c++17 -arch arm64 -mmacosx-version-min=11 -fobjc-arc \
        -Wall -Wextra -Wpedantic -Wconversion -DEDC_LOCAL_SAVES="$mode" tools/main.cpp tools/pad.mm
done
for test in saves steam_access; do
    clang++ -std=c++17 -Wall -Wextra -fsanitize=address,undefined -fno-sanitize-recover=all \
        "tests/$test.cpp" -o "$work/$test"
    "$work/$test"
done
