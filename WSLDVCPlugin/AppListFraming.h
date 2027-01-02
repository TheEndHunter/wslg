// SPDX-License-Identifier: MIT
#pragma once
#include <cstdint>

namespace wslg {
constexpr uint32_t AppListHeaderSize = 8;
inline bool AppListPayloadSize(uint32_t packetLength, uint64_t remaining, uint64_t& payload)
{
    if (packetLength < AppListHeaderSize || packetLength - AppListHeaderSize > remaining)
        return false;
    payload = packetLength - AppListHeaderSize;
    return true;
}
inline bool ValidUtf16ByteLength(uint32_t bytes, uint64_t capacity)
{
    return bytes % 2 == 0 && bytes + uint64_t{2} <= capacity;
}
}
