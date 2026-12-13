#include "save.hpp"
#ifndef EDC_LOCAL_SAVES
#error "Select the save mode at build time"
#endif
#if !EDC_LOCAL_SAVES
#include "steam_access.hpp"
#endif
constexpr bool localOnly=EDC_LOCAL_SAVES!=0;
#include <CoreFoundation/CoreFoundation.h>
#include <cstdlib>
#include <vector>
#include <cstdio>
#include <mach-o/dyld.h>
#include <unistd.h>
#include <limits.h>
#include <libgen.h>
#include <dlfcn.h>
// Only use Valve's renderer staged by Steam for this game, in our own process.
static void steamOverlay(){
    const char* staged=getenv("STEAM_DYLD_INSERT_LIBRARIES");
    if(!staged||!*staged||!getenv("HOME"))return;
    auto renderer=fs::path(getenv("HOME"))/"Library/Application Support/Steam/Steam.AppBundle/Steam/Contents/MacOS/gameoverlayrenderer.dylib";
    std::error_code ec;
    std::istringstream paths(staged);
    std::string path;
    while(std::getline(paths,path,':')){
        if(!fs::equivalent(path,renderer,ec))continue;
        for(uint32_t i=0;i<_dyld_image_count();i++){
            auto image=_dyld_get_image_name(i);
            if(image && fs::equivalent(image,renderer,ec))return;
        }
        if(!dlopen(renderer.c_str(),RTLD_NOW|RTLD_GLOBAL))
            fprintf(stderr,"Steam overlay: %s\n",dlerror());
        return;
    }
}
// Keep cancellation as the default. A dismissed or failed dialog never imports data.
static int askSave(const string& title,const string& body,const string& first,const string& second) {
    auto cf=[](const string& text) {
        return CFStringCreateWithCString(nullptr,text.c_str(),kCFStringEncodingUTF8);
    };
    auto t=cf(title), b=cf(body), one=cf(first), two=second.empty()?nullptr:cf(second);
    CFOptionFlags answer=kCFUserNotificationDefaultResponse;
    SInt32 status=CFUserNotificationDisplayAlert(0,kCFUserNotificationCautionAlertLevel,
        nullptr,nullptr,nullptr,t,b,CFSTR("Отмена"),one,two,&answer);
    for (auto v:{t,b,one,two}) if (v) CFRelease(v);
    if (status) return 0;
    if (answer==kCFUserNotificationAlternateResponse) return 1;
    if (!second.empty() && answer==kCFUserNotificationOtherResponse) return 2;
    return 0;
}

extern void installPad();
extern int PlayerMain(int, const char**);
int main(int argc, const char **argv) {
    char executable[PATH_MAX];
    uint32_t size=sizeof(executable);
    if (_NSGetExecutablePath(executable,&size) || chdir(dirname(executable))) return 1;
    const bool fromSteam=argc>1 && std::string(argv[1])=="--edc-steam";
    const bool staged=getenv("STEAM_DYLD_INSERT_LIBRARIES")!=nullptr;
    setenv("SteamAppId","3293010",1);
    // Keep the shortcut's SteamGameId for Steam Input and the overlay.
    setenv("SteamGameId","3293010",fromSteam||!staged);
    try {
        if (!getenv("HOME") || !*getenv("HOME")) throw std::runtime_error("HOME is unset");
        std::ifstream info("../Resources/Data/app.info",std::ios::binary);
        const string profile((std::istreambuf_iterator<char>(info)),{});
        if (profile!=(localOnly?"SamC\nEasyDeliveryCo Local":"SamC\nEasyDeliveryCo"))
            throw std::runtime_error("Настройки сохранений не совпадают с приложением. Повторите сборку.");
#if !EDC_LOCAL_SAVES
        edc::SteamAccess access;
        const auto account=access.check();
#endif
        static SaveSession session(fs::path(getenv("HOME"))/"Library/Application Support",localOnly);
#if EDC_LOCAL_SAVES
        session.prepare(askSave);
#else
        session.prepare([&](const string& title,const string& body,const string& first,const string& second) {
            int choice=askSave(title,body,first,second);
            if (choice && access.check()!=account)
                throw edc::SteamError("Аккаунт Steam изменился. Откройте игру заново.");
            return choice;
        },account);
#endif
        std::atexit([] {
            try { session.checkpoint(); }
            catch(const std::exception& e) { fprintf(stderr,"EDC backup: %s\n",e.what()); }
        });
        fprintf(stderr,"EDC: launch=%s profile=%s\n",fromSteam?"library":(staged?"shortcut":"direct"),
                localOnly?"EDC_SAVE_MODE=local":"EDC_SAVE_MODE=steam");
    }
    catch(const Cancelled&) { return 0; }
    catch(const std::exception& e) {
        auto msg=CFStringCreateWithCString(nullptr,e.what(),kCFStringEncodingUTF8);
        CFUserNotificationDisplayAlert(0,kCFUserNotificationStopAlertLevel,nullptr,nullptr,nullptr,
            CFSTR("Easy Delivery Co. Запуск остановлен"),msg,CFSTR("OK"),nullptr,nullptr,nullptr);
        if(msg) CFRelease(msg);
        return 2;
    }
    if (staged) steamOverlay();
    installPad();
    // Steam appends the original Windows launch command. Never pass it to Unity.
    if(fromSteam)argc=1;
    std::vector<const char*> args(argv,argv+argc);
    std::error_code ec;
    if(!fs::exists(fs::path(getenv("HOME"))/"Library/Preferences"/
                   (localOnly?"local.SamC.EasyDeliveryCo.local.plist":"local.SamC.EasyDeliveryCo.plist"),ec) && !ec)
        args.insert(args.end(), {"-screen-fullscreen","0","-screen-width","1152","-screen-height","720"});
    args.insert(args.end(), {"-force-metal","--burst-disable-compilation",nullptr});
    return PlayerMain(int(args.size()-1),args.data());
}
