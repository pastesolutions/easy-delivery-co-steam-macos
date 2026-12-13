"""Translate the game's vertex and fragment DXBC into Metal source at build time."""
from dxbc import chunks, instructions, parse, sig, swiz
import functools
MASK='xyzw'
stage_type={15:23,16:23,17:24,18:24}


def literal(idx):
    return 'as_type<float4>(uint4('+','.join(f'{v}u' for v in idx)+'))'


def index(i):
    if isinstance(i,int):return str(i)
    return f'({i[0]}+as_type<int>(({source(i[1])}).x))'


def register(a):
    t,idx,sw,mod=a
    if t==4:return literal(idx)
    if t==32:return 'dispatchID'
    if t==12:return 'depthOut'
    if t==9:return 'imm['+index(idx[0])+']'
    prefix={0:'r',1:'v',2:'o',3:'x',6:'s',7:'t',8:'cb',30:'u'}[t]
    return prefix+str(idx[0])+('['+index(idx[1])+']' if len(idx)>1 else '')


def source(a):
    t,idx,sw,mod=a
    x=register(a)
    if sw and sw!=MASK:x+='.'+sw
    if mod&2:x=f'abs({x})'
    if mod&1:x=f'(-{x})'
    return x


def assign(a,s,sat=False):
    if a[0]==13:return ''
    sw=a[2] or MASK
    if sat:s='saturate('+s+')'
    return f'{register(a)}.{sw}=({s}).{sw};'


def u(s):return f'as_type<uint4>({s})'


def si(s):return f'as_type<int4>({s})'


def fl(s):return f'as_type<float4>({s})'


