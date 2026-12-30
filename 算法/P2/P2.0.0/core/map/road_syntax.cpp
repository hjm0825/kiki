#include "road_detail.hpp"

namespace p2::product::road_detail {

const Json& Json::at(const std::string& k) const {
    const auto it = fields.find(k);
    require(type == Object && it != fields.end(), "missing_field:" + k);
    return it->second;
}
const std::vector<Json>& Json::list() const {
    require(type == Array, "array_expected");
    return array;
}
std::string Json::str() const {
    require(type == String, "string_expected");
    return text;
}
double Json::real() const {
    require(type == Number, "number_expected");
    return number(text);
}
const Tag* Tag::find(const std::string& key) const {
    const Tag* found = nullptr;
    for (const auto& e : children) {
        if (e.name == key) {
            require(!found, "duplicate_tag:" + key);
            found = &e;
        }
    }
    return found;
}
const Tag& Tag::one(const std::string& key) const {
    const auto* found = find(key);
    require(found, "missing_tag:" + key);
    return *found;
}
std::string Tag::get(const std::string& key) const {
    const auto it = attrs.find(key);
    require(it != attrs.end(), "missing_attribute:" + key);
    return it->second;
}

namespace {
bool digit(char c) { return c >= '0' && c <= '9'; }
bool letter(char c) { return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z'); }
bool space(char c) { return c == ' ' || c == '\n' || c == '\r' || c == '\t'; }
void scalar(std::string& out, unsigned cp) {
    require(cp && cp <= 0x10ffff && !(cp >= 0xd800 && cp <= 0xdfff), "invalid_unicode");
    if (cp < 0x80) {
        out += static_cast<char>(cp);
        return;
    }
    const int bytes = cp < 0x800 ? 2 : cp < 0x10000 ? 3 : 4;
    out += static_cast<char>((0xffu << (8 - bytes)) | (cp >> ((bytes - 1) * 6)));
    for (int i = bytes - 2; i >= 0; --i)
        out += static_cast<char>(0x80u | ((cp >> (i * 6)) & 63u));
}
void validate_utf8(std::string_view bytes) {
    unsigned remaining{}, cp{}, minimum{};
    for (unsigned char c : bytes) {
        if (remaining) {
            require((c & 0xc0) == 0x80, "bad_utf8");
            cp = (cp << 6) | (c & 63u);
            if (!--remaining)
                require(cp >= minimum && cp <= 0x10ffff && !(cp >= 0xd800 && cp <= 0xdfff), "bad_utf8");
        } else if (c < 128) {
            require(c >= 32 || space(static_cast<char>(c)), "invalid_control_character");
        } else {
            require(c >= 0xc2 && c <= 0xf4, "bad_utf8");
            remaining = c <= 0xdf ? 1 : c <= 0xef ? 2 : 3;
            minimum = remaining == 1 ? 128 : remaining == 2 ? 2048 : 65536;
            cp = c & (0x3fu >> remaining);
        }
    }
    require(!remaining, "truncated_utf8");
}

// Strict, bounded readers for the supported map inputs. No platform I/O or external entities.
class Reader {
public:
    explicit Reader(std::string_view input) : s(input) {
        require(!s.empty() && s.size() <= 128u * 1024 * 1024, "map_size");
        validate_utf8(s);
        accept("\xef\xbb\xbf");
        skip();
    }
    Json document() {
        auto root = value(0);
        skip();
        require(p == s.size(), "json_trailing_content");
        return root;
    }
    Tag xml() {
        if (accept("<?xml ")) {
            const auto declaration = until("?>");
            require(declaration.find('<') == std::string_view::npos, "xml_declaration");
        }
        comments();
        auto t = element(0);
        comments();
        require(p == s.size(), "xml_trailing_content");
        return t;
    }
private:
    std::string_view s;
    std::size_t p{}, count{};
    char peek() const { return p < s.size() ? s[p] : '\0'; }
    char take() {
        require(p < s.size(), "unexpected_end");
        return s[p++];
    }
    void skip() { while (space(peek())) ++p; }
    bool accept(std::string_view word) {
        if (s.substr(p, word.size()) != word) return false;
        p += word.size();
        return true;
    }
    void expect(std::string_view word) { require(accept(word), "expected:" + std::string(word)); }
    std::string_view until(std::string_view end) {
        const auto i = s.find(end, p);
        require(i != std::string_view::npos, "unterminated");
        const auto part = s.substr(p, i - p);
        p = i + end.size();
        return part;
    }
    void guard(unsigned depth) {
        require(depth < 64 && ++count <= 2500000, "map_complexity");
    }
    unsigned hex4() {
        unsigned cp{};
        const auto tail = s.substr(p, 4);
        require(tail.size() == 4, "short_escape");
        const auto v = std::from_chars(tail.data(), tail.data() + 4, cp, 16);
        require(v.ec == std::errc{} && v.ptr == tail.data() + 4, "invalid_escape");
        p += 4;
        return cp;
    }
    std::string string() {
        expect("\"");
        std::string out;
        for (;;) {
            const char c = take();
            if (c == '"') return out;
            require(static_cast<unsigned char>(c) >= 32, "json_control_character");
            if (c != '\\') {
                out += c;
                continue;
            }
            const char escaped = take();
            if (escaped == 'u') {
                unsigned cp = hex4();
                if (cp >= 0xd800 && cp <= 0xdbff) {
                    expect("\\u");
                    const auto low = hex4();
                    require(low >= 0xdc00 && low <= 0xdfff, "bad_surrogate");
                    cp = 0x10000 + ((cp - 0xd800) << 10) + (low - 0xdc00);
                }
                scalar(out, cp);
            } else {
                const auto i = std::string_view("\"\\/bfnrt").find(escaped);
                require(i != std::string_view::npos, "invalid_escape");
                out += "\"\\/\b\f\n\r\t"[i];
            }
        }
    }
    void digits() {
        require(digit(peek()), "expected_digit");
        while (digit(peek())) ++p;
    }
    Json value(unsigned depth) {
        guard(depth);
        skip();
        Json j;
        const auto first = p;
        if (accept("{")) {
            j.type = Json::Object;
            skip();
            if (!accept("}")) {
                do {
                    skip();
                    const auto key = string();
                    skip();
                    expect(":");
                    require(j.fields.emplace(key, value(depth + 1)).second, "duplicate_field:" + key);
                    skip();
                } while (accept(","));
                expect("}");
            }
        } else if (accept("[")) {
            j.type = Json::Array;
            skip();
            if (!accept("]")) {
                do {
                    j.array.push_back(value(depth + 1));
                    skip();
                } while (accept(","));
                expect("]");
            }
        } else if (peek() == '"') {
            j.type = Json::String;
            j.text = string();
            return j;
        } else if (accept("true") || accept("false")) {
            j.type = Json::Bool;
        } else if (!accept("null")) {
            j.type = Json::Number;
            accept("-");
            if (!accept("0")) digits();
            if (accept(".")) digits();
            if (accept("e") || accept("E")) {
                if (!accept("-")) accept("+");
                digits();
            }
            number(s.substr(first, p - first));
        }
        // Preserve nested extension values exactly. The whole map and major arrays
        // are retained only by the caller, not by every ancestor in the parse tree.
        if (j.type != Json::Array && j.type != Json::Object)
            j.text = std::string(s.substr(first, p - first));
        else if (depth >= 4 && p - first <= 65536)
            j.text = std::string(s.substr(first, p - first));
        return j;
    }
    void comments() {
        skip();
        while (accept("<!--")) {
            require(until("-->").find("--") == std::string_view::npos, "invalid_comment");
            skip();
        }
    }
    std::string name() {
        const auto first = p;
        require(letter(peek()) || peek() == '_', "xml_name");
        while (letter(peek()) || digit(peek()) || peek() == '_' || peek() == '-' || peek() == '.') ++p;
        return std::string(s.substr(first, p - first));
    }
    std::string escaped_until(char end) {
        std::string out;
        while (peek() != end) {
            const char c = take();
            require(c != '<', "xml_value");
            if (c != '&') out += c;
            else if (accept("lt;")) out += '<';
            else if (accept("gt;")) out += '>';
            else if (accept("amp;")) out += '&';
            else if (accept("quot;")) out += '"';
            else if (accept("apos;")) out += '\'';
            else if (accept("#")) {
                const bool hex = accept("x");
                const auto str = until(";");
                unsigned cp{};
                const auto v = std::from_chars(str.data(), str.data() + str.size(), cp, hex ? 16 : 10);
                require(v.ec == std::errc{} && v.ptr == str.data() + str.size() && cp >= 32, "bad_entity");
                scalar(out, cp);
            } else throw std::invalid_argument("unsupported_entity");
        }
        return out;
    }
    Tag element(unsigned depth) {
        guard(depth);
        expect("<");
        Tag tag;
        tag.name = name();
        for (;;) {
            const auto before = p;
            skip();
            if (accept("/>")) return tag;
            if (accept(">")) break;
            require(p > before, "xml_attribute_separator");
            const auto k = name();
            skip();
            expect("=");
            skip();
            const char quote = take();
            require(quote == '\'' || quote == '"', "xml_quote");
            require(tag.attrs.emplace(k, escaped_until(quote)).second, "duplicate_attribute:" + k);
            take();
        }
        for (;;) {
            comments();
            if (accept("</")) {
                require(name() == tag.name, "xml_closing_tag");
                skip();
                expect(">");
                return tag;
            }
            if (accept("<![CDATA[")) tag.text += until("]]>");
            else if (peek() == '<') tag.children.push_back(element(depth + 1));
            else tag.text += escaped_until('<');
        }
    }
};
} // namespace

Json parse_json(std::string_view bytes) { return Reader(bytes).document(); }
Tag parse_xml(std::string_view bytes) { return Reader(bytes).xml(); }

} // namespace p2::product::road_detail
