#pragma once
#include <p2/contracts.hpp>

namespace p2 {
// MVP has no equipment executor. No request can produce an actuator command.
Check request_operation(const Header& request, const Context& active,
                        const std::string& action, Millis now);
} // namespace p2
