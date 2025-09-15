#pragma once
#include <vector>
#include <cstdint>
namespace ppc {
std::vector<uint8_t> wrap_container(const std::vector<uint8_t>& payload);
bool unwrap_container(const uint8_t* in, size_t n, const uint8_t** out_ptr, size_t* out_len);
}
