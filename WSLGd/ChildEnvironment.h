// Licensed under the MIT license.
#pragma once

#include <map>
#include <string>
#include <string_view>
#include <vector>

namespace wslgd
{
    // Returned pointers remain valid while inherited and overrides remain alive.
    inline std::vector<const char*> BuildChildEnvironment(
        char* const* inherited, const std::vector<std::string>& overrides)
    {
        std::map<std::string_view, const char*> variables;
        auto add = [&variables](const char* entry) {
            std::string_view value(entry);
            const auto separator = value.find('=');
            if (separator != std::string_view::npos && separator != 0) {
                variables[value.substr(0, separator)] = entry;
            }
        };
        if (inherited) {
            for (auto current = inherited; *current; ++current) {
                add(*current);
            }
        }
        for (const auto& entry : overrides) {
            add(entry.c_str());
        }

        std::vector<const char*> result;
        for (const auto& variable : variables) {
            result.push_back(variable.second);
        }
        result.push_back(nullptr);
        return result;
    }
}
