"""Generate a stock macOS Mono player using a private, disposable Unity project."""
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
VERSION = '6000.0.61f1'
PACKAGE = 'com.rlabrecque.steamworks.net'
PACKAGE_URL = 'https://github.com/rlabrecque/Steamworks.NET.git?path=/' + PACKAGE + '#2025.162.1'
LIB = 'PlugIns/steam_api.bundle/Contents/MacOS/libsteam_api.dylib'


def validate(contents):
    for name in ('Frameworks/UnityPlayer.dylib', 'Frameworks/libmonobdwgc-2.0.dylib',
                 'Frameworks/libMonoPosixHelper.dylib', 'Frameworks/libmono-native.dylib', LIB):
        subprocess.run(['lipo', contents / name, '-verify_arch', 'arm64'], check=True)
    for name in ('MonoBleedingEdge', 'Resources/MainMenu.nib',
                 'Resources/Data/Managed/com.rlabrecque.steamworks.net.dll',
                 'Resources/Data/Managed/UnityEngine.CoreModule.dll',
                 'Resources/Data/Managed/UnityEngine.InputModule.dll',
                 'Resources/Data/Managed/UnityEngine.PhysicsModule.dll',
                 'Resources/Data/Resources/unity default resources',
                 'Resources/Data/Resources/unity_builtin_extra'):
        if not (contents / name).exists():
            raise ValueError(f'В компонентах Unity для Mac отсутствует {name}')
    with (contents / 'Resources/Data/globalgamemanagers').open('rb') as f:
        f.seek(48)
        if f.read(12) != VERSION.encode() + b'\0':
            raise ValueError('Требуется Unity Player ' + VERSION)


def configure(project):
    manifest = project / 'Packages/manifest.json'
    packages = json.loads(manifest.read_text())
    packages['dependencies'][PACKAGE] = PACKAGE_URL
    manifest.write_text(json.dumps(packages, indent=2) + '\n')
    editor = project / 'Assets/Editor'
    editor.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / 'tools/BuildRuntime.cs', editor / 'BuildRuntime.cs')
    # Keep a reference to the package in the player, without starting Steam.
    (project / 'Assets/SteamReference.cs').write_text(
        'public static class SteamReference {\n'
        '    public static System.Type Api => typeof(Steamworks.SteamAPI);\n'
        '}\n')


def generate():
    folder = ROOT / 'runtime'
    if folder.is_symlink():
        raise ValueError('runtime/ должна быть обычной папкой.')
    output = folder / 'EDCRuntime.app'
    if output.is_symlink():
        raise ValueError('EDCRuntime.app не должна быть ссылкой.')
    if output.exists():
        validate(output / 'Contents')
        print('Компоненты уже готовы.', output)
        return
    default = f'/Applications/Unity/Hub/Editor/{VERSION}/Unity.app'
    editor = Path(os.environ.get('EDC_UNITY', default)).expanduser().resolve()
    if editor.suffix == '.app':
        editor = editor / 'Contents/MacOS/Unity'
    if not editor.is_file() or not os.access(editor, os.X_OK):
        raise FileNotFoundError(f'Установите Unity Editor {VERSION} или укажите EDC_UNITY. Искомый файл — {editor}')
    if not shutil.which('git'):
        raise RuntimeError('Для установки Steamworks.NET требуется Git.')
    folder.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.unity-', dir=folder) as temp:
        work = Path(temp)
        project = work / 'RuntimeProject'
        candidate = work / output.name
        command = [editor, '-batchmode', '-quit']
        log = folder / 'create.log'
        print('Создаю временный проект Unity.')
        subprocess.run(command + ['-createProject', project, '-logFile', log], check=True)
        configure(project)
        log = folder / 'build.log'
        print('Собираю Unity Player для macOS с Mono и Steamworks.NET 2025.162.1.')
        subprocess.run(command + ['-projectPath', project, '-buildTarget', 'StandaloneOSX',
                                  '-executeMethod', 'BuildRuntime.Build', '-logFile', log],
                       env=dict(os.environ, EDC_UNITY_OUTPUT=str(candidate)), check=True)
        validate(candidate / 'Contents')
        candidate.rename(output)
    print('Компоненты готовы.', output)


if __name__ == '__main__':
    try:
        with Path(__file__).open('rb') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            generate()
    except Exception as exc:
        print(f'Подготовка остановлена. {exc}', file=sys.stderr)
        sys.exit(1)
