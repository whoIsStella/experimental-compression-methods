#include "core_lz/lz_codec.h"
#include "ppc/ppc.h"

#include <algorithm>
#include <cstdint>
#include <iostream>
#include <random>
#include <stdexcept>
#include <string>
#include <vector>

namespace {

using Bytes = std::vector<std::uint8_t>;

// Keep every expression active in Release, including calls to the decoder.
#define CHECK(expr) do { \
    if (!(expr)) throw std::runtime_error( \
        std::string("line ") + std::to_string(__LINE__) + " failed " #expr); \
} while (false)

Bytes round_trip(const Bytes& input, ppc::Params params = {}) {
    const auto encoded = ppc::encode_lz(input.data(), input.size(), params);
    Bytes decoded;
    std::string error;
    CHECK(ppc::decode_lz(encoded.data(), encoded.size(), &decoded, &error));
    CHECK(decoded == input);
    return encoded;
}

void test_round_trips() {
    CHECK(round_trip({}) == Bytes({'P', 'P', 'C', '1', 0, 0, 0, 0, 0, 0, 0, 0}));
    const std::string text =
        "compression compression compression compression compression";
    round_trip(Bytes(text.begin(), text.end()));

    const Bytes repeated(4096, 'A');
    CHECK(round_trip(repeated).size() < repeated.size());
    // One literal and the longest overlapping match at distance one.
    CHECK(round_trip(Bytes(132, 'A')) == Bytes({
        'P', 'P', 'C', '1', 132, 0, 0, 0, 0, 0, 0, 0, 0, 'A', 0xff, 1, 0
    }));

    std::mt19937 rng(1337);
    for (std::size_t n : {1, 3, 4, 127, 128, 129, 8192, 200000}) {
        Bytes random(n);
        for (auto& byte : random) {
            byte = static_cast<std::uint8_t>(rng() & 0xff);
        }
        round_trip(random);
    }
}

void test_window() {
    // Expiring the oldest ABCD must preserve the newer occurrence.
    const std::string text = "ABCDxxxxxABCDyyyyyyABCD";
    const Bytes input(text.begin(), text.end());
    const auto inside = round_trip(input, ppc::Params{10});
    const auto outside = round_trip(input, ppc::Params{9});
    const Bytes match = {0x80, 10, 0};
    const Bytes literal = {3, 'A', 'B', 'C', 'D'};
    CHECK(inside.size() >= match.size());
    CHECK(outside.size() >= literal.size());
    CHECK(std::equal(match.rbegin(), match.rend(), inside.rbegin()));
    CHECK(std::equal(literal.rbegin(), literal.rend(), outside.rbegin()));
}

void test_rejection() {
    auto reject = [](const Bytes& frame) {
        Bytes decoded;
        std::string error;
        CHECK(!ppc::decode_lz(frame.data(), frame.size(), &decoded, &error));
        CHECK(!error.empty());
    };
    reject({});
    reject({'P', 'P', 'C', '1', 1, 0, 0, 0, 0, 0, 0, 0});
    auto frame = round_trip(Bytes(8, 'a'));
    for (std::size_t n = 0; n < frame.size(); ++n) {
        reject(Bytes(frame.begin(), frame.begin() + n));
    }
    frame[0] = 'X';
    reject(frame);
    frame[0] = 'P';
    frame.push_back(0);
    reject(frame);
    frame.pop_back();
    frame[4] = 7;  // The final match crosses the declared output boundary.
    reject(frame);
    frame[4] = 8;
    frame[frame.size() - 2] = 0;  // Zero distance.
    reject(frame);
    frame[frame.size() - 2] = 2;  // Only one byte is available.
    reject(frame);
    std::fill(frame.begin() + 4, frame.begin() + 12, 0xff);
    reject(frame);
}

void test_limits() {
    static_assert(ppc::kDefaultMaxOutputSize == 256u * 1024 * 1024);
    static_assert(PPC_DEFAULT_MAX_OUTPUT_SIZE == ppc::kDefaultMaxOutputSize);
    const auto empty = round_trip({});
    const Bytes source(4096, 'q');
    const auto frame = round_trip(source);
    Bytes out;
    std::string error;
    CHECK(ppc::decode_lz_limited(empty.data(), empty.size(), &out, &error, 0));
    CHECK(out.empty());
    CHECK(!ppc::decode_lz_limited(frame.data(), frame.size(), &out, &error, 0));
    CHECK(!ppc::decode_lz_limited(frame.data(), frame.size(), &out, &error, source.size() - 1));
    CHECK(error == ppc::kOutputLimitError);
    CHECK(out.empty());
    CHECK(ppc::decode_lz_limited(frame.data(), frame.size(), &out, &error, source.size()));
    CHECK(out == source);
    CHECK(!ppc::decode_lz(frame.data(), frame.size(), nullptr, nullptr));
    const Bytes large = {'P', 'P', 'C', '1', 1, 0, 0, 0x10, 0, 0, 0, 0};
    CHECK(!ppc::decode_lz(large.data(), large.size(), &out, &error));
    CHECK(error == ppc::kOutputLimitError);
}

void test_abi() {
    const Bytes input(132, 'A');
    const auto expected = round_trip(input);
    const ppc_view_t raw{input.data(), input.size()};
    const ppc_view_t encoded{expected.data(), expected.size()};
    ppc_buffer_t buffer{};
    ppc_params_t params{};
    params.window_kib = 65;
    CHECK(ppc_encode(raw, &buffer, &params).code == PPC_BADARG);
    CHECK(ppc_encode({nullptr, 1}, &buffer, nullptr).code == PPC_BADARG);
    CHECK(ppc_decode(encoded, nullptr).code == PPC_BADARG);
    CHECK(ppc_decode_limited(encoded, &buffer, input.size() - 1).code == PPC_ERR);
    CHECK(buffer.data == nullptr);
    CHECK(ppc_decode_limited(encoded, &buffer, input.size()).code == PPC_OK);
    CHECK(buffer.data != nullptr);
    CHECK(buffer.size == input.size());
    CHECK(std::equal(input.begin(), input.end(), buffer.data));
    ppc_free(buffer.data);

    Bytes storage(input.size(), 0x5a);
    buffer = {storage.data(), 0, input.size() - 1};
    CHECK(ppc_decode(encoded, &buffer).code == PPC_NOMEM);
    CHECK(buffer.size == input.size());
    CHECK(storage == Bytes(input.size(), 0x5a));
    buffer = {storage.data(), 0, storage.size()};
    CHECK(ppc_encode(raw, &buffer, nullptr).code == PPC_OK);
    CHECK(buffer.size == expected.size());
    CHECK(std::equal(expected.begin(), expected.end(), storage.begin()));
}

}  // namespace

int main() {
    try {
        test_round_trips();
        test_window();
        test_rejection();
        test_limits();
        test_abi();
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
    return 0;
}
