"""Build a project-local Windows copy without writing to Steam or the source."""
import ctypes
import fcntl
import hashlib
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
from build import app, build, root, runtime
from runtime import validate
from verify import verify
from save_mode import BUNDLE, MODES, LABEL, previous_mode, choose

BACKUP = app.parent / 'Previous-ARM64.app'
KNOWN_DATA = '66bff27c8c19761d51cc6345af058a1859db953598b3ecf8a6547ed4fa00b2fe'
ABI={
    'Unity.InputSystem.dll': 'f05c488860bff7ccce26e498f3a8cc517564449ab5b11d61430d7d186f791781',
    'com.rlabrecque.steamworks.net.dll': '6d1119adbb2460618986ef6ded0f7098c85e1a559df647b91b000201cb6369e6',
}


def installed(path):
    if path.is_symlink():
        raise ValueError(f'Вместо приложения найдена ссылка {path}')
    info=plistlib.loads((path/'Contents/Info.plist').read_bytes())
    version=info['CFBundleVersion'].split('.')[0]
    if info['CFBundleIdentifier'] not in BUNDLE.values() or not version.isdecimal():
        raise ValueError(f'Неизвестная сборка {path}')
    return version


def compatible(source):
    validate(runtime)
    with (source/'data.unity3d').open('rb') as f:
        if not f.read(64).startswith(b'UnityFS\0\0\0\0\x085.x.x\x006000.0.58f2\0'):
            raise ValueError('Версия Unity или формат архива Windows изменились.')
    for module,expected in ABI.items():
        if hashlib.sha256((source/'Managed'/module).read_bytes()).hexdigest()!=expected:
            raise ValueError(f'Требуется проверка совместимости {module}')
    plugins={str(p.relative_to(source/'Plugins')) for p in (source/'Plugins').rglob('*') if p.is_file() and not p.name.startswith('.')}
    if plugins!={'Steamworks.NET.txt','x86_64/steam_api64.dll','x86_64/lib_burst_generated.dll'}:
        raise ValueError('Изменился состав нативных плагинов Windows.')
    if (source/'app.info').read_text().splitlines()!=['SamC','EasyDeliveryCo']:
        raise ValueError('Изменился путь сохранений Unity.')
    cfg=(source/'boot.config').read_text().splitlines()
    if 'gfx-enable-gfx-jobs=1' not in cfg or 'gfx-threading-mode=6' not in cfg:
        raise ValueError('Изменились параметры графики Unity.')


def fingerprint(source):
    h=hashlib.sha256()
    for p in sorted(source.rglob('*')):
        if p.is_symlink():
            raise ValueError(f'Неожиданная ссылка {p}')
        if p.name == ".DS_Store" or p.name.startswith("._"):
            continue
        if p.is_file():
            h.update(str(p.relative_to(source)).encode()+b'\0')
            with p.open('rb') as f:
                for block in iter(lambda:f.read(1024*1024),b''):
                    h.update(block)
    return h.digest()


def require_closed():
    result=subprocess.run(['/usr/bin/pgrep','-x','EasyDeliveryCo'],stdout=subprocess.DEVNULL)
    if result.returncode==0:
        raise RuntimeError('Сначала закройте Easy Delivery Co.')
    if result.returncode!=1:
        raise RuntimeError('Не удалось проверить, закрыта ли игра.')


def swap(left,right):
    # macOS RENAME_SWAP. No delete or non-atomic fallback on unsupported volumes.
    rename=ctypes.CDLL(None,use_errno=True).renamex_np
    rename.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.c_uint]
    rename.restype=ctypes.c_int
    if rename(os.fsencode(left),os.fsencode(right),2):
        code=ctypes.get_errno()
        raise OSError(code,os.strerror(code))


def install(candidate,live,backup):
    backup.parent.mkdir(exist_ok=True)
    archive=None
    if backup.exists() or backup.is_symlink():
        old=installed(backup)
        archive=Path(tempfile.mkdtemp(prefix=f'ARM64-{old}-',dir=backup.parent))
        backup.rename(archive/live.name)
    # Stage outside the temporary directory before the swap, so even an
    # interrupted cleanup cannot delete the user's previous app.
    try:
        candidate.rename(backup)
        try:
            swap(live,backup)
        except OSError:
            backup.rename(candidate)
            raise
    except OSError:
        if archive is not None:
            (archive/live.name).rename(backup)
            archive.rmdir()
        raise


