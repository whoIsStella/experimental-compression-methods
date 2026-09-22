#pragma once

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    uint32_t core_id;      /* 0 = deterministic LZ baseline */
    uint32_t level;        /* reserved for future parser effort */
    uint32_t window_kib;   /* 1..64, default 64 */
    uint32_t quantum;      /* reserved for future block/interleave work */
    uint32_t flags;        /* bit 0 = deterministic */
} ppc_params_t;

typedef struct {
    const uint8_t* data;
    uint64_t size;
} ppc_view_t;

typedef struct {
    uint8_t* data;
    uint64_t size;
    uint64_t capacity;
} ppc_buffer_t;

typedef ppc_buffer_t ppc_buf_t;

typedef struct {
    int code;
    const char* message;
} ppc_status_t;

enum {
    PPC_OK = 0,
    PPC_ERR = 1,
    PPC_NOMEM = 2,
    PPC_BADARG = 3
};

void* ppc_malloc(uint64_t n);
void ppc_free(void* p);

ppc_status_t ppc_encode(ppc_view_t in, ppc_buffer_t* out, const ppc_params_t* params);
ppc_status_t ppc_decode(ppc_view_t in, ppc_buffer_t* out);

const char* ppc_version(void);
const char* ppc_implementation(void);

#ifdef __cplusplus
}
#endif
