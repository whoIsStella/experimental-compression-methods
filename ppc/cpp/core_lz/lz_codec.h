#pragma once

#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

namespace ppc {

inline constexpr std::size_t kDefaultMaxOutputSize = 256u * 1024u * 1024u;
inline constexpr char kOutputLimitError[] = "decoded size exceeds limit";

struct Params {
    std::size_t window_bytes = 64 * 1024;
};

std::vector<std::uint8_t> encode_lz(
    const std::uint8_t* data,
    std::size_t size,
    const Params& params
);

bool decode_lz(
    const std::uint8_t* data,
    std::size_t size,
    std::vector<std::uint8_t>* output,
    std::string* error
);

// Validate the complete stream before allocating output. A zero limit
// permits only an empty result. The legacy entry point uses the default.
bool decode_lz_limited(
    const std::uint8_t* data,
    std::size_t size,
    std::vector<std::uint8_t>* output,
    std::string* error,
    std::size_t max_output_size
);

}  // namespace ppc
