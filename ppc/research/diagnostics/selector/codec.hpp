// Exact directional and shared-window reference encoders, plus a bounded selector.
// The public entry point is encode(). See README.md for the compact wire formats.
#pragma once
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstring>
#include <cstdlib>
#include <stdexcept>
#include <zlib.h>

namespace acr {
using Byte = std::uint8_t;
using Mask = std::uint64_t;
constexpr int K = 4, Max = 64;
enum class Policy { directional, selector, adaptive, exhaustive };
enum Mode { raw, forward, reverse, pinned_forward, pinned_reverse, shared };

struct Frame {
    std::array<Byte, Max + 11> data;
    int size;
    int attempts;
};
struct Step {
    std::int8_t move;   // Negative extends left, positive extends right.
    std::int8_t source; // Absolute position, or -1 for literal.
};
struct Plan {
    int price, seed, count;
    Mode mode;
    Step steps[Max];
    void reset(Mode m, int a, int size) {
        price = size; seed = a; count = 0; mode = m;
    }
    void append(int step, int source) {
        steps[count++] = {std::int8_t(step), std::int8_t(source)};
    }
};
inline void improve(Plan &best, const Plan &p) {
    if (p.price >= best.price) return;
    best.reset(p.mode, p.seed, p.price);
    best.count = p.count;
    std::copy_n(p.steps, p.count, best.steps);
}

inline Mask low(int n) { return n == 64 ? ~Mask{0} : (Mask{1} << n) - 1; }
inline Mask span(int i, int j) { return low(j) & ~low(i); }
inline int first_bit(Mask mask) { return __builtin_ctzll(mask); }
inline int last_bit(Mask mask) { return 63 - __builtin_clzll(mask); }

// All matches start with a disjoint equal four-byte string. Hash collisions
// only affect search time. Each edge is indexed in both directions.
struct Index {
    const Byte *data;
    int n, w;
    Mask peers[Max] = {}, starts = 0;
    bool nearby = false;
    Index(const Byte *bytes, int size, int width) : data(bytes), n(size), w(width) {
        std::int8_t bucket[128], next[Max];
        std::memset(bucket, -1, sizeof(bucket));
        for (int j = 0; j <= n-K; ++j) {
            std::uint32_t word;
            std::memcpy(&word, data+j, K);
            unsigned key = (word * 2654435761u) >> 25;
            for (int i = bucket[key]; i >= 0; i = next[i]) {
                if (j-i < K || std::memcmp(data+i, data+j, K)) continue;
                nearby |= j-i <= K+2*w;
                peers[j] |= Mask{1} << i;
                peers[i] |= Mask{1} << j;
                starts |= (Mask{1} << i) | (Mask{1} << j);
            }
            next[j] = bucket[key];
            bucket[key] = std::int8_t(j);
        }
    }
    Mask live(int lo, int hi, int a) const {
        const int left = a-lo, right = hi-a-K;
        const int p = std::min(left, std::max(w, 2*w-right));
        const int q = std::min(right, std::max(w, 2*w-left));
        return span(a, a+K) | span(lo, lo+p) | span(hi-q, hi);
    }
};
struct Match {
    int len = 0, edge = -1; // edge is the exclusive source end for leftward copies.
    int source(int length, bool left) const { return left ? edge-length : edge; }
};
inline Match longest(const Index &x, Mask live, int at, bool left, int limit) {
    Match best;
    if (limit < K) return best;
    const int pos = left ? at-K : at;
    Mask candidates = x.peers[pos];
    if (!candidates) return best;
    Mask pairs = live & (live >> 1);
    candidates &= pairs & (pairs >> 2);
    while (candidates) {
        int s = first_bit(candidates);
        candidates &= candidates - 1;
        int len = K;
        if (left) {
            while (len < limit && s+K > len && (live & (Mask{1} << (s+K-len-1)))
                   && x.data[at-len-1] == x.data[s+K-len-1]) ++len;
        } else {
            while (len < limit && s+len < x.n && (live & (Mask{1} << (s+len)))
                   && x.data[at+len] == x.data[s+len]) ++len;
        }
        if (len > best.len) best = {len, left ? s+K : s};
        if (len == limit) break;
    }
    return best;
}

// Cost is beyond the common 11 bytes (magic, two lengths, CRC, mode).
// A single directional literal of length 64 is always dominated by raw.
// A running minimum of cost[p]-p therefore covers every useful literal.
inline void directional(const Index &x, Mode mode, Plan &best) {
    const bool pinned = mode >= pinned_forward;
    const bool left = mode == reverse || mode == pinned_reverse;
    const int seed_len = pinned ? K : 0, n = x.n;
    const int width = 2*x.w + (pinned ? 0 : K);
    const Mask seed = left ? span(n-seed_len,n) : low(seed_len);
    int c[Max+1];
    Step path[Max+1];
    std::fill_n(c, n+1, n+1);
    c[seed_len] = seed_len;
    int origin = seed_len;
    for (int t = seed_len; t <= n; ++t) {
        int literal = c[origin] + (t-origin) + 1;
        if (literal < c[t]) {
            c[t] = literal;
            path[t] = {std::int8_t(t-origin), -1};
        }
        if (c[t]-t < c[origin]-origin) origin = t;
        if (t < K || t+K > n) continue;
        const int at = left ? n-t : t;
        Mask live = seed | (left ? span(at, std::min(n, at+width))
                                 : span(std::max(0, at-width), at));
        Match m = longest(x, live, at, left, std::min(n-t, K+2*x.w));
        for (int len = K; len <= m.len; ++len) {
            if (c[t]+2 >= c[t+len]) continue;
            c[t+len] = c[t]+2;
            path[t+len] = {std::int8_t(len), std::int8_t(m.source(len, left))};
        }
    }
    if (c[n] >= best.price) return;
    best.reset(mode, left ? n-seed_len : 0, c[n]);
    for (int t = n; t > seed_len; t -= path[t].move) {
        const auto p = path[t];
        best.append(left ? -p.move : p.move, p.source);
    }
    std::reverse(best.steps, best.steps+best.count);
}

inline int tag_price(int len) { return (len > 0) + (len >= 32); }

// At most 31 * 31 interval states for any one seed. A longer match can
// always be shortened at the same source edge for the same two-byte cost.
struct Cell { Byte price; Step step; };
[[gnu::noinline]] inline void exact_adaptive(const Index &x, Plan &best) {
    Cell cells[31*31];
    for (int a = 0; a <= x.n-K; ++a) {
        const int tail = x.n-a-K, stride = tail+1;
        cells[0] = {0,{0,-1}};
        for (int l = 0; l <= a; ++l) {
            for (int r = 0; r <= tail; ++r) {
                if (!l && !r) continue;
                const int idx = l*stride + r;
                const Mask live = x.live(l,x.n-r,a);
                Cell opt{127, {0,-1}};
                auto extend = [&](bool left, int limit, int increment, int at) {
                    if (limit == 0) return;
                    Match m = longest(x, live, at, left, std::min(limit, K+2*x.w));
                    for (int len = 1; len <= limit; ++len) {
                        bool copy = len >= K && len <= m.len;
                        int v = cells[idx-len*increment].price +
                                (copy ? 2 : len + tag_price(len));
                        if (v < opt.price) {
                            opt = {Byte(v), {std::int8_t(left ? -len : len),
                                   std::int8_t(copy ? m.source(len,left) : -1)}};
                        }
                    }
                };
                extend(true,l,stride,l);
                extend(false,r,1,x.n-r);
                cells[idx] = opt;
            }
        }
        int idx = a*stride + tail;
        if (K+cells[idx].price >= best.price) continue;
        best.reset(shared,a,K+cells[idx].price);
        while (idx) {
            Step s = cells[idx].step;
            best.append(s.move,s.source);
            idx -= s.move < 0 ? -s.move*stride : s.move;
        }
    }
}

// Find distant equal runs without another index. A useful candidate seeds
// just past the first run, decodes through the second, then copies left.
struct Candidate {
    int i, j, len, score;
    bool better(Candidate c) const {
        return score > c.score || (score == c.score && len > c.len);
    }
};

struct Greedy {
    const Index &x;
    Plan plan;
    int lo, hi;
    Greedy(const Index &index, int seed) : x(index), lo(seed), hi(seed+K) {
        plan.reset(shared,seed,K);
    }
    void extend(bool left, int len, int src) {
        if (!len) return;
        if (left) lo -= len;
        else hi += len;
        plan.price += src >= 0 ? 2 : len+tag_price(len);
        plan.append(left ? -len : len, src);
    }
    void fill(bool left, int stop) {
        while (true) {
            int edge = left ? lo : hi;
            int remaining = left ? edge-stop : stop-edge;
            if (remaining < K) {
                extend(left,remaining,-1);
                return;
            }
            Mask possible = x.starts & (left ? span(stop,edge-K+1) : span(edge,stop-K+1));
            Match m;
            int at = 0;
            while (possible) {
                int pos = left ? last_bit(possible) : first_bit(possible);
                possible ^= Mask{1} << pos;
                at = left ? pos+K : pos;
                Mask resident = x.live(left ? at : lo, left ? hi : at,plan.seed);
                int limit = std::min(left ? at-stop : stop-at, K+2*x.w);
                m=longest(x,resident,at,left,limit);
                if (m.len) break;
            }
            if (!m.len) {
                extend(left,remaining,-1);
                return;
            }
            extend(left,left ? edge-at : at-edge,-1);
            extend(left,m.len,m.source(m.len,left));
        }
    }
};

inline int select_candidates(const Index &x, Plan &best) {
    // Rank by the savings of a single copy with literal surroundings.
    // Allow three bytes of slack for a second match. This filter is a
    // heuristic. Losing a candidate can never replace the incumbent.
    const int saved = x.n-best.price;
    if (saved > 2*x.w) return 0;
    Candidate top[2] = {{0,0,0,-128},{0,0,0,-128}};
    Mask starts = x.starts & ~low(2*x.w+K+1);
    while (starts) {
        int j = first_bit(starts);
        starts &= starts-1;
        int i = first_bit(x.peers[j]);
        if (j-i <= 2*x.w+K) continue;
        int len = K, cap = std::min(2*x.w,x.n-j);
        while (len < cap && x.data[i+len] == x.data[j+len]) ++len;
        if (len == K && x.w > 2) continue;
        int score = len-2-tag_price(i)-tag_price(j-i-K)-tag_price(x.n-j-len);
        if (score+3 < saved) continue;
        Candidate c{i,j,len,score};
        if (c.better(top[0])) {
            if (i+len != top[0].i+top[0].len) top[1] = top[0];
            top[0] = c;
        } else if (i+len != top[0].i+top[0].len && c.better(top[1])) top[1] = c;
    }
    int attempts = 0;
    for (Candidate c : top) {
        if (!c.len) break;
        ++attempts;
        Greedy g(x,c.i+c.len);
        g.fill(false,c.j+c.len);
        // No left bytes yet. Even if j starts in the seed, the seed
        // plus the rightmost 2W bytes contain this entire source.
        g.extend(true,c.len,c.j);
        g.fill(true,0);
        g.fill(false,x.n);
        improve(best,g.plan);
    }
    return attempts;
}

inline Frame render(const Index &x, const Plan &p, int attempts) {
    Frame frame;
    frame.size = p.price+11;
    frame.attempts = attempts;
    Byte *out = frame.data.data();
    std::memcpy(out,p.mode==shared ? "ACY1" : "ACX1",4);
    out[4]=Byte(x.n);
    out[5]=Byte(p.price+1);
    auto crc = ::crc32(0, x.data, x.n);
    for (int i = 0; i < 4; ++i) out[6+i]=Byte(crc >> (8*i));
    if (p.mode == raw) {
        out[10]=0;
        std::memcpy(out+11,x.data,x.n);
        return frame;
    }
    const int widx = x.w == 2 ? 0 : x.w == 4 ? 1 : 2;
    const bool anchor = p.mode==shared;
    out[10]=Byte(anchor ? 1+61*widx+p.seed : 184+4*widx+p.mode-1);
    int lo = p.seed, hi = lo + (p.mode >= pinned_forward ? K : 0);
    int pos = 11;
    if (hi > lo) {
        std::memcpy(out+pos,x.data+lo,K);
        pos += K;
    }
    for (int i=0; i < p.count; ++i) {
        Step s=p.steps[i];
        int len = std::abs(int(s.move));
        bool copy = s.source >= 0;
        int tag = anchor ? (len*4 + 2*copy + (s.move>0)) : (len*2 + copy);
        out[pos++] = Byte(tag < 128 ? tag : 128+(tag&127));
        if (tag >= 128) out[pos++] = Byte(tag>>7);
        int start = s.move > 0 ? hi : lo-len;
        if (copy) out[pos++] = Byte(!anchor && s.move<0 ? x.n-s.source-len : s.source);
        else {
            std::memcpy(out+pos,x.data+start,len);
            pos += len;
        }
        if (s.move > 0) hi += len;
        else lo -= len;
    }
    if (pos != frame.size || lo || hi != x.n) throw std::logic_error("invalid parse");
    return frame;
}

inline Frame encode(const Byte *bytes, int n, int w, Policy policy = Policy::selector) {
    if (!bytes || n < 32 || n > Max || (w!=2 && w!=4 && w!=8))
        throw std::invalid_argument("expected 32..64 bytes and W=2,4,8");
    Index x(bytes,n,w);
    Plan best;
    best.reset(raw,0,n);
    int attempts = 0;
    if (x.starts) {
        if (policy != Policy::adaptive) {
            // A source beyond the rolling budget must be wholly within
            // the pinned endpoint. A four-byte seed leaves just one start.
            if (x.nearby) {
                directional(x,forward,best);
                directional(x,reverse,best);
            }
            if (x.nearby || x.peers[0]) directional(x,pinned_forward,best);
            if (x.nearby || x.peers[n-K]) directional(x,pinned_reverse,best);
        }
        if (policy == Policy::selector) attempts = select_candidates(x,best);
        if (policy == Policy::adaptive || policy == Policy::exhaustive) exact_adaptive(x,best);
    }
    return render(x,best,attempts);
}
} // namespace acr
