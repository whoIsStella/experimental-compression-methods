#include "cpp/core_lz/comprez_out_lz.h"
#include "cpp/entropy/rans_stub.h"
#include "cpp/container/container.h"
#include "ppc/ppc.h"
#include <vector>
#include <cstring>
// using namespace ppc;

extern "C" {

void* ppc_malloc(uint64_t n){ return ::operator new[](n, std::nothrow); }
void  ppc_free(void* p){ ::operator delete[](p); }

const char* ppc_version(){ return "ppc 0.1"; }
const char* ppc_impl(){ return "cpp:lz"; }

ppc_status_t ppc_encode(ppc_view_t in, ppc_buf_t* out, const ppc_params_t* params){
  if (!out || !in.data) return {PPC_BADARG, "bad args"};
  Params P; if (params){ P.level=(int)params->level; P.window_kib=(int)params->window_kib; P.quantum=(int)params->quantum; }
  auto T  = encode_lz_comprez_out(in.data, (size_t)in.size, P);
  auto bs = rans_encode_stub(T);
  auto framed = wrap_container(bs);
  if (!out->data || out->capacity < framed.size()){
    out->data = (uint8_t*)ppc_malloc(framed.size());
    if(!out->data) return {PPC_NOMEM,"alloc failed"};
    out->capacity = framed.size();
  }
  std::memcpy(out->data, framed.data(), framed.size());
  out->size = framed.size();
  return {PPC_OK, "ok"};
}

ppc_status_t ppc_decode(ppc_view_t in, ppc_buf_t* out){
  if (!out || !in.data) return {PPC_BADARG,"bad args"};
  const uint8_t* payload=nullptr; size_t plen=0;
  if (!unwrap_container(in.data, (size_t)in.size, &payload, &plen))
    return {PPC_ERR,"bad container"};
  auto T = rans_decode_stub(payload, plen);
  // NOTE: stub can't reconstruct original order; we output token literals.
  std::vector<uint8_t> raw; raw.reserve(T.size());
  for (auto &t: T) if (t.type==Token::Lit) raw.push_back(t.lit);
  if (!out->data || out->capacity < raw.size()){
    out->data = (uint8_t*)ppc_malloc(raw.size());
    if(!out->data) return {PPC_NOMEM,"alloc failed"};
    out->capacity = raw.size();
  }
  std::memcpy(out->data, raw.data(), raw.size());
  out->size = raw.size();
  return {PPC_OK,"ok"};
}

} // extern "C"
