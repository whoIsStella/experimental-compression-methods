#include "ppc/ppc.h"

#include <cerrno>
#include <charconv>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <memory>
#include <stdexcept>
#include <string>
#include <string_view>
#include <system_error>
#include <vector>

#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#include <process.h>
#else
#include <sys/stat.h>
#include <unistd.h>
#endif

namespace {

namespace fs = std::filesystem;
using File = std::unique_ptr<std::FILE, int (*)(std::FILE*)>;

[[noreturn]] void io_error(const char* action, const char* path) {
    const int code = errno ? errno : EIO;
    throw std::system_error(code, std::generic_category(), std::string(action) + path);
}

void check_destination(const char* source, const char* target) {
    const bool stdin_source = std::string_view(source) == "-";
    const bool stdout_target = std::string_view(target) == "-";
    if (!stdout_target) {
        const auto status = fs::symlink_status(target);
        if (!fs::exists(status)) {
            return;
        }
        if (!fs::is_regular_file(status)) {
            throw std::runtime_error(std::string("output must be a regular file: ") + target);
        }
        if (!stdin_source && fs::equivalent(source, target)) {
            throw std::runtime_error("input and output refer to the same file");
        }
    }
#ifndef _WIN32
    if (stdin_source || stdout_target) {
        // Also catch redirected standard streams that alias a named file.
        struct stat in{}, out{};
        if ((stdin_source ? ::fstat(STDIN_FILENO, &in) : ::stat(source, &in)) != 0 ||
            (stdout_target ? ::fstat(STDOUT_FILENO, &out) : ::stat(target, &out)) != 0) {
            io_error("cannot inspect stream for ", target);
        }
        if (S_ISREG(in.st_mode) && in.st_dev == out.st_dev && in.st_ino == out.st_ino) {
            throw std::runtime_error("input and output refer to the same file");
        }
    }
#endif
}

std::vector<std::uint8_t> read_all(const char* path) {
    File file(nullptr, &std::fclose);
    if (std::string_view(path) != "-") {
        file.reset(std::fopen(path, "rb"));
        if (!file) {
            io_error("cannot open input ", path);
        }
    }
    auto* stream = file ? file.get() : stdin;
    std::vector<std::uint8_t> data;
    std::uint8_t chunk[65536];
    while (const auto count = std::fread(chunk, 1, sizeof(chunk), stream)) {
        data.insert(data.end(), chunk, chunk + count);
    }
    if (std::ferror(stream) || !std::feof(stream)) {
        io_error("cannot read ", path);
    }
    if (file && std::fclose(file.release()) != 0) {
        io_error("cannot close input ", path);
    }
    return data;
}

void write_stream(std::FILE* stream, const char* path, const ppc_buffer_t& data) {
    if (data.size && std::fwrite(data.data, 1, data.size, stream) != data.size) {
        io_error("cannot write ", path);
    }
    if (std::fflush(stream) != 0 || std::ferror(stream)) {
        io_error("cannot flush ", path);
    }
}

File create_sibling(std::string& name) {
#ifdef _WIN32
    const auto prefix = name + std::to_string(::_getpid()) + "-";
    for (int attempt = 0; attempt < 128; ++attempt) {
        name = prefix + std::to_string(attempt);
        if (auto* file = std::fopen(name.c_str(), "wbx")) {
            return File(file, &std::fclose);
        }
        if (errno != EEXIST) {
            break;
        }
    }
#else
    name += "XXXXXX";
    const int fd = ::mkstemp(name.data());
    if (fd != -1) {
        if (auto* file = ::fdopen(fd, "wb")) {
            return File(file, &std::fclose);
        }
        const int saved = errno;
        ::close(fd);
        std::remove(name.c_str());
        errno = saved;
    }
#endif
    io_error("cannot create temporary output ", name.c_str());
}

void write_all(const char* source, const char* target, const ppc_buffer_t& data) {
    if (std::string_view(target) == "-") {
        write_stream(stdout, "stdout", data);
        return;
    }
    // A sibling ensures the rename stays on the destination filesystem.
    auto temp = (fs::path(target).parent_path() / ".ppc-").string();
    auto file = create_sibling(temp);
    try {
        write_stream(file.get(), target, data);
        if (std::fclose(file.release()) != 0) {
            io_error("cannot close output ", target);
        }
        check_destination(source, target);
        fs::rename(temp, target);
    } catch (...) {
        file.reset();
        std::remove(temp.c_str());
        throw;
    }
}

int usage() {
    std::fprintf(stderr, "usage: ppc c INPUT OUTPUT | ppc d [--max-output-bytes N] INPUT OUTPUT\n");
    return 2;
}

}  // namespace

int main(int argc, char** argv) {
    if (argc != 4 && argc != 6) {
        return usage();
    }
    const std::string_view mode = argv[1];
    if (mode != "c" && mode != "d") {
        return usage();
    }
    std::uint64_t limit = PPC_DEFAULT_MAX_OUTPUT_SIZE;
    if (argc == 6) {
        if (mode != "d" || std::string_view(argv[2]) != "--max-output-bytes") {
            return usage();
        }
        const std::string_view value = argv[3];
        const auto end = value.data() + value.size();
        const auto result = std::from_chars(value.data(), end, limit);
        if (result.ec != std::errc{} || result.ptr != end) {
            return usage();
        }
    }
    const char* source = argv[argc - 2];
    const char* target = argv[argc - 1];
    try {
#ifdef _WIN32
        if ((std::string_view(source) == "-" && ::_setmode(::_fileno(stdin), _O_BINARY) == -1) ||
            (std::string_view(target) == "-" && ::_setmode(::_fileno(stdout), _O_BINARY) == -1)) {
            io_error("cannot set binary mode for ", "standard stream");
        }
#endif
        check_destination(source, target);
        const auto input = read_all(source);
        const ppc_view_t view{input.data(), static_cast<std::uint64_t>(input.size())};
        const ppc_params_t params{0, 1, 64, 0, 1};
        ppc_buffer_t output{};
        const auto status = mode == "c"
            ? ppc_encode(view, &output, &params)
            : ppc_decode_limited(view, &output, limit);
        const std::unique_ptr<void, decltype(&ppc_free)> buffer(output.data, &ppc_free);
        if (status.code != PPC_OK) {
            std::fprintf(stderr, "error: %s\n", status.message);
            return 1;
        }
        write_all(source, target, output);
    } catch (const std::exception& error) {
        std::fprintf(stderr, "error: %s\n", error.what());
        return 1;
    }
    return 0;
}
