#!/bin/sh
# No game, Python or Steam installation required.
set -eu
project=$(CDPATH='' cd -P -- "$(dirname -- "$0")/.." && pwd)
work=$(mktemp -d)
work=$(cd "$work" && pwd -P)
trap 'rm -rf "$work"' EXIT
repo="$work/My project"
mkdir "$repo"
cp "$project/build.sh" "$repo/"
unset EDC_GAME

mock_game() {
    mkdir -p "$1/EasyDeliveryCo_Data/Managed"
    touch "$1/EasyDeliveryCo.exe" "$1/EasyDeliveryCo_Data/data.unity3d" \
        "$1/EasyDeliveryCo_Data/Managed/Assembly-CSharp.dll"
}
expect_error() {
    if sh "$repo/build.sh" --find >/dev/null 2>&1; then
        echo 'Expected discovery to fail' >&2
        exit 1
    fi
}

mock_game "$work/outside"
mock_game "$repo/dist/ignored"
mock_game "$repo/ignored.app"
ln -s "$work/outside" "$repo/link"
expect_error
one="$repo/Игры/Windows version [1]"
mock_game "$one"
[ "$(sh "$repo/build.sh" --find)" = "$one" ]
mock_game "$repo/second"
expect_error
[ "$(EDC_GAME=second sh "$repo/build.sh" --find)" = "$repo/second" ]
EDC_GAME=link expect_error
rm "$repo/second/EasyDeliveryCo_Data/data.unity3d"
EDC_GAME=second expect_error
echo 'Discovery tests passed'
