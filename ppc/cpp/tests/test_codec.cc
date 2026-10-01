#include "core_lz/lz_codec.h"

#include <cassert>
#include <cstdint>
#include <random>
#include <string>
#include <vector>

namespace {

void round_trip(const std::vector<std::uint8_t>& input) {
    const ppc::Params params{};
    const auto encoded = ppc::encode_lz(input.data(), input.size(), params);

    std::vector<std::uint8_t> decoded;
    std::string error;
    const bool ok = ppc::decode_lz(
        encoded.data(),
        encoded.size(),
        &decoded,
        &error
    );

    assert(ok);
    assert(decoded == input);
}

}  // namespace

int main() {
    round_trip({});

    const std::string text =
        "compression compression compression compression compression";
    round_trip(std::vector<std::uint8_t>(text.begin(), text.end()));

    std::vector<std::uint8_t> repeated(4096, 0x41);
    const auto encoded = ppc::encode_lz(
        repeated.data(),
        repeated.size(),
        ppc::Params{}
    );
    assert(encoded.size() < repeated.size());
    round_trip(repeated);

    std::mt19937 rng(1337);
    std::vector<std::uint8_t> random(8192);
    for (auto& byte : random) {
        byte = static_cast<std::uint8_t>(rng() & 0xff);
    }
    round_trip(random);

    std::vector<std::uint8_t> decoded;
    std::string error;
    const std::uint8_t corrupt[] = {'P', 'P', 'C', '1', 1, 0, 0, 0, 0, 0, 0, 0};
    assert(!ppc::decode_lz(corrupt, sizeof(corrupt), &decoded, &error));

    return 0;
}
