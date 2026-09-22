#include "lz_codec.h"

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <iterator>
#include <limits>
#include <stdexcept>
#include <unordered_map>
#include <vector>

namespace ppc {
namespace {

constexpr std::uint8_t kMagic[4] = {'P', 'P', 'C', '1'};
constexpr std::size_t kHeaderSize = 12;
constexpr std::size_t kMinMatch = 4;
constexpr std::size_t kMaxMatch = 131;
constexpr std::size_t kMaxLiteral = 128;
constexpr std::size_t kMaxDistance = 65535;

std::uint32_t key4(const std::uint8_t* p) {
    return static_cast<std::uint32_t>(p[0])
        | (static_cast<std::uint32_t>(p[1]) << 8)
        | (static_cast<std::uint32_t>(p[2]) << 16)
        | (static_cast<std::uint32_t>(p[3]) << 24);
}

void append_u64(std::vector<std::uint8_t>& out, std::uint64_t value) {
    for (int i = 0; i < 8; ++i) {
        out.push_back(static_cast<std::uint8_t>((value >> (8 * i)) & 0xff));
    }
}

std::uint64_t read_u64(const std::uint8_t* p) {
    std::uint64_t value = 0;
    for (int i = 0; i < 8; ++i) {
        value |= static_cast<std::uint64_t>(p[i]) << (8 * i);
    }
    return value;
}

void flush_literals(
    const std::uint8_t* data,
    std::size_t begin,
    std::size_t end,
    std::vector<std::uint8_t>& out
) {
    while (begin < end) {
        const std::size_t len = std::min(kMaxLiteral, end - begin);
        out.push_back(static_cast<std::uint8_t>(len - 1));
        out.insert(out.end(), data + begin, data + begin + len);
        begin += len;
    }
}

}  // namespace

std::vector<std::uint8_t> encode_lz(
    const std::uint8_t* data,
    std::size_t size,
    const Params& params
) {
    if (data == nullptr && size != 0) {
        throw std::invalid_argument("non-empty input has null data");
    }

    const std::size_t window = std::min(
        std::max<std::size_t>(params.window_bytes, kMinMatch),
        kMaxDistance
    );

    std::vector<std::uint8_t> out;
    out.reserve(size + kHeaderSize);
    out.insert(out.end(), std::begin(kMagic), std::end(kMagic));
    append_u64(out, static_cast<std::uint64_t>(size));

    std::unordered_map<std::uint32_t, std::size_t> last;
    std::size_t literal_begin = 0;
    std::size_t pos = 0;

    while (pos < size) {
        std::size_t match_len = 0;
        std::size_t match_dist = 0;

        if (pos + kMinMatch <= size) {
            const std::uint32_t key = key4(data + pos);
            const auto it = last.find(key);
            if (it != last.end() && pos > it->second) {
                const std::size_t dist = pos - it->second;
                if (dist <= window && dist <= kMaxDistance) {
                    const std::size_t max_len = std::min(kMaxMatch, size - pos);
                    std::size_t len = 0;
                    while (
                        len < max_len
                        && data[it->second + (len % dist)] == data[pos + len]
                    ) {
                        ++len;
                    }
                    if (len >= kMinMatch) {
                        match_len = len;
                        match_dist = dist;
                    }
                }
            }
        }

        if (match_len >= kMinMatch) {
            flush_literals(data, literal_begin, pos, out);

            const std::uint8_t tag = static_cast<std::uint8_t>(
                0x80 | (match_len - kMinMatch)
            );
            out.push_back(tag);
            out.push_back(static_cast<std::uint8_t>(match_dist & 0xff));
            out.push_back(static_cast<std::uint8_t>((match_dist >> 8) & 0xff));

            const std::size_t end = pos + match_len;
            for (std::size_t i = pos; i < end; ++i) {
                if (i + kMinMatch <= size) {
                    last[key4(data + i)] = i;
                }
            }

            pos = end;
            literal_begin = pos;
        } else {
            if (pos + kMinMatch <= size) {
                last[key4(data + pos)] = pos;
            }
            ++pos;

            if (pos - literal_begin == kMaxLiteral) {
                flush_literals(data, literal_begin, pos, out);
                literal_begin = pos;
            }
        }
    }

    flush_literals(data, literal_begin, size, out);
    return out;
}

bool decode_lz(
    const std::uint8_t* data,
    std::size_t size,
    std::vector<std::uint8_t>* output,
    std::string* error
) {
    auto fail = [&](const char* message) {
        if (error != nullptr) {
            *error = message;
        }
        return false;
    };

    if (output == nullptr) {
        return fail("output is null");
    }
    output->clear();

    if (data == nullptr || size < kHeaderSize) {
        return fail("truncated header");
    }
    if (!std::equal(std::begin(kMagic), std::end(kMagic), data)) {
        return fail("bad magic");
    }

    const std::uint64_t expected64 = read_u64(data + 4);
    if (expected64 > static_cast<std::uint64_t>(std::numeric_limits<std::size_t>::max())) {
        return fail("decoded size is too large");
    }
    const std::size_t expected = static_cast<std::size_t>(expected64);
    output->reserve(expected);

    std::size_t i = kHeaderSize;
    while (output->size() < expected) {
        if (i >= size) {
            return fail("truncated token stream");
        }

        const std::uint8_t tag = data[i++];
        if ((tag & 0x80) == 0) {
            const std::size_t len = static_cast<std::size_t>(tag) + 1;
            if (i + len > size || output->size() + len > expected) {
                return fail("invalid literal run");
            }
            output->insert(output->end(), data + i, data + i + len);
            i += len;
        } else {
            const std::size_t len = (tag & 0x7f) + kMinMatch;
            if (i + 2 > size) {
                return fail("truncated match");
            }
            const std::size_t dist =
                static_cast<std::size_t>(data[i])
                | (static_cast<std::size_t>(data[i + 1]) << 8);
            i += 2;

            if (
                dist == 0
                || dist > output->size()
                || output->size() + len > expected
            ) {
                return fail("invalid match");
            }

            for (std::size_t n = 0; n < len; ++n) {
                output->push_back((*output)[output->size() - dist]);
            }
        }
    }

    if (i != size) {
        return fail("trailing bytes");
    }
    return true;
}

}  // namespace ppc
