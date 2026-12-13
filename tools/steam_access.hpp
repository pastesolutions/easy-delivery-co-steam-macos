#pragma once
#include <cstdint>
#include <dlfcn.h>
#include <stdexcept>
#include <string>

namespace edc {
constexpr std::uint32_t appId = 3293010;

struct SteamError : std::runtime_error {
    using std::runtime_error::runtime_error;
};

// The native library comes from this app's signed Steamworks.NET plugin.
// Use the flat ABI so the builder needs no separately installed SDK headers.
class SteamAccess {
    void* library = nullptr;
    void (*shutdown)() = nullptr;
    bool initialized = false;

    template<class T> T symbol(const char* name) const {
        auto p = reinterpret_cast<T>(dlsym(library, name));
        if (!p) throw SteamError("Версия Steamworks несовместима. Повторите сборку с подходящими компонентами.");
        return p;
    }

public:
    SteamAccess() {
        library = dlopen("../PlugIns/steam_api.bundle/Contents/MacOS/libsteam_api.dylib",
                         RTLD_NOW | RTLD_LOCAL);
        if (!library) throw SteamError("Не удалось загрузить Steamworks из приложения. Проверьте сборку.");
    }
    SteamAccess(const SteamAccess&) = delete;
    ~SteamAccess() {
        // Release the preflight session before Unity initializes Steamworks.NET.
        if (initialized) shutdown();
        dlclose(library);
    }

    std::string check() {
        constexpr auto stopped = "Запустите Steam, войдите в аккаунт и снова откройте игру.";
        if (!symbol<bool(*)()>("SteamAPI_IsSteamRunning")()) throw SteamError(stopped);
        if (!initialized) {
            shutdown = symbol<void(*)()>("SteamAPI_Shutdown");
            char details[1024] = {};
            const int result = symbol<int(*)(char*)>("SteamAPI_InitFlat")(details);
            if (result == 2) throw SteamError(stopped);
            if (result == 3) throw SteamError("Обновите клиент Steam и снова откройте игру.");
            if (result != 0)
                throw SteamError("Steam не подтвердил доступ. Проверьте вход в аккаунт и наличие Easy Delivery Co. в библиотеке.");
            initialized = true;
        }

        using Interface = void* (*)();
        auto utils = symbol<Interface>("SteamAPI_SteamUtils_v010")();
        auto user = symbol<Interface>("SteamAPI_SteamUser_v023")();
        auto apps = symbol<Interface>("SteamAPI_SteamApps_v008")();
        if (!utils || !user || !apps)
            throw SteamError("Steamworks недоступен. Перезапустите Steam и повторите попытку.");
        if (symbol<std::uint32_t(*)(void*)>("SteamAPI_ISteamUtils_GetAppID")(utils) != appId)
            throw SteamError("Steam определил другую игру. Запустите Easy Delivery Co. из её библиотеки.");
        const auto id = symbol<std::uint64_t(*)(void*)>("SteamAPI_ISteamUser_GetSteamID")(user);
        const auto account = static_cast<std::uint32_t>(id);
        if (!account || ((id >> 52) & 15) != 1)
            throw SteamError("Войдите в личный аккаунт Steam и снова откройте игру.");
        if (!symbol<bool(*)(void*)>("SteamAPI_ISteamApps_BIsSubscribed")(apps))
            throw SteamError("У активного аккаунта нет действующей лицензии на Easy Delivery Co. Проверьте доступ к игре в Steam.");
        return std::to_string(account);
    }
};
}
