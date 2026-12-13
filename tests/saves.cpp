#include "../tools/save.hpp"
#include <cassert>
#include <iostream>

static const string mainSlot="EasyDeliveryCoSaveData.txt", second="EasyDeliveryCoSaveData_file2.txt";
static void put(const fs::path& path,const string& data) {
    fs::create_directories(path.parent_path());
    std::ofstream(path)<<data;
}
static string get(const fs::path& path) {
    std::ifstream in(path);
    return string(std::istreambuf_iterator<char>(in),{});
}

struct Case {
    fs::path base,mac,steam,store;
    explicit Case(const fs::path& path): base(path),mac(base/"SamC/EasyDeliveryCo"),
        steam(base/"Steam/steamapps/compatdata/3293010/pfx/drive_c/users/steamuser/AppData/LocalLow/SamC/EasyDeliveryCo"),
        store(base/"SamC/EasyDeliveryCo Backups") {}
    fs::path cache(string id) {
        return base/"Steam/userdata"/id/"3293010/ac/WinAppDataLocalLow/SamC/EasyDeliveryCo";
    }
    void marker(string id) { put(steam/"steam_autocloud.vdf","\"accountid\" \""+id+"\""); }
    bool run(std::vector<int> answers={}) {
        SaveSession session(base);
        bool linked=session.prepare([&](auto,auto,auto,auto) {
            assert(!answers.empty());
            int a=answers.front();
            answers.erase(answers.begin());
            return a;
        });
        assert(answers.empty());
        return linked;
    }
    void cancel(std::vector<int> answers={0}) {
        try { run(answers); assert(false); } catch (const Cancelled&) {}
    }
    void blocked() {
        try { run(); assert(false); } catch (const std::exception&) {}
    }
};

