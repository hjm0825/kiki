#pragma once

#include <p2/rules.hpp>
#include <nlohmann/json.hpp>
#include <limits>
#include <stdexcept>
#include <utility>

namespace p2::simulation {
// A private SDK -> planner input, independent of the control and ROS contracts.
inline product::StaticCentres decode_centres(const nlohmann::json& value, Header stamp) {
    const auto& tracks=value.at("tracks");
    if (!tracks.is_array() || tracks.size()>2) throw std::invalid_argument("static_track_count");
    product::StaticCentres input{std::move(stamp), value.at("frame").get<std::string>(), {}};
    for (const auto& item:tracks) {
        const auto& rows=item.at("points");
        if (!rows.is_array() || rows.size()!=101 || !item.at("height").is_number())
            throw std::invalid_argument("static_point_count");
        product::StaticCentreTrack track{item.at("id").get<std::string>(),item.at("height").get<double>(),{}};
        track.points.reserve(rows.size());
        for (const auto& p:rows) {
            if (!p.is_array() || p.size()!=4 || !p[0].is_number_unsigned() ||
                p[0].get<Revision>()>static_cast<Revision>(std::numeric_limits<Millis>::max()) ||
                !p[1].is_number() || !p[2].is_number() || !p[3].is_number())
                throw std::invalid_argument("static_point_shape");
            track.points.push_back({p[0].get<Millis>(),p[1].get<double>(),
                                    p[2].get<double>(),p[3].get<double>()});
        }
        input.tracks.push_back(std::move(track));
    }
    return input;
}

inline nlohmann::json centre_receipt(const product::ConsumedCentres& value) {
    auto rows=nlohmann::json::array();
    for (const auto& r:value.tracks)
        rows.push_back({{"id",r.id},{"count",r.count},{"first_ms",r.first.stamp_ms},
                        {"last_ms",r.last_ms},{"centre",nlohmann::json::array({r.first.x,r.first.y,r.first.z})}});
    return rows;
}
} // namespace p2::simulation
