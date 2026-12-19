// Independent bottom-up oracle for ACR1 diagnostic samples, n=32..64,
// k=m=4, W=2,4,8. The output contains forced payload costs in bytes.
// There is no raw fallback or external frame envelope in this program.
#include <algorithm>
#include <cstdint>
#include <iostream>
#include <vector>
#include <sstream>
#include <stdexcept>
#include <string>

namespace {
using Mask = std::uint64_t;
constexpr int seed = 4;
constexpr int max_length = 64;
constexpr int impossible = 1000;

Mask low(int count) {
    return count == 64 ? ~Mask{0} : (Mask{1} << count) - 1;
}
Mask range(int start, int end) {
    return low(end) & ~low(start);
}

enum Mode {
    LR, RL, adaptive, unrestricted, rolling, pinned,
    initial_literal, split, split_with_side
};

struct Oracle {
    int n;
    int width;
    unsigned char data[max_length]{};
    Mask matches[max_length][max_length + 1]{};

    Oracle(const std::string& hex, int w)
        : n(static_cast<int>(hex.size() / 2)), width(w) {
        if (hex.size() % 2 || hex.size() < 64 || hex.size() > 128 ||
            hex.find_first_not_of("0123456789abcdef") != std::string::npos ||
            (w != 2 && w != 4 && w != 8)) {
            throw std::invalid_argument("invalid hex, length or window");
        }
        for (int i = 0; i < n; ++i)
            data[i] = static_cast<unsigned char>(std::stoi(hex.substr(i * 2, 2), nullptr, 16));
        for (int target = 0; target < n; ++target) {
            for (int len = seed; len <= n - target; ++len) {
                for (int source = 0; source + len <= n; ++source) {
                    if (std::equal(data + target, data + target + len, data + source))
                        matches[target][len] |= Mask{1} << source;
                }
            }
        }
    }

    int solve(Mode mode, int anchor, bool backwards = false, bool lend = false,
              std::vector<int>* plan = nullptr) const {
        // Starting at the rolling endpoint immediately after a four-byte
        // literal is equivalent to forcing that token. It is never pinned.
        const bool moving = mode == rolling || mode == initial_literal;
        const bool two_bit = mode == LR || mode == RL || mode == adaptive ||
                             mode == unrestricted || mode == split_with_side;
        const int k = mode == rolling ? 0 : seed;
        const int window = moving ? seed + 2 * width : 2 * width;
        const int header = mode == rolling ? 2 : (mode <= unrestricted ? 8 : 7);
        // For initial_literal, 7 = mode, budget, literal tag, four bytes.
        if (anchor < 0 || anchor + k > n ||
            (mode > unrestricted && anchor != (backwards ? n - k : 0)))
            throw std::invalid_argument("illegal starting interval");
        int d[max_length + 1][max_length + 1]{};
        int next[max_length + 1][max_length + 1];
        int from[max_length + 1][max_length + 1];
        for (int i = 0; i <= anchor; ++i) {
            for (int j = n; j >= anchor + k; --j) {
                if (i == 0 && j == n) continue;
                Mask live = moving ? 0 : range(anchor, anchor + k);
                if (mode == unrestricted) {
                    live = range(i, j);
                } else if (moving || mode == pinned) {
                    live |= backwards ? range(i, std::min(j, i + window))
                                      : range(std::max(i, j - window), j);
                } else if (lend) {
                    const int L = anchor - i, R = j - (anchor + k);
                    int p = std::min(L, std::max(width, window - R));
                    int q = std::min(R, std::max(width, window - L));
                    live |= range(i, i + p) | range(j - q, j);
                } else {
                    live |= range(i, std::min(j, i + width)) |
                            range(std::max(i, j - width), j);
                }

                int opt = impossible;
                for (int len = 1; len <= std::max(i, n - j); ++len) {
                    // All source coordinates fit one byte. A legal match
                    // replaces at least four verbatim bytes with one byte.
                    const int tag = 1 + (len >= (two_bit ? 32 : 64));
                    auto relax = [&](int target, int rest) {
                        const bool copy = len >= seed && (live & matches[target][len]);
                        int cost = rest + tag + (copy ? 1 : len);
                        if (cost >= opt) return;
                        opt = cost;
                        if (plan) {
                            next[i][j] = (target == j ? len : -len);
                            int source = -1;
                            if (copy) {
                                source = 0;
                                const Mask starts = live & matches[target][len];
                                while (!((starts >> source) & 1)) ++source;
                            }
                            from[i][j] = source;
                        }
                    };
                    if ((mode != RL || j == n) && i >= len)
                        relax(i - len, d[i - len][j]);
                    if ((mode != LR || i == 0) && j + len <= n)
                        relax(j, d[i][j + len]);
                    // For the next length the set bit must start a run of
                    // len+1 consecutive resident bytes in the current state.
                    live &= live >> 1;
                }
                if (opt == impossible)
                    throw std::runtime_error("no legal interval extension");
                d[i][j] = opt;
            }
        }
        if (plan) {
            int i = anchor, j = anchor + k;
            while (i != 0 || j != n) {
                const int step = next[i][j];
                plan->push_back(step);
                plan->push_back(from[i][j]);
                if (step < 0) i += step;
                else j += step;
            }
        }
        return d[anchor][anchor + k] + header;
    }

    void lending() const {
        for (Mode mode : {LR, RL, adaptive}) {
            int best = impossible, anchor = -1;
            for (int a = 0; a <= n - seed; ++a) {
                int cost = solve(mode, a, false, true);
                if (cost < best) { best = cost; anchor = a; }
                std::cout << cost << ' ';
            }
            std::vector<int> plan;
            if (solve(mode, anchor, false, true, &plan) != best)
                throw std::runtime_error("inconsistent lending plan");
            std::cout << anchor << ' ' << plan.size();
            for (int token : plan) std::cout << ' ' << token;
            std::cout << '\n';
        }
    }

    void print() const {
        for (Mode mode : {LR, RL, adaptive, unrestricted})
            for (int a = 0; a <= n - seed; ++a)
                std::cout << solve(mode, a) << ' ';
        for (Mode mode : {rolling, pinned, initial_literal, split, split_with_side}) {
            const int forward = solve(mode, 0);
            const int reverse = solve(mode, mode == rolling ? n : n - seed, true);
            std::cout << forward << ' ' << reverse << (mode == split_with_side ? '\n' : ' ');
        }
    }
};
} // namespace

int main(int argc, char** argv) {
    try {
        const bool lending = argc == 2 && std::string(argv[1]) == "--lend";
        if (argc != 1 && !lending) throw std::invalid_argument("expected optional --lend");
        std::string line, hex, extra;
        while (std::getline(std::cin, line)) {
            int w = 0;
            std::istringstream input(line);
            if (!(input >> hex >> w) || (input >> extra))
                throw std::invalid_argument("expected hex and window per line");
            Oracle solver(hex, w);
            if (lending) solver.lending();
            else solver.print();
        }
        if (!std::cin.eof() || !std::cout.flush())
            throw std::runtime_error("I/O failure");
    } catch (const std::exception& e) {
        std::cerr << "oracle failed: " << e.what() << '\n';
        return 1;
    }
}
