#!/bin/sh
# POSIX sh entry point. Work relative to the script, not the caller's directory.
set -eu
project=$(CDPATH='' cd -P -- "$(dirname -- "$0")" && pwd)
cd "$project"

fail() {
    printf '%s\n' "$*" >&2
    exit 1
}

mode=build
saves=''
case "${1:-}" in
    --help|-h)
        cat <<'HELP'
sh build.sh [--saves local|steam]
sh build.sh [--runtime | --check | --test | --verify | --rollback | --steam | --find]
  --saves local    Отдельный профиль на Mac
  --saves steam    Общая папка сохранений Steam
  без параметров   Собрать или обновить приложение в dist/
  --runtime        Подготовить Unity Player и Steamworks.NET для первой сборки
  --find           Найти Windows-версию внутри проекта
  --check          Проверить зависимости и формат данных
  --test           Собрать во временной папке без установки
  --verify         Проверить подпись, архитектуру и ресурсы сборки
  --rollback       Поменять местами текущую и предыдущую сборки
  --steam          Показать параметр запуска Steam
EDC_UNITY задаёт путь к Unity.app версии 6000.0.61f1.
EDC_GAME задаёт папку с EasyDeliveryCo.exe внутри проекта.
EDC_RUNTIME задаёт путь к совместимому приложению .app для Mac.
HELP
        exit 0 ;;
    --runtime|--find|--check|--test|--verify|--rollback|--steam) mode=${1#--}; shift ;;
    --saves|'') ;;
    *) fail 'Неизвестный параметр. Попробуйте sh build.sh --help' ;;
esac
if [ "${1:-}" = --saves ]; then
    case "${2:-}" in
        local|steam) saves=$2; shift 2 ;;
        *) fail 'Укажите --saves local или --saves steam.' ;;
    esac
fi
[ "$#" -eq 0 ] || fail 'Проверьте параметры. См. sh build.sh --help'
if [ -n "$saves" ] && [ "$mode" != build ] && [ "$mode" != test ]; then
    fail '--saves применяется только при сборке или с --test.'
fi

# All paths stay quoted. Positional parameters are local to each recursive call.
game=''
scan_game() {
    if [ -f "$1/EasyDeliveryCo.exe" ] && [ -d "$1/EasyDeliveryCo_Data" ]; then
        if [ -n "$game" ]; then
            fail "Найдены две копии игры, $game и $1. Выберите папку через EDC_GAME."
        fi
        game=$1
        return
    fi
    for child in "$1"/*; do
        [ -d "$child" ] && [ ! -L "$child" ] || continue
        case "$child" in
            "$project/dist"|"$project/tools"|"$project/tests"|"$project/runtime"|*.app|*/EasyDeliveryCo_Data) continue ;;
        esac
        scan_game "$child"
    done
}

case "$mode" in
    find|check|test|build)
        if [ -n "${EDC_GAME:-}" ]; then
            game=$(CDPATH='' cd -P -- "$EDC_GAME" && pwd) || fail 'Проверьте путь EDC_GAME.'
            case "$game/" in "$project/"*) ;; *) fail 'Поместите игру внутрь папки проекта.' ;; esac
        else
            scan_game "$project"
        fi
        [ -n "$game" ] || fail 'Игра не найдена. Скопируйте папку с EasyDeliveryCo.exe и EasyDeliveryCo_Data рядом с build.sh.'
        for file in EasyDeliveryCo.exe EasyDeliveryCo_Data/data.unity3d EasyDeliveryCo_Data/Managed/Assembly-CSharp.dll; do
            [ -f "$game/$file" ] && [ ! -L "$game/$file" ] || fail "Неполная копия игры. Проверьте $game/$file"
        done
        [ ! -L "$game/EasyDeliveryCo_Data" ] || fail 'Нужна обычная папка EasyDeliveryCo_Data.'
        if [ "$mode" = find ]; then printf '%s\n' "$game"; exit 0; fi
        printf 'Windows-версия найдена в %s\n' "$game"
        ;;
esac

if [ "$mode" = steam ]; then
    exe="$project/dist/Easy Delivery Co (ARM64).app/Contents/MacOS/EasyDeliveryCo"
    [ -x "$exe" ] || fail 'Сначала выполните sh build.sh'
    case "$exe" in
        *'"'*|*'$'*|*'\'*|*'`'*|*'%'*) fail 'Переместите проект в путь без специальных символов.' ;;
    esac
    printf '"%s" --edc-steam %%command%%\n' "$exe"
    exit 0
fi

[ "$(uname -s)" = Darwin ] && [ "$(uname -m)" = arm64 ] ||
    fail 'Нужен Mac с Apple Silicon и Терминал в режиме arm64.'
PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"
export PATH
python=''
for interpreter in python3 /opt/homebrew/bin/python3 /usr/local/bin/python3; do
    if "$interpreter" -I -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
        python=$interpreter
        break
    fi
done
[ -n "$python" ] || fail 'Требуется Python 3.10 или новее. Выполните brew install python'
if [ "$mode" = runtime ]; then
    exec "$python" -E -s -B -u tools/runtime.py
fi
case "$mode" in
    build|test|check)
        xcrun --find clang++ >/dev/null 2>&1 || fail 'Установите инструменты Apple командой xcode-select --install'
        if [ -z "${EDC_RUNTIME:-}" ]; then
            for bundle in "$project"/runtime/*.app; do
                [ -d "$bundle" ] || continue
                [ -z "${EDC_RUNTIME:-}" ] || fail 'В runtime несколько приложений. Укажите EDC_RUNTIME.'
                EDC_RUNTIME=$bundle
            done
        fi
        if [ -z "${EDC_RUNTIME:-}" ] && [ -d "$project/dist/Easy Delivery Co (ARM64).app" ]; then
            EDC_RUNTIME="$project/dist/Easy Delivery Co (ARM64).app"
        fi
        [ -n "${EDC_RUNTIME:-}" ] || fail 'Сначала выполните sh build.sh --runtime или укажите EDC_RUNTIME. См. README.md.'
        [ -d "$EDC_RUNTIME/Contents" ] || fail 'Проверьте путь EDC_RUNTIME к приложению .app.'
        export EDC_RUNTIME
        ;;
esac
if [ -z "${EDC_LZ4:-}" ] && command -v brew >/dev/null 2>&1; then
    prefix=$(brew --prefix lz4 2>/dev/null || true)
    if [ -n "$prefix" ]; then EDC_LZ4="$prefix/lib/liblz4.dylib"; fi
fi
: "${EDC_LZ4:=/opt/homebrew/opt/lz4/lib/liblz4.dylib}"
[ -f "$EDC_LZ4" ] || fail 'Не найдена liblz4.dylib. Выполните brew install lz4 или задайте EDC_LZ4.'
export EDC_LZ4
exec "$python" -E -s -B -u tools/update.py "$mode" "$game" "$saves"
