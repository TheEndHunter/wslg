// Licensed under the MIT license.
#include "ChildEnvironment.h"

int main()
{
    char oldRuntime[] = "XDG_RUNTIME_DIR=/mnt/wslg/runtime-dir";
    char first[] = "WLOG_LEVEL=INFO";
    char second[] = "WLOG_LEVEL=DEBUG";
    char unchanged[] = "DISPLAY=:0";
    char malformed[] = "bad";
    char* inherited[] = {oldRuntime, first, second, unchanged, malformed, nullptr};
    const std::vector<std::string> overrides = {
        "", "XDG_RUNTIME_DIR=/run/wslg-pulse", "WLOG_LEVEL=TRACE",
        "WLOG_LEVEL=DEBUG", "EMPTY=", "invalid", "=bad"
    };
    const auto environment = wslgd::BuildChildEnvironment(inherited, overrides);
    const std::vector<std::string> expected = {
        "DISPLAY=:0", "EMPTY=", "WLOG_LEVEL=DEBUG", "XDG_RUNTIME_DIR=/run/wslg-pulse"
    };
    if (environment.size() != expected.size() + 1 || environment.back() != nullptr) {
        return 1;
    }
    for (size_t index = 0; index < expected.size(); ++index) {
        if (expected[index] != environment[index]) {
            return 1;
        }
    }
    const auto empty = wslgd::BuildChildEnvironment(nullptr, {});
    return empty.size() == 1 && empty[0] == nullptr ? 0 : 1;
}
