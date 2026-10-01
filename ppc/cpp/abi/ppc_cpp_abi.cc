#include "core_lz/lz_codec.h"
#include "ppc/ppc.h"

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <exception>
#include <new>
#include <string>
#include <vector>

namespace {

ppc_status_t copy_to_output(
    const std::vector<std::uint8_t>& source,
    ppc_buffer_t* out
) {
    if (out == nullptr) {
        return {PPC_BADARG, "output is null"};
    }

    if (out->data == nullptr) {
        out->data = static_cast<std::uint8_t*>(
            ppc_malloc(static_cast<std::uint64_t>(source.size()))
        );
        if (out->data == nullptr && !source.empty()) {
            return {PPC_NOMEM, "allocation failed"};
        }
        out->capacity = source.size();
    } else if (out->capacity < source.size()) {
        out->size = source.size();
        return {PPC_NOMEM, "output buffer too small"};
    }

    if (!source.empty()) {
        std::memcpy(out->data, source.data(), source.size());
    }
    out->size = source.size();
    return {PPC_OK, "ok"};
}

}  // namespace

extern "C" {

void* ppc_malloc(std::uint64_t n) {
    if (n == 0) {
        return nullptr;
    }
    return ::operator new[](static_cast<std::size_t>(n), std::nothrow);
}

void ppc_free(void* p) {
    ::operator delete[](p);
}

const char* ppc_version(void) {
    return "ppc 0.2";
}

const char* ppc_implementation(void) {
    return "cpp:lz";
}

ppc_status_t ppc_encode(
    ppc_view_t in,
    ppc_buffer_t* out,
    const ppc_params_t* params
) {
    if (out == nullptr || (in.data == nullptr && in.size != 0)) {
        return {PPC_BADARG, "bad arguments"};
    }

    ppc::Params codec_params;
    if (params != nullptr && params->window_kib != 0) {
        if (params->window_kib > 64) {
            return {PPC_BADARG, "window_kib must be <= 64"};
        }
        codec_params.window_bytes =
            static_cast<std::size_t>(params->window_kib) * 1024;
    }

    try {
        const auto encoded = ppc::encode_lz(
            in.data,
            static_cast<std::size_t>(in.size),
            codec_params
        );
        return copy_to_output(encoded, out);
    } catch (const std::exception&) {
        return {PPC_ERR, "encode failed"};
    }
}

ppc_status_t ppc_decode(ppc_view_t in, ppc_buffer_t* out) {
    if (out == nullptr || in.data == nullptr) {
        return {PPC_BADARG, "bad arguments"};
    }

    std::vector<std::uint8_t> decoded;
    std::string error;
    if (!ppc::decode_lz(
        in.data,
        static_cast<std::size_t>(in.size),
        &decoded,
        &error
    )) {
        return {PPC_ERR, "invalid compressed stream"};
    }

    return copy_to_output(decoded, out);
}

}  // extern "C"
