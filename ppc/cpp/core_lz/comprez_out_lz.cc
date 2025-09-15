#include "middle_out_lz.h"
#include <algorithm>
using namespace ppc;

// Minimal, literal-only middle-out traversal (replace with real LZ+DP later)
std::vector<Token> ppc::encode_lz_comprez_out(const uint8_t* X, size_t N, const Params& P) {
  size_t m = N/2;
  std::vector<Token> T; T.reserve(N);
  for (size_t step=0;; ++step) {
    bool progressed=false;
    if (m >= step && (m-step) < N) { T.push_back({Token::Lit, X[m-step],0,0}); progressed=true; }
    if (step && (m+step) < N)      { T.push_back({Token::Lit, X[m+step],0,0}); progressed=true; }
    if (!progressed) break;
  }
  return T;
}

std::vector<uint8_t> ppc::decode_lz(const std::vector<Token>& T, size_t out_n) {
  std::vector<uint8_t> out; out.reserve(out_n);
  for (auto &t: T) {
    if (t.type==Token::Lit) out.push_back(t.lit);
    else {
      // (not used in stub)
    }
  }
  // This stub reconstructs a permutation of bytes; real LZ will place bytes in order.
  return out;
}
