"""Assemble the ARM64 bundle from local Windows data and macOS Unity components."""
from save_mode import BUNDLE, player_settings, profile_info

import struct
from programs import pack
from unpack import root, read, string, unpack
from assets import rewrite
from icon import make_icon
from pathlib import Path
import subprocess,shutil,plistlib,os

LAUNCHER_VERSION = ".7"
steam=Path.home()/'Library/Application Support/Steam'
runtime=Path(os.environ.get('EDC_RUNTIME', '.')).resolve()/'Contents'
app=root/'dist'/'Easy Delivery Co (ARM64).app'


def run(*a):
    subprocess.run(list(map(str,a)),check=True)


def copy(a,b):
    b.parent.mkdir(parents=True,exist_ok=True)
    if a.is_dir():
        shutil.copytree(a,b,dirs_exist_ok=True,ignore=shutil.ignore_patterns('.DS_Store','._*'))
    else:
        shutil.copy2(a,b)


def sign(app):
    run('codesign','--force','--deep','--sign','-',app)
    run('codesign','--verify','--strict','--deep',app)


def prepare(app,src,unpacked,build_id,key,save_mode):
    contents=app/'Contents'
    res=contents/'Resources'
    data=res/'Data'
    exe=contents/'MacOS/EasyDeliveryCo'
    exe.parent.mkdir(parents=True,exist_ok=True)
    copy(runtime/'Frameworks',contents/'Frameworks')
    copy(runtime/'MonoBleedingEdge',contents/'MonoBleedingEdge')
    copy(runtime/'Resources/MainMenu.nib',res/'MainMenu.nib')
    copy(runtime/'PlugIns/steam_api.bundle',contents/'PlugIns/steam_api.bundle')
    for path in src.iterdir():
        if not path.name.startswith('.') and path.name not in ['Plugins','data.unity3d','Resources']:
            copy(path,data/path.name)
    binding='Managed/com.rlabrecque.steamworks.net.dll'
    copy(runtime/'Resources/Data'/binding,data/binding)
    unpack(unpacked,src)
    copy(unpacked,data)
    copy(runtime/'Resources/Data/Resources',data/'Resources')
    for path in data.iterdir():
        if path.name.startswith('level') or path.suffix=='.assets' or path.name=='globalgamemanagers':
            if path.suffix=='.resS': continue
            with path.open('r+b') as f:
                f.seek(48)
                assert string(f)=='6000.0.58f2' and read(f,'<i')==(19,)
                f.seek(48)
                f.write(b'6000.0.61f1\x00')
                f.write(pack(2))
    for module in (runtime/'Resources/Data/Managed').glob('*.dll'):
        if module.name in ('UnityEngine.NVIDIAModule.dll', 'UnityEngine.AMDModule.dll'):
            continue
        if module.name.startswith(('UnityEngine','System.','mscorlib.','Mono.','netstandard.')) and (data/'Managed'/module.name).exists():
            copy(module,data/'Managed'/module.name)
    def settings(kind,oid,obj):
        if kind==141:
            assert obj.endswith(pack(2,2,18))
            return obj[:-12].replace(b'6000.0.58f2',b'6000.0.61f1')+pack(1,16)
        if kind==129:
            # macOS has one additional field before the display settings.
            assert len(obj)==836
            return player_settings(obj[:0x198]+pack(0)+obj[0x198:], save_mode)
        if kind==55 and len(obj)==248:
            # New PhysX world bounds fields, keep the game's collision matrix.
            return obj[:0xdc]+struct.pack('<6fI',0,0,0,250,250,250,8)+obj[0xdc:]
        return obj
    rewrite(data/'globalgamemanagers',settings)
    (data/'app.info').write_bytes(profile_info(save_mode))
    cfg=(src/'boot.config').read_text().replace('gfx-enable-gfx-jobs=1','gfx-enable-gfx-jobs=0').replace('gfx-threading-mode=6','gfx-threading-mode=1\nsingle-instance=\ndisable-burst-compilation=1')
    (data/'boot.config').write_text(cfg)
    info=dict(EDCBuildKey=key,CFBundleExecutable=exe.name,EDCSaveMode=save_mode,CFBundleIdentifier=BUNDLE[save_mode],CFBundleName='Easy Delivery Co',CFBundleDisplayName='Easy Delivery Co.',
        CFBundlePackageType='APPL',CFBundleShortVersionString='2.0' if build_id=='24063168' else '1.0',CFBundleVersion=build_id+LAUNCHER_VERSION,LSMinimumSystemVersion='11.0',
        NSMainNibFile='MainMenu',NSPrincipalClass='PlayerApplication',NSHighResolutionCapable=True,LSApplicationCategoryType='public.app-category.games')

    (res/'PlayerIcon.icns').write_bytes(make_icon(src.parent/'EasyDeliveryCo.exe'))
    info['CFBundleIconFile']='PlayerIcon.icns'
    (contents/'Info.plist').write_bytes(plistlib.dumps(info))
    (exe.parent/'steam_appid.txt').write_text('3293010\n')
    run('clang++',f"-DEDC_LOCAL_SAVES={int(save_mode=='local')}",'-std=c++17','-arch','arm64','-mmacosx-version-min=11',root/'tools/main.cpp',root/'tools/pad.mm','-fobjc-arc','-framework','GameController','-framework','Cocoa',contents/'Frameworks/UnityPlayer.dylib','-o',exe)
    os.utime(app,None)


def build(work, source, build_id, key, save_mode):
    if not __debug__:
        raise RuntimeError("Для сборки нужны включённые проверки Python")
    from convert import convert_all,builtin
    candidate=work/app.name
    unpacked=work/'unpacked'
    if candidate.exists() or unpacked.exists():
        raise FileExistsError(work)
    prepare(candidate,source,unpacked,build_id,key,save_mode)
    data=candidate/'Contents/Resources/Data'
    convert_all(data)
    builtin(data,unpacked)
    sign(candidate)
    return candidate
