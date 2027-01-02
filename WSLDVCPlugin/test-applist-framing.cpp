// SPDX-License-Identifier: MIT
#include "AppListFraming.h"
#include <cassert>
#include <limits>
int main()
{
    using namespace wslg;
    uint64_t payload = 0;
    assert(!AppListPayloadSize(0, 100, payload));
    assert(!AppListPayloadSize(7, 100, payload));
    assert(!AppListPayloadSize(40, 31, payload));
    assert(!AppListPayloadSize(std::numeric_limits<uint32_t>::max(), 100, payload));
    assert(AppListPayloadSize(8, 0, payload) && payload == 0);
    assert(AppListPayloadSize(18, 20, payload) && payload == 10);
    assert(AppListPayloadSize(18, 10, payload) && payload == 10);
    assert(ValidUtf16ByteLength(0, 2));
    assert(ValidUtf16ByteLength(510, 512));
    assert(!ValidUtf16ByteLength(511, 512));
    assert(!ValidUtf16ByteLength(512, 512));
    assert(!ValidUtf16ByteLength(1, 512));
}
