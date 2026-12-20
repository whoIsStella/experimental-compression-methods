// Read one unframed 32..64 byte block. Write its selected binary frame.
#include "codec.hpp"
#include <cstdio>
#include <string>

int main(int argc, char **argv) {
    const std::string arg = argc == 2 ? argv[1] : "";
    const int w = arg=="2" ? 2 : arg=="4" ? 4 : arg=="8" ? 8 : 0;
    if (!w) {
        std::fputs("usage: encode {2|4|8} < block > frame\n",stderr);
        return 1;
    }
    acr::Byte data[acr::Max+1];
    int n=int(std::fread(data,1,sizeof data,stdin));
    if (n<32 || n>acr::Max || std::ferror(stdin)) {
        std::fputs("expected one 32..64 byte input\n",stderr);
        return 1;
    }
    const auto frame=acr::encode(data,n,w);
    if (std::fwrite(frame.data.data(),1,frame.size,stdout)!=size_t(frame.size)
        || std::fflush(stdout)) {
        std::fputs("output failure\n",stderr);
        return 1;
    }
}
