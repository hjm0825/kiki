#ifndef ROUTE_PLANNER_CORE_DIRECT_DECODER_HPP_
#define ROUTE_PLANNER_CORE_DIRECT_DECODER_HPP_

namespace gp_core {

// Search-only direction permissions. Value 5 is deliberately outside the
// legacy raw range (1-4), and must never be emitted to downstream consumers.
// 0: traversal disabled, 2: reverse only, 3: forward only, 5: both allowed.
enum SearchDirect
{
    SEARCH_DIRECT_CLOSED = 0,
    SEARCH_DIRECT_REVERSE = 2,
    SEARCH_DIRECT_FORWARD = 3,
    SEARCH_DIRECT_BOTH = 5
};

struct DecodedDirect
{
    int a_to_b;
    int b_to_a;

    DecodedDirect() : a_to_b(0), b_to_a(0) {}
};

inline int normalizeDirectMode(int mode)
{
    switch(mode) {
    case 0:
        return SEARCH_DIRECT_CLOSED;
    case 1:
        return SEARCH_DIRECT_REVERSE;
    case 2:
        return SEARCH_DIRECT_FORWARD;
    case 3:
        return SEARCH_DIRECT_BOTH;
    default:
        return SEARCH_DIRECT_CLOSED;
    }
}

inline int driveDirectOptions(int search_direct, int options[2])
{
    if(search_direct == SEARCH_DIRECT_REVERSE) {
        options[0] = SEARCH_DIRECT_REVERSE;
        return 1;
    }
    if(search_direct == SEARCH_DIRECT_FORWARD) {
        options[0] = SEARCH_DIRECT_FORWARD;
        return 1;
    }
    if(search_direct == SEARCH_DIRECT_BOTH) {
        options[0] = SEARCH_DIRECT_FORWARD;
        options[1] = SEARCH_DIRECT_REVERSE;
        return 2;
    }
    return 0;
}

inline bool decodeDirect(int raw_direct, DecodedDirect& decoded)
{
    if(raw_direct < 100 || raw_direct > 115) {
        decoded = DecodedDirect();
        return false;
    }

    const int code = raw_direct - 100;
    decoded.a_to_b = normalizeDirectMode((code >> 2) & 0x03);
    decoded.b_to_a = normalizeDirectMode(code & 0x03);
    return true;
}

inline int directForTraversal(const DecodedDirect& decoded, bool bydirect)
{
    return bydirect ? decoded.a_to_b : decoded.b_to_a;
}

}  // namespace gp_core

#endif  // ROUTE_PLANNER_CORE_DIRECT_DECODER_HPP_
