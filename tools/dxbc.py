"""Decode the subset of Shader Model 4/5 tokens used by the game."""
from programs import words


def chunks(dx):
    if len(dx)<32 or dx[:4]!=b'DXBC':
        raise ValueError('Invalid DXBC header')
    size,count=words(dx[24:32])
    if size!=len(dx) or 32+4*count>size:
        raise ValueError('Invalid DXBC size or chunk count')
    for o in words(dx[32:32+4*count]):
        if o<32+4*count or o+8>size:
            raise ValueError('Invalid DXBC chunk offset')
        end=o+8+words(dx[o+4:o+8])[0]
        if end>size:
            raise ValueError('Truncated DXBC chunk')
        yield dx[o:o+4],dx[o+8:end]


def instructions(dx):
    for tag,d in chunks(dx):
        if tag in (b'SHDR',b'SHEX'):
            w=words(d); i=2
            if len(d)%4 or len(w)<2 or w[1]!=len(w):
                raise ValueError('Invalid DXBC instruction stream')
            while i<len(w):
                length=(w[i]>>24)&127
                if not length and w[i]&2047==53 and i+1<len(w):
                    length=w[i+1]
                if not 0 < length <= len(w)-i:
                    raise ValueError('Invalid DXBC instruction size')
                yield w[i]&2047,w[i:i+length]
                i+=length


def sig(d):
    w=words(d)
    for i in range(w[0]):
        no,num,sys,t,reg,m=w[2+6*i:8+6*i]
        yield d[no:].split(b'\0')[0].decode().upper(),num,sys,t,reg,m&15,(m>>8)&15


def swiz(mask):
    return ''.join(c for i,c in enumerate('xyzw') if mask>>i&1)


def operand(it, h=None):
    if h is None:h=next(it)
    t=(h>>12)&255
    mod=(next(it)>>6)&255 if h>>31 else 0
    kind=(h>>2)&3
    if kind==0: sw=swiz((h>>4)&15)
    elif kind==1:sw=''.join('xyzw'[h>>(4+2*i)&3] for i in range(4))
    else:sw='xyzw'[h>>4&3]*4
    idx=[]
    for j in range((h>>20)&3):
        mode=(h>>(22+3*j))&7
        assert mode in (0,2,3)
        v=next(it) if mode in (0,3) else 0
        if mode in (2,3):v=(v,operand(it))
        idx.append(v)
    if t==4:
        idx=[next(it) for _ in range(4 if h&3==2 else 1)]
    return t,idx,sw,mod


def parse(w):
    it=iter(w)
    try:
        h=next(it);ext=[]
        while h>>31:
            h=next(it);ext.append(h)
        a=[]
        for header in it:
            a.append(operand(it,header))
    except StopIteration as exc:
        raise ValueError('Truncated DXBC operand') from exc
    return a,ext
