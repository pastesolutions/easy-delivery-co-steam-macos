#pragma once
#include <CommonCrypto/CommonDigest.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <unistd.h>
#include <cstdio>
#include <cstdlib>
#include <ctime>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iomanip>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace fs = std::filesystem;
using std::string;
using Slots = std::map<string, string>;
using Ask = std::function<int(const string&,const string&,const string&,const string&)>;
struct Cancelled {};

static string digest(const fs::path& path) {
    if (fs::is_symlink(path) || !fs::is_regular_file(path) || !fs::file_size(path) ||
        fs::file_size(path)>16*1024*1024)
        throw std::runtime_error("Проверьте файл сохранения " + path.string());
    std::ifstream in(path, std::ios::binary);
    if (!in) throw std::runtime_error("Не удалось открыть " + path.string());
    string bytes((std::istreambuf_iterator<char>(in)), {});
    if (in.bad() || bytes.size()!=fs::file_size(path))
        throw std::runtime_error("Ошибка чтения " + path.string());
    unsigned char hash[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256(bytes.data(),static_cast<CC_LONG>(bytes.size()),hash);
    std::ostringstream s;
    for (auto v:hash) s << std::hex << std::setfill('0') << std::setw(2) << int(v);
    return s.str();
}

static bool slotName(const string& s) {
    return s=="EasyDeliveryCoSaveData.txt" || s=="EasyDeliveryCoSaveData_file2.txt" ||
           s=="EasyDeliveryCoSaveData_file3.txt" || s=="EasyDeliveryCoSaveData_Experimental.txt";
}

static Slots inspect(const fs::path& dir) {
    Slots files;
    if (fs::is_symlink(dir)) throw std::runtime_error("Неожиданная ссылка " + dir.string());
    if (!fs::exists(dir)) return files;
    for (const auto& item:fs::directory_iterator(dir)) {
        auto path=item.path();
        if (slotName(path.filename().string())) files[path.filename().string()]=digest(path);
        else if (path.extension()==".txt" && path.filename().string().find("EasyDeliveryCoSaveData")==0)
            throw std::runtime_error("Неизвестный слот " + path.string());
    }
    return files;
}

static bool validAccount(const string& id) {
    return !id.empty() && id.front()!='0' && id.size()<=10 &&
           id.find_first_not_of("0123456789")==string::npos &&
           (id.size()<10 || id<="4294967295");
}

static string accountAt(const fs::path& folder) {
    const auto path=folder/"steam_autocloud.vdf";
    const auto status=fs::symlink_status(path);
    if (!fs::exists(status)) return {};
    if (fs::is_regular_file(status) && fs::file_size(path)<=65536) {
        std::ifstream marker(path);
        string key,id;
        while (marker>>key) {
            if (key!="\"accountid\"") continue;
            if (marker>>std::quoted(id) && validAccount(id)) return id;
            break;
        }
    }
    throw std::runtime_error("Не удалось прочитать владельца сохранений Steam. Дождитесь синхронизации и повторите запуск.");
}

static string stamp(const fs::path& f) {
    struct stat s{};
    if (stat(f.c_str(),&s)) throw std::runtime_error("Файл исчез " + f.string());
    char date[48]={};
    std::tm t{};
    localtime_r(&s.st_mtime,&t);
    std::strftime(date,sizeof(date),"%d.%m.%Y %H:%M:%S",&t);
    return string(date)+" · "+std::to_string(s.st_size)+" Б";
}

static fs::path tempDir(const fs::path& dir) {
    string pattern=(dir/".edc-XXXXXX").string();
    if (!mkdtemp(pattern.data())) throw std::runtime_error("Нет доступа к " + dir.string());
    return pattern;
}

static void exchange(const fs::path& a,const fs::path& b,unsigned flags) {
    if (renamex_np(a.c_str(),b.c_str(),flags))
        throw std::system_error(errno,std::generic_category(),"Не удалось переключить профиль");
}

// Take a lock before reading either profile. Unity keeps it until process exit.
class SaveSession {
    fs::path steam, local, cloud, backups;
    int lock=-1;
    const bool isolated;
    bool tracking=false;
    // Keep the observed marker separate from the verified account used for backups.
    string marker, owner;
    struct stat cloudDir{};

    bool sameCloud() const {
        struct stat now{};
        return !lstat(cloud.c_str(),&now) && S_ISDIR(now.st_mode) &&
               now.st_dev==cloudDir.st_dev && now.st_ino==cloudDir.st_ino &&
               accountAt(cloud)==marker;
    }
    struct Change { string file, hash; bool replace; };

    void backup(const fs::path& src,const Slots& files) const {
        for (const auto& [name,sha]:files) {
            auto out=backups/sha/name;
            if (fs::is_symlink(out.parent_path()) || fs::is_symlink(out))
                throw std::runtime_error("Неожиданная ссылка в резервных копиях.");
            fs::create_directories(out.parent_path());
            if (!fs::exists(out)) {
                auto tmp=tempDir(backups);
                fs::copy_file(src/name,tmp/name);
                if (digest(tmp/name)!=sha) throw std::runtime_error("Копия не совпала с оригиналом.");
                fs::last_write_time(tmp/name,fs::last_write_time(src/name));
                exchange(tmp/name,out,RENAME_EXCL);
                fs::remove(tmp);
            }
            if (fs::hard_link_count(out)!=1 || digest(out)!=sha) throw std::runtime_error("Повреждена копия " + out.string());
        }
    }

    // The index belongs to the last account that attached this folder.
    void remember(const Slots& files) const {
        auto tmp=tempDir(backups);
        std::ofstream out(tmp/"index");
        out << (owner.empty() ? "-" : owner) << '\n';
        for (const auto& [name,hash]:files) out << hash << ' ' << name << '\n';
        out.close();
        if (!out) throw std::runtime_error("Ошибка записи списка копий.");
        fs::rename(tmp/"index",backups/"last-steam");
        fs::remove(tmp);
    }

    Slots previous(string& id) const {
        Slots files;
        auto index=backups/"last-steam";
        auto status=fs::symlink_status(index);
        if (!fs::exists(status)) return files;
        if (!fs::is_regular_file(status) || fs::file_size(index)>4096)
            throw std::runtime_error("Не удалось проверить список резервных копий.");
        std::ifstream list(index);
        if (!(list>>id)) throw std::runtime_error("Пустой список резервных копий.");
        if (id=="-") id.clear();
        else if (!validAccount(id))
            throw std::runtime_error("Не удалось проверить владельца копии.");
        string sha,name;
        while (list>>sha) {
            if (!(list>>name) || files.count(name) || !slotName(name) || sha.size()!=64 ||
                sha.find_first_not_of("0123456789abcdef")!=string::npos)
                throw std::runtime_error("Повреждён список резервных копий.");
            files[name]=sha;
        }
        return files;
    }

    void commit(const std::vector<Change>& pending,const Slots& remote,bool linked,bool hasLocal) {
        auto tmp=tempDir(backups);
        auto link=tmp/"Mac";
        if (!linked) fs::create_directory_symlink(cloud,link);
        size_t done=0;
        try {
            for (const auto& c:pending) {
                fs::copy_file(backups/c.hash/c.file,tmp/c.file);
                if (digest(tmp/c.file)!=c.hash) throw std::runtime_error("Ошибка переноса сохранения.");
            }
            if (!sameCloud() || inspect(cloud)!=remote)
                throw std::runtime_error("Steam обновил профиль. Запустите игру ещё раз.");
            for (const auto& c:pending) {
                exchange(tmp/c.file,cloud/c.file,c.replace?RENAME_SWAP:RENAME_EXCL);
                ++done;
                if (c.replace && digest(tmp/c.file)!=remote.at(c.file))
                    throw std::runtime_error("Сохранение изменилось при переносе.");
            }
            if (!linked) exchange(link,local,hasLocal?RENAME_SWAP:RENAME_EXCL);
        } catch (...) {
            while (done) {
                const auto& c=pending[--done];
                if (c.replace) exchange(tmp/c.file,cloud/c.file,RENAME_SWAP);
                else exchange(cloud/c.file,tmp/c.file,RENAME_EXCL);
            }
            throw;
        }
        // Keep any pre-existing Mac directory intact, including unrelated user files.
        std::error_code ec;
        for (const auto& c:pending) if (c.replace) fs::remove(tmp/c.file,ec);
        if (!linked && hasLocal) fs::rename(tmp,backups/("Mac-"+tmp.filename().string().substr(5)),ec);
        else fs::remove(tmp,ec);
    }

public:
    explicit SaveSession(const fs::path& support, bool localOnly=false):
        steam(support/"Steam"),
        local(support/(localOnly?"SamC/EasyDeliveryCo Local":"SamC/EasyDeliveryCo")),
        cloud(steam/"steamapps/compatdata/3293010/pfx/drive_c/users/steamuser/AppData/LocalLow/SamC/EasyDeliveryCo"),
        backups(support/(localOnly?"SamC/EasyDeliveryCo Local Backups":"SamC/EasyDeliveryCo Backups")),
        isolated(localOnly) {}
    SaveSession(const SaveSession&)=delete;
    ~SaveSession() { if (lock>=0) close(lock); }

    bool prepare(const Ask& ask, const string& activeAccount={}) {
        if (fs::is_symlink(local.parent_path()) || (isolated && fs::is_symlink(local)))
            throw std::runtime_error("Локальная папка не должна быть ссылкой.");
        if (fs::is_symlink(backups)) throw std::runtime_error("Неожиданная ссылка в папке копий.");
        fs::create_directories(backups);
        lock=open((backups/".profile.lock").c_str(),O_CREAT|O_RDWR|O_CLOEXEC|O_NOFOLLOW,0600);
        if (lock<0) throw std::runtime_error("Нет доступа к папке копий.");
        if (flock(lock,LOCK_EX|LOCK_NB)) throw std::runtime_error("Закройте другую копию игры.");
        // Local builds never consult compatdata, the Auto-Cloud marker or Steam caches.
        if (isolated) {
            fs::create_directories(local);
            const auto files=inspect(local);
            for (const auto& entry:files) {
                if (fs::hard_link_count(local/entry.first)!=1)
                    throw std::runtime_error("Локальный слот связан с другим файлом.");
            }
            backup(local,files);
            return false;
        }
        const bool linked=fs::is_symlink(local);
        if (linked && fs::read_symlink(local)!=cloud)
            throw std::runtime_error("Неизвестная ссылка " + local.string());
        if (fs::is_symlink(cloud) || (fs::exists(cloud) && !fs::is_directory(cloud)))
            throw std::runtime_error("Проверьте папку Steam " + cloud.string());
        if (!fs::is_directory(cloud))
            throw std::runtime_error("Нет папки сохранений Steam. Запустите Windows-версию через Steam или соберите игру с локальными сохранениями.");
        if (lstat(cloud.c_str(),&cloudDir) || !S_ISDIR(cloudDir.st_mode))
            throw std::runtime_error("Папка Steam изменилась. Повторите запуск.");
        marker=accountAt(cloud);
        owner=marker.empty()?activeAccount:marker;
        if (!activeAccount.empty() && owner!=activeAccount)
            throw std::runtime_error("Папка сохранений принадлежит другому аккаунту Steam. Проверьте аккаунт и дождитесь синхронизации Steam Cloud.");
        const bool hasLocal=!linked && fs::exists(local);
        const auto mac=hasLocal?inspect(local):Slots{};
        const auto remote=inspect(cloud);
        string lastId;
        auto last=previous(lastId);
        if (marker.empty() && !activeAccount.empty() && !remote.empty()) {
            if (!lastId.empty() && lastId!=activeAccount)
                throw std::runtime_error("Сохранения другого аккаунта без метки Steam. Дождитесь синхронизации в библиотеке Steam.");
            if (lastId.empty() && ask("Неизвестный владелец сохранений",
                    "Steam не указал владельца файлов. Открыть их с текущим аккаунтом № "+activeAccount+"?",
                    "Открыть","")!=1) throw Cancelled{};
        }
        backup(local,mac);
        backup(cloud,remote);
        const string label=owner.empty()?"Steam (аккаунт неизвестен)":"Steam № "+owner;
        if (linked && !lastId.empty() && owner!=lastId &&
            ask("Изменился профиль Steam","Ранее — "+lastId+". Сейчас — "+label+
                ".\nПроверьте аккаунт и синхронизацию.","Открыть текущий профиль","")!=1)
            throw Cancelled{};
        std::vector<Change> pending;
        // Never consult another account's cache or silently resurrect deleted slots.
        auto cache=steam/"userdata"/owner/"3293010/ac/WinAppDataLocalLow/SamC/EasyDeliveryCo";
        Slots cached;
        if (!marker.empty() && remote.empty() && mac.empty()) {
            cached=inspect(cache);
            if (!cached.empty()) {
                backup(cache,cached);
                int choice=ask("Папка Steam пуста",label+"\nНайдена копия в кэше Steam. Восстановить её?",
                               "Восстановить","Начать заново");
                if (!choice) throw Cancelled{};
                if (choice==1) for (const auto& [name,hash]:cached) pending.push_back({name,hash,false});
            }
        }
        if (linked && !owner.empty() && remote.empty() && cached.empty() && !last.empty() && owner==lastId) {
            int choice=ask("В папке Steam нет сохранений",label+"\nПроверьте синхронизацию. Можно вернуть предыдущую копию.",
                           "Восстановить","Начать заново");
            if (!choice) throw Cancelled{};
            if (choice==1) for (const auto& [name,hash]:last) pending.push_back({name,hash,false});
        }
        for (const auto& [name,hash]:mac) {
            auto other=remote.find(name);
            if (other!=remote.end() && other->second==hash) continue;
            const bool conflict=other!=remote.end();
            string info=name+"\nMac — "+stamp(local/name)+"\n"+label+" — "+
                        (conflict?stamp(cloud/name):"слот пуст")+
                        "\n\nКопии сохранены. Выбранный вариант будет общим для обоих способов запуска.";
            int choice=ask(conflict?"Какую версию оставить?":"Перенести слот с Mac в Steam?",
                           info,conflict?"Оставить Steam":"Перенести в Steam",conflict?"Заменить версией Mac":"");
            if (!choice) throw Cancelled{};
            if (!conflict || choice==2) pending.push_back({name,hash,conflict});
        }
        if (linked!=fs::is_symlink(local) || (linked && fs::read_symlink(local)!=cloud) ||
            (!linked && (hasLocal!=fs::exists(local) || inspect(local)!=mac)))
            throw std::runtime_error("Профиль Mac изменился. Повторите запуск.");
        if (!sameCloud() || inspect(cloud)!=remote)
            throw std::runtime_error("Профиль Steam изменился. Повторите запуск.");
        if (!linked || !pending.empty()) commit(pending,remote,linked,hasLocal);
        tracking=true;
        checkpoint();
        return true;
    }

    void checkpoint() const {
        if (!tracking) {
            if (!fs::is_symlink(local) && fs::is_directory(local)) backup(local,inspect(local));
            return;
        }
        if (!sameCloud()) return;
        auto files=inspect(cloud);
        backup(cloud,files);
        remember(files);
    }
};
