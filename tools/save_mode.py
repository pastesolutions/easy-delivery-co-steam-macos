"""One build-time selection shared by the shell builder, updater and verifier."""
import plistlib
import struct
import sys

MODES = ('local', 'steam')
PRODUCT = {'local': 'EasyDeliveryCo Local', 'steam': 'EasyDeliveryCo'}
BUNDLE = {'local': 'local.SamC.EasyDeliveryCo.local', 'steam': 'local.SamC.EasyDeliveryCo'}
LABEL = {'local': 'Локально', 'steam': 'Steam'}


def previous_mode(app):
    info = app / 'Contents/Info.plist'
    if not info.is_file():
        return None
    metadata = plistlib.loads(info.read_bytes())
    # Pre-selection builds used the Steam directory whenever it was available.
    return metadata.get('EDCSaveMode')


def choose(explicit=None, previous=None, interactive=True):
    if explicit is not None:
        if explicit not in MODES:
            raise ValueError('Укажите --saves local или --saves steam.')
        return explicit
    if previous is not None and previous not in MODES:
        raise ValueError('Неизвестный режим в установленной сборке.')
    if not interactive:
        return previous or 'local'
    if not sys.stdin.isatty():
        if previous:
            return previous
        raise ValueError('Для первой сборки укажите --saves local или --saves steam.')
    print('Где сохранять прогресс?')
    print('  1. Локально — отдельный профиль на Mac')
    print('  2. Steam — общий профиль с Windows. Нужны запущенный Steam и лицензия на игру')
    prompt = 'Введите 1 или 2'
    if previous:
        prompt += f' (Enter оставит режим «{LABEL[previous]}»)'
    while True:
        try:
            answer = input(prompt + ' > ').strip().lower()
        except EOFError:
            raise SystemExit('Сборка отменена.')
        if not answer and previous:
            return previous
        if answer in ('1', 'local'):
            return 'local'
        if answer in ('2', 'steam'):
            return 'steam'
        print('Выберите один из двух вариантов. Ctrl+C отменяет сборку.')


def product_field(mode):
    raw = PRODUCT[mode].encode()
    return struct.pack('<I', len(raw)) + raw + bytes(-len(raw) % 4)


def player_settings(obj, mode):
    # The Unity PlayerSettings record stores length-prefixed, aligned UTF-8.
    old = product_field('steam')
    if obj[40:44] != b'SamC' or obj[44:44+len(old)] != old:
        raise ValueError('Изменился формат имени продукта в Unity PlayerSettings.')
    return obj[:44] + product_field(mode) + obj[44+len(old):]


def profile_info(mode):
    return ('SamC\n' + PRODUCT[mode]).encode()