def emit(op,w,resources,ret):
    if op in (2,10,18,21,22,23,48,58,62):
        return {2:'break;',10:'default:',18:'}else{',21:'}',22:'}',23:'}',48:'while(true){',58:'',62:ret}[op]
    a,ex=parse(w)
    if op in (3,13,31):
        cond='!=' if w[0]&(1<<18) else '=='
        return 'if('+u(source(a[0]))+'.x'+cond+'0u)'+{3:'break;',13:'discard_fragment();',31:'{'}[op]
    if op==76:return 'switch('+u(source(a[0]))+'.x){'
    if op==6:return f'case {a[0][1][0]}u:'
    dst=a[0];sat=w[0]&8192
    if op in (77,78,38):
        x=source(a[2])
        if op==77:
            l,r='sin('+x+')','cos('+x+')'
        else:
            y=source(a[3])
            if op==38:
                assert a[0][0]==13
                l,r='',fl(u(x)+'*'+u(y))
            else:
                # DXBC UDIV returns all bits set for a zero divisor. Avoid
                # evaluating an undefined division even in unselected lanes.
                def divide(operator):
                    dividend,divisor=u(x),u(y)
                    value=f'{dividend}{operator}max({divisor},uint4(1u))'
                    return fl(f'select({value},uint4(0xffffffffu),{divisor}==uint4(0u))')
                l,r=divide('/'),divide('%')
        return '{float4 z1='+ (l or 'float4(0)')+', z2='+r+';'+assign(a[0],'z1',sat)+assign(a[1],'z2',sat)+'}'
    if op in (45,46,69,72,74,109,167):
        pos=source(a[1]);tex=a[3] if op==167 else a[2]
        t=register(tex); dim=resources[t]
        if op==167:
            addr=f'({u(pos)}.x*{dim//4}u+{u(source(a[2]))}.x/4u)'
            # Read only lanes used after swizzling. Some 56-byte records
            # end in a single float at byte 52, not a full float4.
            lanes={MASK.index((tex[2] or MASK)[MASK.index(c)]) for c in (dst[2] or MASK)}
            if dim%4 or (a[2][0]==4 and (a[2][1][0]%4 or a[2][1][0]+4*(max(lanes)+1)>dim)):
                raise ValueError('Structured load exceeds its record')
            expr='float4('+','.join(f'{t}[{addr}+{k}]' if k in lanes else '0.0f' for k in range(4))+')'
        elif op in (45,46):
            args='uint2('+u(pos)+'.xy)'
            if dim in (8,9):args+=','+u(pos)+'.z'
            args+=','+(u(source(a[3]))+'.x' if op==46 else u(pos)+'.w')
            expr=f'{t}.read({args})'
        else:
            args=register(a[3])+',('+pos+').'+('xyz' if dim==6 else 'xy')
            if dim==8:args+=',uint(('+pos+').z)'
            if op==72:args+=',level(('+source(a[4])+').x)'
            if op==74:args+=',bias(('+source(a[4])+').x)'
            for tok in ex:
                if tok&63==1:
                    args+=',int2(%d,%d)'%tuple((((tok>>s)&15)^8)-8 for s in [9,13])
            expr=t+('.gather(' if op==109 else '.sample(')+args+')'
        return assign(dst,expr+'.'+(tex[2] or MASK),sat)
    v=[source(q) for q in a[1:]]
    x,y,z,q=(v+['']*4)[:4]
    binary={0:'+',14:'/',56:'*'}
    unary={11:'dfdx',12:'dfdy',122:'dfdx',124:'dfdy',25:'exp2',26:'fract',47:'log2',64:'rint',65:'floor',67:'trunc',68:'rsqrt',75:'sqrt'}
    comp={24:'==',29:'>=',49:'<',57:'!=',32:'==',33:'>=',34:'<',39:'!=',79:'<',80:'>='}
    bit={1:'&',41:'<<',60:'|',85:'>>',87:'^'}
    if op in binary:s=x+binary[op]+y
    elif op in unary:s=f'{unary[op]}({x})'
    elif op==30:
        # IADD negates two's-complement integers. Flipping the float sign
        # bit here corrupts the +/-1 masks used by the color grading LUT.
        def addend(q):
            assert q[3] in (0,1)
            raw=u(source((*q[:3],0)))
            return '(uint4(0u)-'+raw+')' if q[3] else raw
        s=fl(addend(a[1])+'+'+addend(a[2]))
    elif op in (41,85):s=fl(u(x)+bit[op]+'('+u(y)+'&uint4(31u))')
    elif op in bit:s=fl(u(x)+bit[op]+u(y))
    elif op in comp:
        cast=si if op in (32,33,34,39) else u if op in (79,80) else str
        s=fl(f'select(uint4(0u),uint4(0xffffffffu),{cast(x)}{comp[op]}{cast(y)})')
    elif 15<=op<=17:
        c=MASK[:op-13];s=f'float4(dot(({x}).{c},({y}).{c}))'
    elif op==27:s=fl('int4('+x+')')
    elif op==28:s=fl('uint4('+x+')')
    elif op==35:s=fl(u(x)+'*'+u(y)+'+'+u(z))
    elif op==43:s='float4('+si(x)+')'
    elif op==50:s=f'fma({x},{y},{z})'
    elif op==51:s=f'min({x},{y})'
    elif op==52:s=f'max({x},{y})'
    elif op==54:s=x
    elif op==55:s=f'select({z},{y},{u(x)}!=uint4(0u))'
    elif op==59:s=fl('~'+u(x))
    elif op==86:s='float4('+u(x)+')'
    elif op==129:s=f'float4(1.0f)/({x})'
    elif op in (138,140):
        shift=f'({u(y)}&uint4(31u))'
        mask=f'((uint4(1u)<<({u(x)}&uint4(31u)))-uint4(1u))'
        s=fl(f'({u(z)}>>{shift})&{mask}') if op==138 else fl(f'({u(q)}&~({mask}<<{shift}))|(({u(z)}&{mask})<<{shift})')
    else: raise ValueError(op)
    return assign(dst,s,sat)

@functools.lru_cache(maxsize=4096)


