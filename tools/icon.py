"""Package the game's local 32-bit Windows icon bitmaps as PNG-backed ICNS."""
import struct
import zlib


def png_chunk(tag, data):
    return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data))


def bitmap(exe, size):
    # This Unity player uses one uncompressed bottom-up BGRA DIB per size.
    # The DIB height includes the AND mask following the color plane.
    pattern = struct.pack('<IIIHHI', 40, size, size * 2, 1, 32, 0)
    offset = exe.find(pattern)
    if offset < 0 or exe.find(pattern, offset + 1) != -1:
        raise ValueError(f'Не удалось найти единственную иконку {size}x{size} в EXE.')
    start = offset + 40
    stride = size * 4
    if start + stride * size > len(exe):
        raise ValueError('Неполный файл иконки в EXE.')
    rows = bytearray()
    for y in reversed(range(size)):
        i = start + stride * y
        row = bytearray(exe[i:i + stride])
        row[0::4], row[2::4] = row[2::4], row[0::4]
        rows.append(0)
        rows.extend(row)
    header = struct.pack('>IIBBBBB', size, size, 8, 6, 0, 0, 0)
    return (b'\x89PNG\r\n\x1a\n' + png_chunk(b'IHDR', header)
            + png_chunk(b'IDAT', zlib.compress(rows)) + png_chunk(b'IEND', b''))


def make_icon(executable):
    exe = executable.read_bytes()
    chunks = bytearray()
    for size, tags in [(16, [b'icp4']), (32, [b'icp5', b'ic11']),
                       (64, [b'icp6', b'ic12']), (128, [b'ic07']),
                       (256, [b'ic08', b'ic13'])]:
        png = bitmap(exe, size)
        for tag in tags:
            chunks.extend(tag + struct.pack('>I', len(png) + 8) + png)
    return b'icns' + struct.pack('>I', len(chunks) + 8) + chunks
