"""Rebuild the six SM5 compute kernels shipped in build 24063168."""
from assets import name
from programs import pack, words
from dxbc import instructions, parse
from metal import MASK, assign, emit, register, source, u
import re


def kernel(dx,structured):
    ins=list(instructions(dx))
    rw=any(op==163 for op,_ in ins)
    args=['uint3 gid [[thread_position_in_grid]]']
    lines=['float4 dispatchID=as_type<float4>(uint4(gid,0u));']
    resources={}
    for op,w in ins:
        if op==106:continue
        if op==89:
            assert w[2]==0
            args.append(f'constant float4* cb0 [[buffer({int(structured)})]]')
        elif op==88:
            assert (w[0]>>11)&31==3
            slot=w[2]
            resources[f't{slot}']=3
            args.append(f'texture2d<float,access::read> t{slot} [[texture({slot+int(not structured)})]]')
        elif op==95:
            assert parse(w)[0][0][0]==32
        elif op==104:
            lines.extend(f'float4 r{i}=float4(0.0f);' for i in range(w[1]))
        elif op==155:threads=w[1:]
        elif op==156:
            assert w[2]==0 and (w[0]>>11)&31==8 and not structured
            access='read_write' if rw else 'write'
            args.append(f'texture2d_array<float,access::{access}> u0 [[texture(0)]]')
        elif op==158:
            assert w[2:]==(0,16) and structured
            args.append('device float4* u0 [[buffer(0)]]')
        elif op in (163,164,168):
            a,_=parse(w)
            pos=u(source(a[1]))
            if op==163:
                assert register(a[2])=='u0'
                lines.append(assign(a[0],f'u0.read({pos}.xy,{pos}.z).{a[2][2]}'))
            elif op==164:
                assert register(a[0])=='u0' and a[0][2]==MASK
                lines.append(f'u0.write({source(a[2])},{pos}.xy,{pos}.z);')
            else:
                assert a[2][1]==[0] and a[0][2]==MASK
                lines.append(f'u0[{pos}.x]={source(a[3])};')
        else:lines.append(emit(op,w,resources,'return;'))
    src='#include <metal_stdlib>\nusing namespace metal;\nkernel void computeMain('+','.join(args)+'){\n'
    return pack(0xdeadcafe,2,20,threads[0]|(threads[1]<<16),threads[2]|65536)+(src+'\n'.join(lines)+'\n}\n\0').encode()


def convert_compute(obj):
    title=name(obj)
    structured=title=='ProbeVolumeSamplingDebugPositionNormal'
    assert structured or title=='HiZ_shader'
    start=8+((len(title)+3)&~3)
    mid=(len(obj)+start)//2
    assert words(obj[start-4:start+4])==(2,2) and words(obj[mid:mid+4])==(18,)
    assert obj[start+4:mid]==obj[mid+4:]
    # Keep kernel names, constant layout, thread sizes and feature flags.
    # Metal allocates slot zero first to the output in its resource class.
    out=obj[:start-4]+pack(1,16)
    cursor=start+4
    matches=list(re.finditer(b'DXBC',obj[:mid]))
    assert len(matches)==(1 if structured else 5)
    for m in matches:
        i=m.start()
        prefix=obj[cursor:i-4]
        if structured:
            old=b'$Globals'+pack(0,0,0xffffffff,0xffffffff)
            assert prefix.count(old)==1
            prefix=prefix.replace(old,b'$Globals'+pack(0,1,0xffffffff,0xffffffff))
        elif b'_CameraDepthTexture' in prefix:
            old=b'_CameraDepthTexture\0'+pack(0,0,0xffffffff,2)
            assert prefix.count(old)==1
            prefix=prefix.replace(old,b'_CameraDepthTexture\0'+pack(0,1,0xffffffff,2))
        size=words(obj[i-4:i])[0]
        dx=obj[i:i+size]
        assert len(dx)==words(dx[:32])[6]
        code=kernel(dx,structured)
        out+=prefix+pack(len(code))+code+bytes(-len(code)%4)
        cursor=i+size
    return out+obj[cursor:mid]
