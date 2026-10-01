#pragma once

#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

namespace ppc {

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

}  // namespace ppc
