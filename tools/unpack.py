"""Read the UnityFS archive of the supplied Windows build, without changing it."""
from pathlib import Path
import ctypes as C
import struct
import io
import os
root = Path(__file__).resolve().parents[1]
lz4 = C.CDLL(os.environ.get('EDC_LZ4', '/opt/homebrew/opt/lz4/lib/liblz4.dylib'))

def decode(raw, size, flags):
    kind = flags & 63
    if kind == 0 and size == len(raw):
        return raw
    if kind not in (2, 3):
        raise ValueError(f'compression {kind}')
    buf = C.create_string_buffer(size)
    if lz4.LZ4_decompress_safe(raw, buf, len(raw), size) != size:
        raise ValueError('bad LZ4 block')
    return buf.raw

def read(f, fmt):
    return struct.unpack(fmt, f.read(struct.calcsize(fmt)))

def string(f):
    b = bytearray()
    while (c := f.read(1)) != b'\x00':
        if not c:
            raise EOFError
        b.extend(c)
    return b.decode()

def unpack(target, src):
    target.mkdir(exist_ok=True, parents=True)
    with (src / 'data.unity3d').open('rb') as f:
        if string(f) != 'UnityFS' or read(f,'>I') != (8,):
            raise ValueError('unexpected archive')
        print(string(f), string(f))
        total, csize, size, flags = read(f,'>QIII')
        if flags & 128 or total != (src/'data.unity3d').stat().st_size:
            raise ValueError('unexpected layout')
        f.seek((f.tell()+15)&~15)
        meta = io.BytesIO(decode(f.read(csize),size,flags))
        meta.seek(16)
        blocks = [read(meta,'>IIH') for _ in range(read(meta,'>I')[0])]
        nodes = [(*read(meta,'>QQI'),string(meta)) for _ in range(read(meta,'>I')[0])]
        if flags & 512:
            f.seek((f.tell()+15)&~15)
        data = bytearray()
        for u,c,k in blocks:
            data.extend(decode(f.read(c),u,k))
        for off,n,kind,name in nodes:
            path = (target / name).resolve()
            if not path.is_relative_to(target.resolve()) or off+n>len(data):
                raise ValueError(name)
            path.parent.mkdir(exist_ok=True,parents=True)
            path.write_bytes(memoryview(data)[off:off+n])
            print(name,n)
