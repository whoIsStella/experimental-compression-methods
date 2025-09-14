#pragma once
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
uint32_t core_id;
uint32_t level;
uint32_t window_kib;
uint32_t flags;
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

typedef struct {
int code;
const char* message;
} ppc_status_t;

#define PPC_OK ((ppc_status_t){0, "OK"})

void* ppc_malloc(uint64_t n);
void ppc_free(void* p);

ppc_status_t ppc_encode(const ppc_view_t in, ppc_buffer_t* out, const ppc_params_t* params);
ppc_status_t ppc_decode(const ppc_view_t in, ppc_buffer_t* out);

const char* ppc_version();
const char* ppc_implementation();
#ifdef __cplusplus
}
#endif