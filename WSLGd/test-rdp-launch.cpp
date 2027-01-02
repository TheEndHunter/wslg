// SPDX-License-Identifier: MIT
#include "RdpLaunch.h"
#include <cassert>
int main()
{
    using namespace wslgd;
    assert(ToServiceId(1) == "00000001-FACB-11E6-BD58-64006A7986D3");
    assert(ToServiceId(1023).size() == 36);
    assert(SelectReservedPort(1024, [](unsigned p) { return p == 1023; }) == 1023);
    assert(SelectReservedPort(1024, [](unsigned) { return false; }) == 0);
    assert(SelectReservedPort(1024, [](unsigned p) { return p == 1; }) == 1);
    const auto args = RdpClientArgs("/mnt/c/Program Files/WSL/msrdc.exe", "msrdc.exe",
        "vm", 1, "/plugin:WSLDVC_PACKAGE", "", "C:\\Program Files\\WSL\\wslg.rdp");
    assert(args.size() == 9 && args[3] == "/wslg" && args[4] == "/silent");
    assert(args[6] == "/hvsocketserviceid:00000001-FACB-11E6-BD58-64006A7986D3");
    assert(args[8] == "C:\\Program Files\\WSL\\wslg.rdp");
    const auto shared = RdpClientArgs("/mnt/c/Windows/System32/mstsc.exe", "mstsc.exe",
        "vm", 1, "/plugin:WSLDVC_PACKAGE", "WSL\\vm\\wslg", "C:\\WSL\\wslg_desktop.rdp");
    assert(shared.size() == 10 && shared[8] == "/wslgsharedmemorypath:WSL\\vm\\wslg");
    assert(ShellQuote("C:\\A'B") == "'C:\\A'\\''B'");
}
