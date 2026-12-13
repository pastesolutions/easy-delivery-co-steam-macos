"""Locate and decompress serialized Unity shader program blocks."""
import struct
from unpack import decode


def words(d):
    return struct.unpack('<%dI'%(len(d)//4),d[:len(d)&~3])


def pack(*ws):
    return struct.pack('<%dI'%len(ws),*ws)


def blob(d,platform=4):
    prefix=pack(1,platform,1)
    start=0
    while (idx:=d.find(prefix,start))>=0:
        start=idx+4
        if idx+16>len(d):break
        n=words(d[idx+12:idx+16])[0]
        if not 0<n<256: continue
        w=words(d[idx+16:idx+16+(3*n+5)*4])
        if len(w)!=3*n+5 or w[n:n+2]!=(1,n) or w[2*n+2:2*n+4]!=(1,n): continue
        loc=idx+16+len(w)*4
        c=w[n+2:2*n+2]
        u=w[2*n+4:-1]
        if sum(c)!=w[-1] or loc+sum(c)>len(d): continue
        if any(off+a>w[-1] for off,a in zip(w[:n],c)):
            raise ValueError('Shader block exceeds compressed data')
        blocks=[decode(d[loc+off:loc+off+a],b,2) for off,a,b in zip(w[:n],c,u)]
        return idx,blocks,d[(loc+sum(c)+3)&~3:]
    raise ValueError('no blob')


def entries(blocks):
    if not blocks or len(blocks[0])<4:
        raise ValueError('Missing shader program index')
    count=words(blocks[0][:4])[0]
    end=4+12*count
    if end>len(blocks[0]):
        raise ValueError('Truncated shader program index')
    for i in range(count):
        off,n,k=words(blocks[0][4+12*i:16+12*i])
        if k>=len(blocks) or (k==0 and off<end) or off+n>len(blocks[k]):
            raise ValueError('Shader program outside its block')
        yield blocks[k][off:off+n]
