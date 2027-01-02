// SPDX-License-Identifier: MIT
#pragma once
#include <array>
#include <cstdio>
#include <stdexcept>
#include <string>
#include <vector>

namespace wslgd {
inline std::string ToServiceId(unsigned int port)
{
    std::array<char,37> buffer{};
    if (std::snprintf(buffer.data(), buffer.size(),
                      "%08X-FACB-11E6-BD58-64006A7986D3", port) != 36)
        throw std::runtime_error("Invalid Hyper-V service ID");
    return buffer.data();
}

template<typename Bind>
unsigned int SelectReservedPort(unsigned int limit, Bind tryBind)
{
    for (unsigned int port = 1; port < limit; ++port)
        if (tryBind(port))
            return port;
    return 0;
}

inline std::vector<std::string> RdpClientArgs(
    const std::string& exe, const std::string& name,
    const std::string& vmId, unsigned int port,
    const std::string& plugin, const std::string& sharedMemory,
    const std::string& rdpFile)
{
    std::vector<std::string> args{"/init", exe, name, "/wslg", "/silent",
        "/v:" + vmId, "/hvsocketserviceid:" + ToServiceId(port), plugin};
    if (!sharedMemory.empty())
        args.push_back("/wslgsharedmemorypath:" + sharedMemory);
    args.push_back(rdpFile);
    return args;
}

// wslpath is invoked through popen; pass the path as one literal shell word.
inline std::string ShellQuote(const std::string& path)
{
    std::string result("'");
    for (auto c : path)
        result += c == '\'' ? "'\\''" : std::string(1, c);
    return result + "'";
}
}
