#include "container.h"
#include <cstring>
using namespace ppc;

std::vector<uint8_t> ppc::wrap_container(const std::vector<uint8_t>& payload) {
  const char magic[4] = {'P','P',1,0};
  std::vector<uint8_t> out; out.reserve(payload.size()+16);
  out.insert(out.end(), magic, magic+4);
  uint64_t L = payload.size();
  out.insert(out.end(), (uint8_t*)&L, (uint8_t*)&L + sizeof(L));
  out.insert(out.end(), payload.begin(), payload.end());
  return out;
}
bool ppc::unwrap_container(const uint8_t* in, size_t n, const uint8_t** out_ptr, size_t* out_len) {
  if (n < 12) return false;
  if (!(in[0]=='P' && in[1]=='P' && in[2]==1)) return false;
  uint64_t L=0; std::memcpy(&L, in+4, sizeof(L));
  if (12+L > n) return false;
  *out_ptr = in+12; *out_len = (size_t)L; return true;
}
