"""Convert game shaders and rebuild the Unity runtime resource file."""
import ctypes as C
import struct
from unpack import lz4
from assets import assets, rewrite
from programs import blob, entries, pack, words
from metal import stage_type, translate
from compute import convert_compute


def compress(d):
    buf=C.create_string_buffer(lz4.LZ4_compressBound(len(d)))
    n=lz4.LZ4_compress_default(d,buf,len(d),len(buf))
    assert n
    return buf.raw[:n]
# Unity serializes inline sampler states in the common pass and in the
# per-keyword parameter blobs. Metal needs them in the shader itself.
POST_PASSES=(b'FinalPost', b'UberPost', b'LutBuilderLdr', b'LutBuilderHdr', b'Bloom')


def post_samplers(meta, w, es, positions):
    prefix=b'Hidden/Universal Render Pipeline/'
    name=next((p for p in POST_PASSES if prefix+p+b'\0' in meta),None)
    if not name:return {}
    result={}
    group=[]
    for end,program in sorted(positions.items()):
        group.append(program)
        if w[end+1:end+5]!=[4,0,0,0]:continue
        count=w[end+5]
        assert count==len(group)
        for key,param in zip(group,w[end+6:end+6+count]):
            bindings={} if name==b'FinalPost' else {0:85}
            params=words(es[param])
            while len(params)>=4 and params[-4:-2]==(0,4) and params[-2]!=0xffffffff:
                slot,mode=params[-2:]
                assert mode in (0,1,84,85) and slot<4,(name,key,param,mode,slot,params[-12:])
                bindings[slot]=mode
                params=params[:-4]
            assert result.setdefault(key,bindings)==bindings
        group=[]
    assert not group
    return result


def inline_samplers(src, bindings):
    for slot,mode in bindings.items():
        name=b's%d'%slot
        decl=b',sampler '+name+b' [[sampler(%d)]]'%slot
        assert decl in src
        filt=b'linear' if mode&1 else b'nearest'
        address=b'clamp_to_edge' if mode&84 else b'repeat'
        sm=b'constexpr sampler '+name+b'(address::'+address+b',filter::'+filt+b');\n'
        src=src.replace(decl,b'').replace(b'){\n',b'){\n'+sm,1)
    assert b'[[sampler(' not in src
    return src


def convert_entry(e, samplers, hdr_debug=False):
    pos=e.index(b'DXBC')
    offset=pos-38
    size=words(e[offset-4:offset])[0]
    dx=e[pos:offset+size]
    assert len(dx)==words(dx[:32])[6]
    st=stage_type[words(e[:8])[1]]
    src,attrs=translate(dx,st==23,hdr_debug)
    if samplers is not None:src=inline_samplers(src,samplers)
    rest=list(words(e[(offset+size+3)&~3:]))
    assert rest[1]==attrs
    for j in range(attrs):rest[3+j*2]=13+j
    msl=pack(0xf00dcafe,48,7,60,0,0,0,0,0,37,0xffffffff,0)+b'xlatMtlMain\x00'+src
    return e[:4]+pack(st,0,0,0,0)+e[24:offset-4]+pack(len(msl))+msl+bytes(-len(msl)%4)+pack(*rest)


def convert_shader(obj):
    idx,blocks,tail=blob(obj)
    es=list(entries(blocks))
    w=list(words(obj[:idx]))
    # SerializedSubProgram holds blob index, keyword array, requirements and type.
    programs={i:words(e[:8])[1] for i,e in enumerate(es) if b'DXBC' in e}
    found=set(); changes={}; fragments={}
    for j in range(len(w)-4):
        if w[j] not in programs or w[j+1]>128:continue
        pos=j+4+(w[j+1]+1)//2
        if pos>=len(w) or w[pos-1]!=0 or w[pos-2] not in (1,33,227,2049,16385,1101803,4075):continue
        if w[pos]==programs[w[j]]:
            changes[pos]=stage_type[w[pos]]
            if changes[pos]==24:fragments[pos]=w[j]
            found.add(w[j])
    assert found==set(programs),set(programs)-found
    samplers=post_samplers(obj[:idx],w,es,fragments)
    for pos,value in changes.items():w[pos]=value
    b=bytearray(4+12*len(es))
    struct.pack_into('<I',b,0,len(es))
    hdr_debug=b'Hidden/Universal/HDRDebugView' in obj[:idx]
    for j,e in enumerate(es):
        new=convert_entry(e,samplers.get(j),hdr_debug) if j in programs else e
        struct.pack_into('<III',b,4+j*12,len(b),len(new),0)
        b.extend(new)
    compressed=compress(bytes(b))
    new=pack(*w)+pack(1,14,1,1,0,1,1,len(compressed),1,1,len(b),len(compressed))+compressed
    new+=bytes(-len(new)%4)+tail
    assert blob(new,14)[1][0]==b
    return new


def convert_asset(k,i,obj):
    if k==48:return convert_shader(obj)
    if k==72:return convert_compute(obj)
    return obj


def convert_all(data):
    for path in sorted(data.glob('*.assets')):
        with path.open('rb') as f:
            header=f.read(40)
            total,base=struct.unpack_from('>QQ',header,24)
            if total!=path.stat().st_size or not 48<=base<=total:
                raise ValueError(f'Invalid asset header: {path.name}')
            if not any(k in (48,72) for k,*_ in assets(header+f.read(base-40))):continue
        print('Metal:',path.name,flush=True)
        rewrite(path,convert_asset)
    print(translate.cache_info())


def builtin(data,unpacked):
    path=data/'Resources/unity_builtin_extra'
    mac=path.read_bytes()
    shaders={i:mac[o:o+n] for k,i,o,n,_ in assets(mac) if k==48}
    orig=(unpacked/'Resources/unity_builtin_extra').read_bytes()
    path.write_bytes(orig[:48]+mac[48:64]+orig[64:])
    def fix(k,i,obj):
        if k!=48:return obj
        return shaders[i] if i in shaders else convert_shader(obj)
    rewrite(path,fix)
