// CLI for compact frames and paired single-thread measurements.
#include "codec.hpp"
#include <chrono>
#include <cstdio>
#include <iostream>
#include <numeric>
#include <random>
#include <string>
#include <time.h>
#include <vector>

using namespace acr;
using Block = std::vector<Byte>;
constexpr auto D = Policy::directional, S = Policy::selector;
constexpr auto A = Policy::adaptive, E = Policy::exhaustive;
constexpr const char *names[] = {"directional", "selector", "adaptive", "exhaustive"};

static std::vector<Block> read_blocks() {
    std::vector<Block> blocks;
    std::string line;
    while (std::getline(std::cin,line)) {
        if (line.size() < 64 || line.size() > 128 || line.size()%2 ||
            line.find_first_not_of("0123456789abcdef") != std::string::npos)
            throw std::invalid_argument("expected lowercase hex for a 32..64 byte block");
        Block block;
        for (size_t i=0; i<line.size(); i+=2)
            block.push_back(Byte(std::stoul(line.substr(i,2),nullptr,16)));
        blocks.push_back(std::move(block));
    }
    if (!std::cin.eof() || blocks.empty()) throw std::runtime_error("incomplete input");
    return blocks;
}

static void frames(const std::vector<Block> &blocks) {
    std::puts("id\twindow\tpolicy\tframe");
    for (size_t i=0; i<blocks.size(); ++i) {
        const auto &x = blocks[i];
        for (int w : {2,4,8}) for (Policy p : {D,S,A,E}) {
            Frame f=encode(x.data(),int(x.size()),w,p);
            std::printf("%zu\t%d\t%s\t",i,w,names[int(p)]);
            for (int k=0; k<f.size; ++k) std::printf("%02x",unsigned(f.data[k]));
            std::putchar('\n');
        }
    }
}

static long long cpu_ns() {
    timespec ts{};
    if (clock_gettime(CLOCK_THREAD_CPUTIME_ID,&ts)) throw std::runtime_error("thread clock");
    return ts.tv_sec * 1000000000LL + ts.tv_nsec;
}

struct Run {
    long long elapsed, cpu, bytes, attempts;
    std::uint64_t fingerprint;
};
using Clock = std::chrono::steady_clock;
[[gnu::noinline]] static Run run(const std::vector<Block> &blocks, const std::vector<size_t> &order,
                                 Policy policy, int w, int repeats) {
    long long bytes=0, attempts=0;
    std::uint64_t sum=0;
    auto cpu=cpu_ns();
    auto begin=Clock::now();
    for (int r=0; r<repeats; ++r) for (auto i : order) {
        const auto &b=blocks[i];
        Frame f=encode(b.data(),int(b.size()),w,policy);
        // Keep every emitted byte observable without timing disk or stdout.
        asm volatile("" : : "m"(f) : "memory");
        bytes += f.size;
        attempts += f.attempts;
        sum += unsigned(f.data[10])+unsigned(f.data[f.size-1]);
    }
    auto elapsed=std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-begin).count();
    return {elapsed,cpu_ns()-cpu,bytes,attempts,sum};
}

static void benchmark(const std::vector<Block> &blocks,int rounds) {
    std::vector<size_t> order(blocks.size());
    std::iota(order.begin(),order.end(),0);
    std::mt19937 gen(12345);
    std::puts("round\twindow\tpolicy\trepeats\tblocks\tbytes\tattempts\twall_ns\tcpu_ns\tcheck");
    for (int w : {2,4,8}) {
        int repeats[4];
        for (Policy p : {D,S,A,E}) {
            int n=1;
            while (run(blocks,order,p,w,n).cpu < 15000000 && n < 65536) n*=2;
            repeats[int(p)]=n;
        }
        repeats[0]=repeats[1]=std::max(repeats[0],repeats[1]);
        for (int r=0; r<rounds; ++r) {
            std::shuffle(order.begin(),order.end(),gen);
            std::array<Policy,4> policies = {D,S,A,E};
            if (r%2) std::swap(policies[0],policies[1]);
            if (r%4 >= 2) std::rotate(policies.begin(),policies.begin()+2,policies.end());
            for (auto p : policies) {
                int n=repeats[int(p)];
                auto result=run(blocks,order,p,w,n);
                std::printf("%d\t%d\t%s\t%d\t%zu\t%lld\t%lld\t%lld\t%lld\t%llu\n",
                            r,w,names[int(p)],n,blocks.size(),result.bytes,result.attempts,
                            result.elapsed,result.cpu,(unsigned long long)result.fingerprint);
            }
        }
        std::fflush(stdout);
    }
}

// ABBA pairs reduce sensitivity to local CPU frequency drift. Compare
// a common block order and pass count. Alternate which mode goes first.
static void paired(const std::vector<Block> &blocks,int rounds) {
    std::vector<size_t> order(blocks.size());
    std::iota(order.begin(),order.end(),0);
    std::mt19937 gen(45167);
    std::puts("round\twindow\tpolicy\trepeats\tblocks\tbytes\tattempts\twall_ns\tcpu_ns\tcheck");
    for (int w : {2,4,8}) {
        int n=1;
        while (run(blocks,order,D,w,n).cpu < 1250000 && n < 65536) n*=2;
        run(blocks,order,S,w,n);
        for (int r=0; r<rounds; ++r) {
            Run totals[2]{};
            for (int k=0; k<6; ++k) {
                std::shuffle(order.begin(),order.end(),gen);
                Policy first = (r+k)%2 ? S : D;
                Policy second = first==D ? S : D;
                for (auto p : {first,second,second,first}) {
                    auto a=run(blocks,order,p,w,n);
                    Run &t=totals[int(p)];
                    t.elapsed+=a.elapsed; t.cpu+=a.cpu; t.bytes+=a.bytes;
                    t.attempts+=a.attempts; t.fingerprint+=a.fingerprint;
                }
            }
            for (auto p : {D,S}) {
                const auto &t=totals[int(p)];
                std::printf("%d\t%d\t%s\t%d\t%zu\t%lld\t%lld\t%lld\t%lld\t%llu\n",
                            r,w,names[int(p)],n*12,blocks.size(),t.bytes,t.attempts,
                            t.elapsed,t.cpu,(unsigned long long)t.fingerprint);
            }
        }
        std::fflush(stdout);
    }
}

int main(int argc, char **argv) {
    try {
        auto blocks=read_blocks();
        if (argc==1) frames(blocks);
        else if (argc==3 && (std::string(argv[1])=="--bench" || std::string(argv[1])=="--paired")) {
            size_t last;
            int rounds=std::stoi(argv[2],&last);
            if (argv[2][last]) throw std::invalid_argument("invalid rounds");
            if (rounds<1 || rounds>1000) throw std::invalid_argument("rounds out of range");
            if (std::string(argv[1])=="--bench") benchmark(blocks,rounds);
            else paired(blocks,rounds);
        } else throw std::invalid_argument("usage: measure [--bench ROUNDS | --paired ROUNDS] < data.hex");
        if (std::fflush(stdout) || std::ferror(stdout)) throw std::runtime_error("output failure");
    } catch (const std::exception &e) {
        std::fprintf(stderr,"%s\n",e.what());
        return 1;
    }
}
