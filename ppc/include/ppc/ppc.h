#pragma once
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
uint32_t core_id; // 0=lz, 1=bitplane [bitplane stubbed]
uint32_t level; // 1 .... 22
uint32_t window_kib;
unit32_t quantum; // in bytes: interleave quantum for scatter/gather
uint32_t flags; //bitfield  1=determenistic
} ppc_params_t;

typedef struct { const uint8_t* data; uint64_t size; } ppc_view_t;

typedef struct { uint8_t* data; uint64_t size; uint64_t capacity; } ppc_buffer_t;

typedef struct { int code; const char* message; } ppc_status_t;

enum { PPC_OK=0, PPC_ERR=1, PPC_NOMEM=2, PPC_BADARG=3 };

void* ppc_malloc(uint64_t n);
void ppc_free(void* p);

ppc_status_t ppc_encode(const ppc_view_t in, ppc_buffer_t* out, const ppc_params_t* params);
ppc_status_t ppc_decode(const ppc_view_t in, ppc_buffer_t* out);

const char* ppc_version(); //ppc 0.1
const char* ppc_implementation(); // either cpp:lz or rust:lz
#ifdef __cplusplus
}
#endif