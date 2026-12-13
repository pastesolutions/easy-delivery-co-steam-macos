"""Read and rewrite Unity serialized object tables."""
import io
import struct
from unpack import read, string


def assets(d):
    f=io.BytesIO(d)
    f.seek(24)
    total,base = read(f,'>QQ')
    if not 48<=base<=total:
        raise ValueError('Invalid serialized file header')
    f.seek(48)
    version=string(f)
    platform,tree,n=read(f,'<i?i')
    assert not tree and 0<=n<10000,(version,platform,tree,n)
    types=[]
    for _ in range(n):
        kind,_,idx=read(f,'<i?h')
        f.read(32 if kind==114 else 16)
        types.append(kind)
    count,=read(f,'<i')
    if count<0 or f.tell()+24*count>base:
        raise ValueError('Invalid Unity object count')
    for _ in range(count):
        f.seek((f.tell()+3)&~3)
        pos=f.tell()
        id,off,size,t=read(f,'<qQIi')
        if not 0<=t<len(types) or base+off+size>total or f.tell()>base:
            raise ValueError(f'Invalid Unity object {id}')
        yield types[t],id,base+off,size,pos


def name(obj):
    return obj[4:4+int.from_bytes(obj[:4],'little')].decode(errors='replace')[:100]


def rewrite(path, convert):
    d=path.read_bytes()
    total,base=struct.unpack_from('>QQ',d,24)
    if total!=len(d):
        raise ValueError(f'Truncated serialized file: {path.name}')
    out=bytearray(d[:base])
    for kind,oid,offset,size,pos in assets(d):
        obj=convert(kind,oid,d[offset:offset+size])
        out.extend(bytes(-len(out)%8))
        struct.pack_into('<QI',out,pos+8,len(out)-base,len(obj))
        out.extend(obj)
    struct.pack_into('>Q',out,24,len(out))
    path.write_bytes(out)
