#!/bin/sh
# Exercise the real launcher without loading Unity, contacting Steam, or opening user saves.
set -eu
project=$(CDPATH='' cd -P -- "$(dirname -- "$0")/.." && pwd)
work=$(mktemp -d)
work=$(cd "$work" && pwd -P)
trap 'rm -rf "$work"' EXIT
export HOME="$work/home"
unset STEAM_DYLD_INSERT_LIBRARIES SteamAppId SteamGameId
mkdir -p "$HOME" "$work/Resources/Data" "$work/MacOS"
printf 'SamC\nEasyDeliveryCo Local' > "$work/Resources/Data/app.info"
cat > "$work/player.cpp" <<'CPP'
#include <cassert>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>
void installPad() {}
int PlayerMain(int argc, const char** argv) {
    namespace fs=std::filesystem;
    const auto support=fs::path(getenv("HOME"))/"Library/Application Support";
    assert(fs::is_directory(support/"SamC/EasyDeliveryCo Local"));
    assert(!fs::exists(support/"SamC/EasyDeliveryCo") && !fs::exists(support/"Steam"));
    std::ofstream(support/"SamC/EasyDeliveryCo Local/EasyDeliveryCoSaveData.txt")<<"test";
    assert(std::string(getenv("SteamAppId"))=="3293010");
    assert(std::string(getenv("SteamGameId"))==getenv("EXPECTED_GAME_ID"));
    const std::vector<std::string> args(argv+1,argv+argc);
    std::vector<std::string> expected;
    if(getenv("DIRECT_ARGUMENT"))expected.push_back("-direct");
    if(!getenv("HAS_PREFS"))
        expected.insert(expected.end(),{"-screen-fullscreen","0","-screen-width","1152","-screen-height","720"});
    expected.insert(expected.end(),{"-force-metal","--burst-disable-compilation"});
    assert(args==expected && argv[argc]==nullptr);
    return 0;
}
CPP
exe="$work/MacOS/EDCTest"
clang++ -std=c++17 -DEDC_LOCAL_SAVES=1 "$project/tools/main.cpp" "$work/player.cpp" -framework CoreFoundation -o "$exe"
export EXPECTED_GAME_ID=3293010
DIRECT_ARGUMENT=1 "$exe" -direct
test -f "$HOME/Library/Application Support/SamC/EasyDeliveryCo Local Backups/"*/EasyDeliveryCoSaveData.txt
mkdir -p "$HOME/Library/Preferences"
touch "$HOME/Library/Preferences/local.SamC.EasyDeliveryCo.local.plist"
export HAS_PREFS=1
SteamGameId=777 STEAM_DYLD_INSERT_LIBRARIES='' "$exe" --edc-steam original.exe 'extra argument'
SteamGameId=777 EXPECTED_GAME_ID=777 STEAM_DYLD_INSERT_LIBRARIES='' "$exe"
echo 'Local launcher arguments, Steam library/shortcut IDs, isolated profile and exit backup OK'
