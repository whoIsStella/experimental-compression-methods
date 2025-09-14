#pragma once
#include <cstdint>
#include <vector>

namespace ppc {
struct Params { int level=9; int window_kib=64; int quantum=16; };

struct Token {
  enum Type : uint8_t { Lit=0, Match=1 } type;
  uint8_t  lit{};
  uint32_t len{}, dist{};
};

std::vector<Token> encode_lz_comprez_out(const uint8_t* data, size_t n, const Params& p);
std::vector<uint8_t> decode_lz(const std::vector<Token>& T, size_t out_n);

// rANS entry points (stubs)
std::vector<uint8_t> rans_encode(const std::vector<Token>& T);
std::vector<Token>   rans_decode(const uint8_t* bs, size_t n);
} // namespace ppc

