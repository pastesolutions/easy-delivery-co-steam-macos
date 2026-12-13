// Simulate client responses in this test executable only, without Steam or a profile.
#include <cassert>
#include <cstdint>
#include <dlfcn.h>
#include <iostream>
#include <string>

namespace {
struct State {
    bool running=true, licensed=true, user=true;
    int result=0, init=0, shutdown=0, closed=0;
    std::uint32_t app=3293010;
    std::uint64_t id=(1ULL<<56)|(1ULL<<52)|(1ULL<<32)|42;
} state;
void* library(const char*,int) { return &state; }
int closeLibrary(void*) { ++state.closed; return 0; }
void* lookup(void*,const char* name) {
    std::string key(name);
    if (key=="SteamAPI_IsSteamRunning") return reinterpret_cast<void*>(+[]{return state.running;});
    if (key=="SteamAPI_InitFlat") return reinterpret_cast<void*>(+[](char*){++state.init;return state.result;});
    if (key=="SteamAPI_Shutdown") return reinterpret_cast<void*>(+[]{++state.shutdown;});
    if (key=="SteamAPI_SteamUser_v023") return reinterpret_cast<void*>(+[]()->void*{return state.user?&state:nullptr;});
    if (key=="SteamAPI_SteamApps_v008" || key=="SteamAPI_SteamUtils_v010")
        return reinterpret_cast<void*>(+[]()->void*{return &state;});
    if (key=="SteamAPI_ISteamUtils_GetAppID") return reinterpret_cast<void*>(+[](void*){return state.app;});
    if (key=="SteamAPI_ISteamUser_GetSteamID") return reinterpret_cast<void*>(+[](void*){return state.id;});
    if (key=="SteamAPI_ISteamApps_BIsSubscribed") return reinterpret_cast<void*>(+[](void*){return state.licensed;});
    return nullptr;
}
}
#define dlopen libraryForTest
#define dlsym lookup
#define dlclose closeLibrary
static void* libraryForTest(const char* path,int flags) { return library(path,flags); }
#include "../tools/steam_access.hpp"
#undef dlopen
#undef dlsym
#undef dlclose

static void denied(const char* reason) {
    try {
        edc::SteamAccess access;
        access.check();
        assert(false);
    } catch (const edc::SteamError& e) {
        assert(std::string(e.what()).find(reason)!=std::string::npos);
    }
    assert(state.closed==1 && state.init==int(state.running));
    assert(state.shutdown==int(state.running && !state.result));
    state={};
}

int main() {
    state.running=false; denied("Запустите Steam");
    state.result=1; denied("не подтвердил доступ");
    state.result=2; denied("Запустите Steam");
    state.result=3; denied("Обновите клиент");
    state.app=1; denied("другую игру");
    state.user=false; denied("недоступен");
    state.id=0; denied("Войдите");
    state.licensed=false; denied("лицензии");
    {
        edc::SteamAccess access;
        assert(access.check()=="42");
        state.licensed=false;
        try { access.check(); assert(false); } catch (const edc::SteamError&) {}
        assert(state.init==1);
    }
    assert(state.shutdown==1 && state.closed==1);
    std::cout<<"Steam preflight, client errors, app, account, license and recheck OK\n";
}