def translate(dx,vs,hdr_debug=False):
    c=dict(chunks(dx)); ins=list(sig(c[b'ISGN'])); outs=list(sig(c[b'OSGN']))
    args=[];fields=[];outfields=[];init=[];finish=[];res={};lines=[];regs=set()
    attr=0
    for i,(name,n,sys,t,reg,m,used) in enumerate(ins):
        if not used:continue
        regs.add('v'+str(reg))
        if sys in (6,8,10):
            args.append('uint id%d [[%s]]'%(i,{6:'vertex_id',8:'instance_id',10:'sample_id'}[sys]))
            init.append('v%d.%s=as_type<float>(id%d);'%(reg,swiz(m),i))
            continue
        if vs:
            annotation=f'attribute({attr})';attr+=1
        elif sys==1:annotation='position'
        else:annotation=f'user({name}{n})'+(',flat' if t==1 else '')
        fields.append(f'{"uint4" if t==1 else "float4"} a{i} [[{annotation}]];')
        val=f'inp.a{i}'
        if t==1:val=fl(val)
        init.append(f'v{reg}.{swiz(m)}={val}.{MASK[:m.bit_count()]};')
    for i,(name,n,sys,t,reg,m,used) in enumerate(outs):
        if name=='SV_DEPTH':
            outfields.append('float depth [[depth(any)]];')
            regs.add('depthOut');finish.append('outp.depth=depthOut.x;')
            continue
        regs.add(f'o{reg}')
        annotation='position' if sys==1 else f'user({name}{n})' if vs else f'color({n})'
        outfields.append(f'{"uint4" if t==1 else "float4"} a{i} [[{annotation}]];')
        val=f'o{reg}' if t!=1 else u(f'o{reg}')
        finish.append(f'outp.a{i}.{MASK[:m.bit_count()]}={val}.{swiz(m)};')
    if fields:args.append('In inp [[stage_in]]')
    if outfields:init.insert(0,'Out outp={};')
    ret=''.join(finish)+('return outp;' if outfields else 'return;')
    for op,w in instructions(dx):
        if op==53:
            init.append('const float4 imm[]={' + ','.join(literal(w[j:j+4]) for j in range(2,len(w),4))+'};')
        elif op==88:
            dim=w[0]>>11&31
            r=w[2];res[f't{r}']=dim
            typ={3:'texture2d',4:'texture2d_ms',6:'texturecube',8:'texture2d_array',9:'texture2d_ms_array'}[dim]
            args.append(f'{typ}<float> t{r} [[texture({r})]]')
        elif op==89:
            r=w[2];args.append(f'constant float4* cb{r} [[buffer({r})]]')
        elif op==90:
            r=w[2];args.append(f'sampler s{r} [[sampler({r})]]')
        elif op==162:
            r=w[2];res[f't{r}']=w[3];args.append(f'const device float* t{r} [[buffer({r+8})]]')
        elif op==164:
            # The HDR diagnostics pass is the sole graphics UAV writer in this build.
            if vs or not hdr_debug:
                raise ValueError('Unsupported graphics UAV write outside HDRDebugView')
            lines.append('// Debug probe UAV output omitted.')
        elif op==104:regs.update('r'+str(i) for i in range(w[1]))
        elif op==105:init.append(f'float4 x{w[1]}[{w[2]}];')
        elif op not in (95,96,98,99,100,101,103,106,156):
            lines.append(emit(op,w,res,ret))
    src=['#include <metal_stdlib>','using namespace metal;']
    if fields:src.append('struct In {'+''.join(fields)+'};')
    if outfields:src.append('struct Out {'+''.join(outfields)+'};')
    src.append(('vertex ' if vs else 'fragment ')+('Out' if outfields else 'void')+' xlatMtlMain('+','.join(args)+'){')
    if regs:src.append('float4 '+','.join(r+'=float4(0.0f)' for r in sorted(regs))+';')
    return ('\n'.join(src+init+lines+['}',''])).encode(),attr
