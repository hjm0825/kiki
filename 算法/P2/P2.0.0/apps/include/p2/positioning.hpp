#pragma once
#include <p2/navigator.hpp>
#include <p2/rules.hpp>

namespace p2::product {
struct PositionFix {
    Header header;
    std::string mode;
    Pose measured;
    bool quality{};
};
struct PositionTrace {
    std::optional<SwitchRecord> pending, confirmed;
    std::string mode, result;
    bool authorized{};
};
class Positioning {
public:
    Check before(World&,const std::optional<PositionFix>&,const std::optional<ModeResult>&);
    Check after(const World&,const Constraints&);
    PositionTrace state() const;
private:
    LocalizationSwitch gate_;
    std::optional<SwitchRecord> active_;
    std::string mode_,result_;
    bool verified_{};
    std::optional<Millis> confirmation_hold_;
    Revision hold_grant_{};
};
} // namespace p2::product
