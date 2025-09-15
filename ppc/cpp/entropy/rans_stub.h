#pragma once
#include <vector>
#include <cstdint>
// #include "core_lz/comprez_out_lz.h"
struct Token {};

namespace ppc {
std::vector<uint8_t> rans_encode_stub(const std::vector<Token>& T);
std::vector<Token>   rans_decode_stub(const uint8_t* bs, size_t n);
}
