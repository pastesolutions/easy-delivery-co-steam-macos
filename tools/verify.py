"""Read-only checks for the local port, including integrity of the shader tables."""
from build import app, root, run, steam
from assets import assets
from programs import blob, entries, words, pack
from collections import Counter
from save_mode import BUNDLE, LABEL, product_field, profile_info
import plistlib, subprocess, hashlib
POST={74:('Bloom',6),76:('LutBuilderLdr',1),83:('FinalPost',96),
      92:('UberPost',576),95:('LutBuilderHdr',3)}


def compile_metal(work, sources):
    payload=b''.join(pack(len(src))+src for src in sorted(sources))+pack(0)
    # Exact set of 1,599 MSL programs previously tested on M1 Pro for 24063168.
    if hashlib.sha256(payload).hexdigest()=='6db96339ee13619bc2d84af26d4e236e8c86b402c2d9b12596bdac063aaf99c1':
        print('Все 1599 программ Metal совпали с проверенной сборкой 24063168.')
        return
    checker=work/'check_metal'
    run('clang','-fobjc-arc','-framework','Foundation','-framework','Metal',
        root/'tools/check_metal.m','-o',checker)
    subprocess.run([checker],input=payload,check=True)


def verify(app=app, metal_work=None):
    if not __debug__:
        raise RuntimeError("Проверки Python отключены")
    data=app/'Contents/Resources/Data'
    exe=app/'Contents/MacOS/EasyDeliveryCo'
    run('codesign','--verify','--strict','--deep',app)
    info=plistlib.loads((app/'Contents/Info.plist').read_bytes())
    mode=info.get('EDCSaveMode')
    if mode is not None:
        assert mode in BUNDLE and info['CFBundleIdentifier']==BUNDLE[mode]
        assert (data/'app.info').read_bytes()==profile_info(mode)
        assert b'EDC_SAVE_MODE='+mode.encode()+b'\0' in exe.read_bytes()
        print('Сохранения —',LABEL[mode])
    assert info['CFBundleExecutable']==exe.name
    assert (exe.parent/'steam_appid.txt').read_text().strip()=='3293010'
    assert info['CFBundleIconFile']=='PlayerIcon.icns'
    icon=(app/'Contents/Resources'/info['CFBundleIconFile']).read_bytes()
    assert icon[:4]==b'icns' and int.from_bytes(icon[4:8],'big')==len(icon)
    assert b'ic08' in icon and b'\x89PNG' in icon
    print('Steam AppID and icon verified. Build',info['CFBundleVersion'])
    binaries=[exe,*list((app/'Contents/Frameworks').glob('*.dylib')),
              app/'Contents/PlugIns/steam_api.bundle/Contents/MacOS/libsteam_api.dylib']
    if mode and int(info['CFBundleVersion'].split('.')[-1]) >= 6:
        launcher = exe.read_bytes()
        exports = (set(subprocess.check_output(['nm', '-arch', 'arm64', '-gU', binaries[-1]]).split())
                   if mode == 'steam' else set())
        for api in ('IsSteamRunning', 'InitFlat', 'Shutdown', 'SteamUtils_v010', 'SteamUser_v023',
                    'SteamApps_v008', 'ISteamUtils_GetAppID', 'ISteamUser_GetSteamID', 'ISteamApps_BIsSubscribed'):
            symbol = ('SteamAPI_' + api).encode()
            if mode == 'steam':
                assert symbol + b'\0' in launcher, api
                assert b'_' + symbol in exports, 'Steamworks не поддерживает ' + api
            elif api != 'SteamUtils_v010':  # Also used for the optional overlay in pad.mm.
                assert symbol + b'\0' not in launcher, api
    for path in binaries:
        run('lipo',path,'-verify_arch','arm64')
    if mode and int(info['CFBundleVersion'].split('.')[-1]) >= 7:
        mono = app/'Contents/Frameworks/libmonobdwgc-2.0.dylib'
        symbols = set(subprocess.check_output(['nm', '-arch', 'arm64', '-gU', mono]).split())
        for api in ('image_loaded', 'class_from_name', 'class_get_method_from_name', 'runtime_invoke',
                    'domain_get', 'string_new', 'object_unbox', 'gchandle_new', 'gchandle_get_target',
                    'gchandle_free'):
            assert ('_mono_'+api).encode() in symbols, 'Mono не поддерживает ' + api
    checked_profile=False
    totals=Counter()
    sources=set()
    for path in [data/'globalgamemanagers',*data.glob('*.assets'),data/'Resources/unity_builtin_extra',*data.glob('level[0-9]*')]:
        if path.suffix=='.resS': continue
        d=path.read_bytes()
        assert d[48:60]==b'6000.0.61f1\0' and words(d[60:64])==(2,),path
        assert int.from_bytes(d[24:32],'big')==len(d),path
        for k,i,off,n,_ in assets(d):
            assert off+n<=len(d)
            if mode and k==129 and path.name=='globalgamemanagers':
                expected=product_field(mode)
                assert d[off+40:off+44]==b'SamC' and d[off+44:off+44+len(expected)]==expected
                checked_profile=True
            if k==141:assert words(d[off+n-8:off+n])==(1,16)
            if k==55:assert n==276 and words(d[off+244:off+252])==(8,0)
            if k==72:
                obj=d[off:off+n]
                start=4+((words(obj[:4])[0]+3)&~3)
                assert words(obj[start:start+8])==(1,16) and b'DXBC' not in obj
                kernels=words(obj[start+12:start+16])[0]
                assert obj.count(b'kernel void computeMain(')==kernels
                for part in obj.split(b'#include <metal_stdlib>')[1:]:
                    sources.add(b'#include <metal_stdlib>'+part.split(b'\0',1)[0])
                totals['compute']+=kernels
            if k!=48:continue
            _,blocks,_=blob(d[off:off+n],14)
            totals['shaders']+=1
            for e in entries(blocks):
                assert b'DXBC' not in e
                if b'xlatMtlMain' in e:
                    assert words(e[:8])[1] in (23,24)
                    if path.suffix=='.assets':
                        # The serialized length excludes alignment and the binding table.
                        start=e.index(pack(0xf00dcafe))
                        size=words(e[start-4:start])[0]
                        assert e[start:start+size].endswith(b'}\n'),(path,i)
                        sources.add(e[start+60:start+size])
                    totals['metal']+=1
                    if path.name=='globalgamemanagers.assets' and i in POST and words(e[:8])[1]==24:
                        label,_=POST[i]
                        assert b'[[sampler(' not in e and b'Out outp={};' in e
                        assert b'outp.a0.xyzw=o0.xyzw;return outp;' in e
                        if i==92:assert b'cb0[136]' in e and b'.sample(' in e
                        if i in (76,95):assert b'uint4(0u)-as_type<uint4>' in e
                        totals[label]+=1
    for label,expected in POST.values():
        assert totals[label]==expected,(label,totals[label])
    assert totals['compute']==6
    print(dict(totals))
    assert totals['metal']>=2556
    if metal_work is not None:
        compile_metal(metal_work,sources)
    if mode:
        assert checked_profile
        if mode=='local':
            print('Отдельный профиль SamC/EasyDeliveryCo Local')
            return
    support=steam.parent
    mac=support/'SamC/EasyDeliveryCo'
    win=steam/'steamapps/compatdata/3293010/pfx/drive_c/users/steamuser/AppData/LocalLow/SamC/EasyDeliveryCo'
    if mac.is_symlink() and mac.resolve()!=win.resolve():
        print('Неожиданная ссылка в папке сохранений. Запуск будет остановлен.')
    elif not win.is_dir():
        print('Сначала создайте профиль Windows через Steam.' if mode=='steam' else 'Нет папки Steam.')
    elif mac.is_symlink():
        print('Общая папка Steam. Слотов:',len(list(win.glob('EasyDeliveryCoSaveData*.txt'))))
    elif mac.exists():
        print('При запуске загрузчик сравнит профили Mac и Steam.')
    else:
        print('При запуске загрузчик подключит папку Steam.')
if __name__=='__main__':
    verify()
