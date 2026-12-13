// Feed macOS Steam Controllers to Unity's Input System when Unity misses them.
// This targets the Mono runtime and GamepadState layout of build 24063168.
#import <Cocoa/Cocoa.h>
#import <GameController/GameController.h>
#include <mach-o/dyld.h>
#include <dlfcn.h>
#include <cstring>
#include <cstdint>
#include <cmath>

namespace {
using Ptr=void*;
struct State {
    uint32_t buttons;
    float lx, ly, rx, ry, lt, rt;
};
#pragma pack(push,4)
struct Event {
    uint32_t type=0x53544154; // STAT
    uint16_t size=sizeof(Event), device;
    double time;
    uint32_t id=0, format=0x47504144; // GPAD
    State state;
};
#pragma pack(pop)
static_assert(sizeof(Event)==52);
State readPad(GCExtendedGamepad *g) {
    auto l=g.leftThumbstick, r=g.rightThumbstick;
    State s={0,l.xAxis.value,l.yAxis.value,r.xAxis.value,r.yAxis.value,
             g.leftTrigger.value,g.rightTrigger.value};
    GCControllerButtonInput *buttons[]={g.dpad.up,g.dpad.down,g.dpad.left,g.dpad.right,
        g.buttonY,g.buttonB,g.buttonA,g.buttonX,g.leftThumbstickButton,g.rightThumbstickButton,
        g.leftShoulder,g.rightShoulder,g.buttonMenu,g.buttonOptions};
    for(int i=0;i<14;i++)if(buttons[i].pressed)s.buttons|=1u<<i;
    return s;
}
struct Bridge {
    Ptr (*image)(const char*);
    Ptr (*find)(Ptr,const char*,const char*);
    Ptr (*method)(Ptr,const char*,int);
    Ptr (*invoke)(Ptr,Ptr,Ptr*,Ptr*);
    Ptr (*domain)();
    Ptr (*stringNew)(Ptr,const char*);
    Ptr (*unbox)(Ptr);
    uint32_t (*retain)(Ptr,int);
    Ptr (*target)(uint32_t);
    void (*release)(uint32_t);
    Ptr current,add,remove,clock,getId,queue;
    bool ready=false,failed=false,reported=false;
    uint32_t handle=0;
    uint16_t device=0;
    State last={};
    bool bind(){
        static Ptr mono=nullptr;
        if(!mono)for(unsigned j=0;j<_dyld_image_count();j++){
            auto path=_dyld_get_image_name(j);
            if(path&&strstr(path,"/libmonobdwgc-2.0.dylib")){
                mono=dlopen(path,RTLD_NOW|RTLD_NOLOAD);break;
            }
        }
        if(!mono)return false;
#define LOAD(dst,func) dst=reinterpret_cast<decltype(dst)>(dlsym(mono,"mono_" #func));if(!dst)return false
        LOAD(image,image_loaded); LOAD(find,class_from_name);
        LOAD(method,class_get_method_from_name); LOAD(invoke,runtime_invoke);
        LOAD(domain,domain_get); LOAD(stringNew,string_new); LOAD(unbox,object_unbox);
        LOAD(retain,gchandle_new); LOAD(target,gchandle_get_target); LOAD(release,gchandle_free);
#undef LOAD
        Ptr img=image("Unity.InputSystem"),low=image("UnityEngine.InputModule");
        if(!img||!low||!domain())return false;
        auto sys=find(img,"UnityEngine.InputSystem","InputSystem");
        auto pad=find(img,"UnityEngine.InputSystem","Gamepad");
        auto dev=find(img,"UnityEngine.InputSystem","InputDevice");
        auto native=find(low,"UnityEngineInternal.Input","NativeInputSystem");
        if(!sys||!pad||!dev||!native)return false;
        current=method(pad,"get_current",0);
        add=method(sys,"AddDevice",3); remove=method(sys,"RemoveDevice",1);
        getId=method(dev,"get_deviceId",0); clock=method(native,"get_currentTime",0);
        // First overload in this version takes InputEventPtr (one native pointer).
        queue=method(sys,"QueueEvent",1);
        return ready=current&&add&&remove&&getId&&clock&&queue;
    }
    Ptr call(Ptr fn,Ptr self=nullptr,Ptr *args=nullptr){
        Ptr error=nullptr;
        Ptr value=invoke(fn,self,args,&error);
        if(error){failed=true;NSLog(@"EDC: Unity input call failed");return nullptr;}
        return value;
    }
    void tick(GCExtendedGamepad *g){
        if(failed||(!handle&&!g)||(!ready&&!bind()))return;
        if(!g){
            Ptr args[]={target(handle)};
            if(args[0])call(remove,nullptr,args);
            release(handle); handle=0; last={};reported=false;
            return;
        }
        if(!handle){
            if(call(current)||failed)return;
            Ptr args[]={stringNew(domain(),"Gamepad"),stringNew(domain(),"SteamController"),nullptr};
            auto pad=call(add,nullptr,args);
            if(!pad){failed=true;return;}
            handle=retain(pad,0);
            auto value=call(getId,pad);
            if(!value){failed=true;return;}
            int id=*static_cast<int*>(unbox(value));
            if(id<=0||id>65535){failed=true;return;}
            device=static_cast<uint16_t>(id);
            NSLog(@"EDC: Steam Controller connected to Unity as Gamepad %d",id);
        }
        State s=readPad(g);
        if(!memcmp(&last,&s,sizeof(s)))return;
        auto now=call(clock);
        if(!now)return;
        Event event;
        event.device=device;
        event.time=*static_cast<double*>(unbox(now));
        event.state=s;
        Ptr ptr=&event,args[]={&ptr};
        call(queue,nullptr,args);
        if(!failed&&!reported&&s.buttons){
            NSLog(@"EDC: first controller button event queued");reported=true;
        }
        last=s;
    }
};
static Bridge bridge;
static bool stopping;
void update(){
    if(stopping||bridge.failed)return;
    @autoreleasepool {
        GCExtendedGamepad *pad=nil;
        for(GCController *c in GCController.controllers){
            if(([c.vendorName containsString:@"Steam Controller"]||
                [c.productCategory isEqualToString:@"Steam Controller"])&&c.extendedGamepad){
                pad=c.extendedGamepad;break;
            }
        }
        bridge.tick(pad);
        uint64_t ms=pad&&bridge.handle?8:500;
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW,static_cast<int64_t>(ms*NSEC_PER_MSEC)),dispatch_get_main_queue(),^{update();});
    }
}
}
// Inspect only the in-process Steamworks API after the game's initialization.
static void logOverlay(){
    bool renderer=false;
    for(unsigned j=0;j<_dyld_image_count();j++){
        auto path=_dyld_get_image_name(j);
        if(path&&strstr(path,"/gameoverlayrenderer.dylib"))renderer=true;
    }
    NSLog(@"EDC: Steam renderer staged %d loaded %d",int(!!getenv("STEAM_DYLD_INSERT_LIBRARIES")),int(renderer));
    for(unsigned j=0;j<_dyld_image_count();j++){
        auto path=_dyld_get_image_name(j);
        if(!path||!strstr(path,"/libsteam_api.dylib"))continue;
        auto h=dlopen(path,RTLD_NOW|RTLD_NOLOAD);
        if(!h)return;
        auto utils=reinterpret_cast<void*(*)()>(dlsym(h,"SteamAPI_SteamUtils_v010"));
        auto status=reinterpret_cast<bool(*)(void*)>(dlsym(h,"SteamAPI_ISteamUtils_IsOverlayEnabled"));
        auto api=utils?utils():nullptr;
        if(api&&status)NSLog(@"EDC: Steam overlay enabled = %d",int(status(api)));
        dlclose(h);
        return;
    }
}
void installPad(){
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW,15*NSEC_PER_SEC),dispatch_get_main_queue(),^{
        if(!stopping)logOverlay();
    });
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW,2*NSEC_PER_SEC),dispatch_get_main_queue(),^{
        if(stopping)return;
        [[NSNotificationCenter defaultCenter] addObserverForName:NSApplicationWillTerminateNotification object:nil queue:nil usingBlock:^(NSNotification*){stopping=true;}];
        auto path=[NSBundle.mainBundle pathForResource:@"PlayerIcon" ofType:@"icns"];
        if(path)NSApp.applicationIconImage=[[NSImage alloc] initWithContentsOfFile:path];
        update();
    });
}