int main() {
    auto root=tempDir(fs::temp_directory_path());
    Case a(root/"no Steam");
    a.blocked(); // A Steam build must not create a local profile.
    assert(!fs::exists(a.mac));
    auto local=a.base/"SamC/EasyDeliveryCo Local";
    auto backups=a.base/"SamC/EasyDeliveryCo Local Backups";
    {
        SaveSession isolated(a.base,true);
        assert(!isolated.prepare({}) && fs::is_directory(local));
        put(local/mainSlot,"local only");
        isolated.checkpoint();
    }
    assert(get(backups/digest(local/mainSlot)/mainSlot)=="local only");
    put(a.mac/mainSlot,"new"); // pre-existing profile from older releases
    a.marker("1");
    a.cancel();
    assert(!fs::is_symlink(a.mac) && !fs::exists(a.steam/mainSlot));
    assert(a.run({1}) && get(a.steam/mainSlot)=="new" && fs::is_symlink(a.mac));
    assert(a.run());
    put(a.steam/mainSlot,"changed");
    assert(get(a.mac/mainSlot)=="changed");
    {
        SaveSession isolated(a.base,true);
        assert(!isolated.prepare({}));
        assert(get(local/mainSlot)=="local only");
        put(local/mainSlot,"local session");
        isolated.checkpoint();
        assert(get(a.steam/mainSlot)=="changed" && fs::is_symlink(a.mac));
    }
    fs::remove(local/mainSlot);
    fs::create_hard_link(a.steam/mainSlot,local/mainSlot);
    auto rejectAlias=[&] {
        try {
            SaveSession isolated(a.base,true);
            isolated.prepare({});
            assert(false);
        } catch (const std::exception&) {}
        assert(get(a.steam/mainSlot)=="changed");
    };
    rejectAlias();
    fs::remove(local/mainSlot);
    fs::create_symlink(a.steam/mainSlot,local/mainSlot);
    rejectAlias();
    fs::remove_all(local);
    fs::create_directory_symlink(a.steam,local);
    rejectAlias();
    std::cout<<"mode isolation, aliases, backup, import, repeat launch OK\n";

    Case b(root/"two slots");
    b.marker("1");
    for (auto file:{mainSlot,second}) {
        put(b.mac/file,"Mac");
        put(b.steam/file,"Steam");
    }
    put(b.mac/"Unrelated.dat","intact");
    string h1=digest(b.mac/mainSlot),h2=digest(b.steam/mainSlot);
    b.cancel({2,0});
    assert(get(b.mac/mainSlot)=="Mac" && get(b.steam/mainSlot)=="Steam");
    assert(get(b.store/h1/mainSlot)=="Mac" && get(b.store/h2/mainSlot)=="Steam");
    assert(b.run({2,1}));
    assert(get(b.mac/mainSlot)=="Mac" && get(b.mac/second)=="Steam");
    bool preserved=false;
    for (auto& dir:fs::directory_iterator(b.store))
        if (dir.path().filename().string().find("Mac-")==0)
            preserved=get(dir.path()/"Mac/Unrelated.dat")=="intact";
    assert(preserved);
    std::cout<<"separate choices, backup, cancel before writes, retained folder OK\n";

    Case c(root/"same");
    put(c.steam/mainSlot,"same");
    put(c.mac/mainSlot,"same");
    assert(c.run() && fs::is_symlink(c.mac));
    {
        SaveSession active(c.base);
        assert(active.prepare({}));
        c.blocked();
        put(c.mac/mainSlot,"on exit");
        active.checkpoint();
    }
    fs::rename(c.steam,c.base/"detached");
    c.blocked();
    assert(fs::is_symlink(c.mac));
    assert(get(c.store/digest(c.base/"detached"/mainSlot)/mainSlot)=="on exit");
    std::cout<<"identical profiles, lock, unavailable Steam folder, backup OK\n";

    Case foreign(root/"foreign profile");
    foreign.marker("8");
    put(foreign.steam/mainSlot,"untouched");
    try {
        SaveSession session(foreign.base);
        session.prepare({},"9");
        assert(false);
    } catch (const std::runtime_error& error) {
        assert(string(error.what()).find("другому аккаунту")!=string::npos);
    }
    assert(!fs::exists(foreign.mac) && get(foreign.steam/mainSlot)=="untouched");
    assert(!fs::exists(foreign.store/digest(foreign.steam/mainSlot)));
    {
        SaveSession session(foreign.base);
        assert(session.prepare({},"8"));
    }
    std::cout<<"active Steam account and profile mismatch OK\n";

    Case unmarked(root/"missing marker");
    fs::create_directories(unmarked.steam);
    {
        SaveSession session(unmarked.base);
        assert(session.prepare({},"41"));
        put(unmarked.steam/mainSlot,"mine");
        session.checkpoint();
    }
    assert(get(unmarked.store/"last-steam").find("41\n")==0);
    {
        SaveSession session(unmarked.base);
        try {
            session.prepare([](auto,auto,auto,auto){return 1;},"42");
            assert(false);
        } catch (const std::runtime_error&) {}
    }
    assert(get(unmarked.steam/mainSlot)=="mine");
    fs::remove(unmarked.steam/mainSlot);
    {
        SaveSession session(unmarked.base);
        assert(session.prepare([](auto,auto,auto,auto){return 1;},"42"));
        assert(!fs::exists(unmarked.steam/mainSlot));
    }
    for (const string bad:{"", "garbage", "\"accountid\" \"0\"", "\"accountid\" \"4294967296\""}) {
        put(unmarked.steam/"steam_autocloud.vdf",bad);
        unmarked.blocked();
    }
    Case unclaimed(root/"unclaimed");
    put(unclaimed.steam/mainSlot,"unconfirmed");
    try {
        SaveSession session(unclaimed.base);
        session.prepare([](auto,auto,auto,auto){return 0;},"41");
        assert(false);
    } catch (const Cancelled&) {}
    assert(!fs::exists(unclaimed.mac) && get(unclaimed.steam/mainSlot)=="unconfirmed");
    Case moved(root/"missing directory during import");
    moved.marker("9");
    put(moved.mac/mainSlot,"mac");
    try {
        SaveSession session(moved.base);
        session.prepare([&](auto,auto,auto,auto){
            fs::rename(moved.steam,moved.base/"away");
            fs::create_directories(moved.steam);
            moved.marker("9");
            return 1;
        },"9");
        assert(false);
    } catch(const std::runtime_error&) {}
    assert(get(moved.mac/mainSlot)=="mac" && !fs::exists(moved.steam/mainSlot));
    std::cout<<"unmarked Steam profiles, malformed markers and replaced folders OK\n";

    Case d(root/"account");
    d.marker("1");
    put(d.cache("2")/mainSlot,"other");
    assert(d.run() && !fs::exists(d.mac/mainSlot));
    put(d.cache("1")/mainSlot,"mine");
    d.cancel();
    assert(!fs::exists(d.steam/mainSlot));
    assert(d.run({1}) && get(d.mac/mainSlot)=="mine");
    d.marker("2");
    d.cancel();
    assert(get(d.mac/mainSlot)=="mine");
    fs::remove(d.steam/mainSlot);
    assert(d.run({1,1}) && get(d.mac/mainSlot)=="other");
    assert(get(d.cache("1")/mainSlot)=="mine");
    std::cout<<"account marker change and cache isolation OK\n";

    Case e(root/"race");
    e.marker("7");
    put(e.mac/mainSlot,"local"); put(e.steam/mainSlot,"cloud");
    try {
        SaveSession session(e.base);
        session.prepare([&](auto,auto,auto,auto) { put(e.steam/mainSlot,"race");return 2; });
        assert(false);
    } catch (const std::exception&) {}
    assert(get(e.steam/mainSlot)=="race" && get(e.mac/mainSlot)=="local");
    put(e.mac/mainSlot,"");
    e.blocked();
    Case f(root/"invalid link");
    fs::create_directories(f.mac.parent_path());
    fs::create_directory_symlink(root/"unexpected",f.mac);
    f.blocked();
    assert(fs::read_symlink(f.mac)==root/"unexpected");
    Case g(root/"no prior index");
    fs::create_directories(g.mac.parent_path());
    fs::create_directory_symlink(g.steam,g.mac);
    g.blocked();
    assert(fs::is_symlink(g.mac));
    Case h(root/"Steam first");
    put(h.steam/mainSlot,"original");
    assert(h.run() && get(h.mac/mainSlot)=="original");
    put(h.store/digest(h.mac/mainSlot)/mainSlot,"broken backup");
    h.blocked();
    assert(get(h.steam/mainSlot)=="original");
    std::cout<<"concurrent changes, invalid files, unexpected links, fresh and corrupt profiles OK\n";
    fs::remove_all(root);
}
