"""Decode the subset of Shader Model 4/5 tokens used by the game."""
from programs import words


def chunks(dx):
    for o in words(dx[32:32+4*words(dx[:32])[7]]):
        yield dx[o:o+4],dx[o+8:o+8+words(dx[o:o+8])[1]]


def instructions(dx):
    for tag,d in chunks(dx):
        if tag in (b'SHDR',b'SHEX'):
            w=words(d); i=2
            while i<len(w):
                length=(w[i]>>24)&127 or w[i+1]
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


def operand(it):
    h=next(it);t=(h>>12)&255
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
    it=iter(w);h=next(it);ext=[]
    while h>>31:
        h=next(it);ext.append(h)
    a=[]
    while True:
        try:a.append(operand(it))
        except StopIteration:break
    return a,ext
