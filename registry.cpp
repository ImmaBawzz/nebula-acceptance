#include "PluginAPI.h"
#include <iostream>
using namespace nebula;
struct Module final : IModule {
    std::string name;
    int tick = 0;
    Module(std::string s): name(s) {}
    std::string GetName() const override { return name; }
    bool OnRegister() override { return true; }
    void OnUpdate(float dt) override { tick++; }
    void OnShutdown() override { tick = 0; }
};
int main() {
    auto &r = PluginRegistry::Instance();
    if (!r.CreateAllModules().empty()) return 1;
    for (auto id : {"one", "two"})
        r.RegisterFactory([id]{return std::make_shared<Module>(id);});
    auto a = r.CreateAllModules(), b = r.CreateAllModules();
    if (a.size()!=2 || b.size()!=2 || a[0]==b[0] || a[1]==b[1]) return 2;
    if (a[0]->GetName()!="one" || a[1]->GetName()!="two") return 3;
    a[0]->OnUpdate(0.1f);
    if (static_cast<Module&>(*b[0]).tick != 0) return 4;
    std::cout << "REGISTRY-01 REGISTRY-02\n";
}
