# Unofficial macOS build tool for Easy Delivery Co.

**English** · [Русский](README.ru.md)

> **Note.** This project was developed with the assistance of OpenAI Codex.

A tool for building a native ARM64 version of Easy Delivery Co. with Metal support on Apple Silicon Macs. Tested with Steam build `24063168`.

> **You need your own licensed Windows copy of [Easy Delivery Co. on Steam](https://store.steampowered.com/app/3293010/Easy_Delivery_Co/).** This independent project does not claim affiliation with or endorsement by Sam C, Oro Interactive, Valve, or Unity.

The repository contains build tools, tests, and documentation. The scripts process game data and convert shaders locally. The game, its assets, the Unity runtime, Steamworks binaries, and a playable build are not included.

## Before you build

- A valid game license is required in **both save modes**. Local saves do not grant access rights. Do not use the tools to bypass DRM, license checks, or other access controls.
- Back up your saves before the first launch and each update. The tools are provided as is. Compatibility with future updates, save integrity, and Steam Cloud sync are not guaranteed.

## Setup

1. Download the builder ZIP (`easy-delivery-co-macos-builder-v*.zip`) under **Assets** in the [latest release](https://github.com/pastesolutions/easy-delivery-co-steam-macos/releases/latest) and extract it.
2. Copy the entire Windows game folder into the extracted folder alongside `build.sh`. The script looks for `EasyDeliveryCo.exe` and `EasyDeliveryCo_Data` to locate the game.
3. Install the Xcode Command Line Tools, Python 3.10 or later, and LZ4. The second command requires [Homebrew](https://brew.sh/).

```sh
xcode-select --install
brew install python lz4
```

## Build

Run the commands in Terminal from the folder containing `build.sh`. Choose one of the following methods.

### Build from scratch

Install [Unity Editor 6000.0.61f1](https://unity.com/releases/editor/whats-new/6000.0.61f1) through Unity Hub and activate your Unity license. Downloading Steamworks.NET requires Git and an internet connection. This method has not yet been tested end to end.

```sh
sh build.sh --runtime
sh build.sh
```

### Reuse an existing ARM64 build

Set `EDC_RUNTIME` to the path of a compatible Easy Delivery Co. app you previously built.

```sh
EDC_RUNTIME="../Easy Delivery Co (ARM64).app" sh build.sh
```

Both methods produce `dist/Easy Delivery Co (ARM64).app`.

## Save files

On the first build, enter `1` or `2` at the Russian-language prompt in Terminal. To skip the prompt, use the corresponding command below.

| Option | Save location | Command |
| --- | --- | --- |
| 1. Local | Separate profile in `~/Library/Application Support/SamC/EasyDeliveryCo Local` | `sh build.sh --saves local` |
| 2. Steam | Shared with the Windows version under `compatdata/3293010` | `sh build.sh --saves steam` |

On subsequent builds, press Enter to keep your previous choice. Switching modes does not transfer progress between profiles.

In Steam mode, the launcher checks that Steam is running and the active account has a license for Easy Delivery Co. on every launch. If either check fails, the Steam save folder is unavailable, or `steam_autocloud.vdf` identifies a different account, the launcher stops before reading any save slots. It never switches to local saves automatically. In local mode, the launcher skips these checks. The license requirement still applies.

If the Steam account marker is damaged, wait for Steam Cloud to sync and try again. If the marker is missing, the launcher compares the active account with the most recent backup. A mismatch blocks access to existing slots. If ownership is unknown, the launcher asks for confirmation.

## Launch

### From Finder or a non-Steam shortcut

Open the app in Finder, or select **Games → Add a Non-Steam Game to My Library** in Steam and choose the app. Leave the shortcut’s launch options blank.

**Steam Cloud sync is not guaranteed when you launch from a non-Steam shortcut.** If you play on multiple devices, choose Steam mode when building and launch the game from its original Steam library entry.

### From the original Steam library entry with NotProton

1. Keep the Windows version installed in the default Steam library on your Mac. Launch it once to create the save folder, quit the game, and wait for Steam Cloud to sync.
2. Run `sh build.sh --steam` and copy the entire line it prints.
3. In Steam, paste the line into **Easy Delivery Co. → Properties → General → Launch Options**.
4. Leave compatibility tool selection on automatic and click **Play**.

## Update or roll back

Quit the game, replace the Windows game folder in the project with an updated copy, and run `sh build.sh`.

To restore the previous app build, run `sh build.sh --rollback`. Your save files stay unchanged.

Run `sh build.sh --help` to see all available commands.

## Publishing and contributions

**Keep the generated app private.** It contains game files and third-party components. Do not upload builds, game files, extracted or converted assets, proprietary code, runtime binaries, keys, or links to unauthorized copies in commits, releases, issues, or pull requests.

Submit only code and documentation you have the right to share. Check `git diff --cached` before committing. For bug reports, include the build number and a short error excerpt. Remove personal paths, account IDs, and credentials. Do not attach saves or full logs.

## License

The [MIT License](https://opensource.org/license/mit) applies only to the original code and documentation of this project. It grants no rights to Easy Delivery Co., its assets, third-party software (including Unity and Steamworks), or trademarks. All rights to those materials remain with their respective owners.
