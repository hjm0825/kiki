#include <p2/operation.hpp>

namespace p2 {
Check request_operation(const Header& request, const Context& active,
                        const std::string& action, Millis now) {
    if (!fresh(request, active, now) || request.source != "mission" ||
        request.instance != active.task) return {false, "invalid_operation_request"};
    if (action.empty()) return {false, "missing_operation"};
    return {false, "equipment_executor_unavailable"};
}
} // namespace p2
