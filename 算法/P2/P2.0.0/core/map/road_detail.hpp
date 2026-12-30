#pragma once

#include <p2/road.hpp>

#include <algorithm>
#include <charconv>
#include <cmath>
#include <limits>
#include <stdexcept>
#include <utility>

namespace p2::product::road_detail {

inline void require(bool ok, const std::string& reason) {
    if (!ok) throw std::invalid_argument(reason);
}
inline bool positive(double d) { return std::isfinite(d) && d > 0.; }
inline bool named(const std::string& s) { return s.find_first_not_of(" \n\r\t") != std::string::npos; }
inline double number(std::string_view s) {
    double d{};
    require(!s.empty(), "missing_number");
    const auto result = std::from_chars(s.data(), s.data() + s.size(), d);
    require(result.ec == std::errc{} && result.ptr == s.data() + s.size() && std::isfinite(d),
            "invalid_number");
    return d;
}
inline int integer(double d, int lo, int hi) {
    require(std::isfinite(d) && std::floor(d) == d && d >= lo && d <= hi, "integer_range");
    return static_cast<int>(d);
}

struct Json {
    enum Type { Null, String, Number, Bool, Array, Object } type{Null};
    std::string text;
    std::map<std::string, Json> fields;
    std::vector<Json> array;
    const Json& at(const std::string& k) const;
    const std::vector<Json>& list() const;
    std::string str() const;
    double real() const;
    bool has(const std::string& k) const { return fields.count(k) != 0; }
    std::string get(const std::string& k, const std::string& fallback = {}) const {
        return has(k) ? at(k).str() : fallback;
    }
    double get_number(const std::string& k, double fallback) const {
        return has(k) ? at(k).real() : fallback;
    }
};
struct Tag {
    std::string name, text;
    std::map<std::string, std::string> attrs;
    std::vector<Tag> children;
    const Tag* find(const std::string& key) const;
    const Tag& one(const std::string& key) const;
    std::string get(const std::string& key) const;
    double real(const std::string& key) const { return number(get(key)); }
};
Json parse_json(std::string_view bytes);
Tag parse_xml(std::string_view bytes);

RoadNetwork geojson(std::string_view bytes);
RoadNetwork opendrive(std::string_view bytes);
void add_directed(RoadNetwork&, Edge, RoadTraits);
void validate_ring(const std::vector<Pose>& ring, const std::string& id);
std::vector<std::string> intersected(const RoadNetwork& network, const std::vector<Pose>& ring);
std::vector<Pose> sample_curve(const std::vector<Pose>& controls);

} // namespace p2::product::road_detail
