#include "ppc/ppc.h"

#include <cstdint>
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <string>
#include <vector>

namespace {

std::vector<std::uint8_t> read_all(const std::string& path) {
    if (path == "-") {
        return {
            std::istreambuf_iterator<char>(std::cin),
            std::istreambuf_iterator<char>()
        };
    }

    std::ifstream input(path, std::ios::binary);
    if (!input) {
        throw std::runtime_error("could not open input: " + path);
    }

    return {
        std::istreambuf_iterator<char>(input),
        std::istreambuf_iterator<char>()
    };
}

void write_all(
    const std::string& path,
    const std::vector<std::uint8_t>& data
) {
    if (path == "-") {
        std::cout.write(
            reinterpret_cast<const char*>(data.data()),
            static_cast<std::streamsize>(data.size())
        );
        return;
    }

    std::ofstream output(path, std::ios::binary);
    if (!output) {
        throw std::runtime_error("could not open output: " + path);
    }
    output.write(
        reinterpret_cast<const char*>(data.data()),
        static_cast<std::streamsize>(data.size())
    );
}

}  // namespace

int main(int argc, char** argv) {
    if (argc != 4) {
        std::cerr << "usage: ppc c|d INPUT OUTPUT\n";
        return 2;
    }

    const std::string mode = argv[1];
    if (mode != "c" && mode != "d") {
        std::cerr << "mode must be c or d\n";
        return 2;
    }

    try {
        const auto input = read_all(argv[2]);

        ppc_buffer_t out{nullptr, 0, 0};
        ppc_status_t status{};

        if (mode == "c") {
            const ppc_params_t params{0, 1, 64, 0, 1};
            status = ppc_encode(
                ppc_view_t{input.data(), static_cast<std::uint64_t>(input.size())},
                &out,
                &params
            );
        } else {
            status = ppc_decode(
                ppc_view_t{input.data(), static_cast<std::uint64_t>(input.size())},
                &out
            );
        }

        if (status.code != PPC_OK) {
            std::cerr << "error: " << status.message << "\n";
            ppc_free(out.data);
            return 1;
        }

        std::vector<std::uint8_t> output;
        if (out.size != 0) {
            output.assign(out.data, out.data + out.size);
        }
        ppc_free(out.data);
        write_all(argv[3], output);
    } catch (const std::exception& error) {
        std::cerr << "error: " << error.what() << "\n";
        return 1;
    }

    return 0;
}
