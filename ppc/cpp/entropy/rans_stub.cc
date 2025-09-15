#include "rans_stub.h"
#include <cstring>
using namespace ppc;

// Stub: serialize tokens trivially (NOT compressed). Replace with real rANS.
std::vector<uint8_t> ppc::rans_encode_stub(const std::vector<Token>& T) {
  std::vector<uint8_t> bs;
  bs.reserve(5*T.size()+8);
  uint64_t n = T.size();
  bs.insert(bs.end(), (uint8_t*)&n, (uint8_t*)&n + sizeof(n));
  for (auto &t: T) {
    bs.push_back(t.type);
    if (t.type==Token::Lit) bs.push_back(t.lit);
    else {
      // write len,dist (unused now)
      for (int i=0;i<4;i++) bs.push_back((t.len>>(8*i))&0xFF);
      for (int i=0;i<4;i++) bs.push_back((t.dist>>(8*i))&0xFF);
    }
  }
  return bs;
}

std::vector<Token> ppc::rans_decode_stub(const uint8_t* bs, size_t n) {
  std::vector<Token> T;
  if (n < sizeof(uint64_t)) return T;
  uint64_t m = 0; std::memcpy(&m, bs, sizeof(uint64_t));
  size_t i = sizeof(uint64_t);
  T.reserve(m);
  for (uint64_t k=0; k<m && i<n; ++k) {
    uint8_t type = bs[i++]; Token tok{};
    if (type==Token::Lit && i<n) { tok.type=Token::Lit; tok.lit=bs[i++]; }
    else { tok.type=Token::Match; /* skip fields if present */ i+=8; }
    T.push_back(tok);
  }
  return T;
}