def inputs(source, save_mode):
    """Include the game, launcher, converters and native dependencies in the cache key."""
    data_hash = fingerprint(source)
    key = hashlib.sha256(data_hash + save_mode.encode())
    key.update(hashlib.sha256((source.parent / 'EasyDeliveryCo.exe').read_bytes()).digest())
    for path in sorted((root / 'tools').iterdir()):
        if path.suffix in {'.py', '.cpp', '.m', '.mm', '.hpp'}:
            key.update(hashlib.sha256(path.read_bytes()).digest())
    for name in ('Frameworks', 'MonoBleedingEdge', 'PlugIns/steam_api.bundle',
                 'Resources/Data/Resources', 'Resources/Data/Managed', 'Resources/MainMenu.nib'):
        path = runtime / name
        key.update(fingerprint(path) if path.is_dir() else hashlib.sha256(path.read_bytes()).digest())
    return data_hash.hex(), key.hexdigest()


def process(mode, game, requested=""):
    if app.parent.is_symlink():
        raise ValueError('dist не должна быть символической ссылкой.')
    if mode in ('rollback', 'verify'):
        if not app.is_dir():
            raise ValueError('Приложение отсутствует в dist/. Сначала выполните sh build.sh')
        installed(app)
        if mode == 'verify':
            verify(app)
            return
        if not BACKUP.is_dir():
            raise ValueError('Нет предыдущей сборки в dist/.')
        installed(BACKUP)
        verify(BACKUP)
        require_closed()
        swap(app, BACKUP)
        print('Предыдущая сборка восстановлена. Сохранения не изменены.')
        return

    if mode not in ('check', 'test', 'build') or not game:
        raise ValueError('Выполните sh build.sh --help')
    source = Path(game) / 'EasyDeliveryCo_Data'
    if not source.resolve().is_relative_to(root) or source.is_symlink():
        raise ValueError('Ожидается копия игры внутри проекта.')
    print('Unity Player для Mac найден в', runtime.parent)
    compatible(source)
    selected = choose(requested or None, previous_mode(app), interactive=mode=='build')
    if mode != 'check':
        print('Сохранения —', LABEL[selected])
    data_hash, key = inputs(source, selected)
    known = data_hash == KNOWN_DATA
    print('Проверенная версия Steam 24063168.' if known else
          'Данные отличаются от сборки 24063168. Совместимость с обновлением не гарантирована.')
    if mode == 'check':
        print('Предварительная проверка пройдена.')
        return

    exists = app.exists() or app.is_symlink()
    if exists:
        installed(app)
        info = plistlib.loads((app / 'Contents/Info.plist').read_bytes())
        if mode == 'build' and info.get('EDCBuildKey') == key:
            verify(app)
            print('Сборка актуальна.', app)
            return
        if mode == 'build':
            require_closed()

    with tempfile.TemporaryDirectory(prefix='.edc-', dir=root) as folder:
        work = Path(folder)
        # 1 is the local bundle revision when no Steam manifest identifies the game.
        candidate = build(work, source, '24063168' if known else '1', key, selected)
        verify(candidate, work)
        if inputs(source, selected) != (data_hash, key):
            raise RuntimeError('Файлы изменились во время сборки. Запустите её повторно.')
        if mode == 'test':
            print('Пробная сборка прошла проверку. Установка пропущена.')
            return
        app.parent.mkdir(exist_ok=True)
        if exists:
            require_closed()
            install(candidate, app, BACKUP)
            print('Предыдущая сборка сохранена в', BACKUP)
        else:
            candidate.rename(app)
        print('Готово.', app)
        print('Получить строку запуска для Steam — sh build.sh --steam')


if __name__ == '__main__':
    try:
        if len(sys.argv) not in (3, 4):
            raise ValueError('Используйте sh build.sh --help')
        with Path(__file__).open('rb') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError('Уже выполняется другая сборка.')
            process(*sys.argv[1:])
    except Exception as exc:
        print(f'Операция остановлена. {type(exc).__name__} {exc}', file=sys.stderr)
        sys.exit(1)
