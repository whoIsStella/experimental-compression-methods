#include "ppc/ppc.h"
#include <cstdio>
#include <vector>
#include <fstream>
#include <iostream>

static std::vector<uint8_t> read_all(const char* path){
  std::ifstream f(path, std::ios::binary); f.seekg(0,std::ios::end);
  size_t n=f.tellg(); f.seekg(0); std::vector<uint8_t> buf(n);
  f.read((char*)buf.data(), n); return buf;
}
static void write_all(const char* path, const std::vector<uint8_t>& v){
  std::ofstream f(path, std::ios::binary); f.write((char*)v.data(), v.size());
}

int main(int argc, char** argv){
  if (argc<4){ std::cerr<<"usage: ppc c|d in out\n"; return 2; }
  auto mode = argv[1], in_path = argv[2], out_path = argv[3];
  auto in = read_all(in_path);
  ppc_buf_t out{nullptr,0,0};
  ppc_status_t st;
  if (mode[0]=='c'){
    ppc_params_t p{0,9,64,16,0};
    st = ppc_encode(ppc_view_t{in.data(), (uint64_t)in.size()}, &out, &p);
  } else {
    st = ppc_decode(ppc_view_t{in.data(), (uint64_t)in.size()}, &out);
  }
  if (st.code!=PPC_OK){ std::cerr<<"error: "<<st.msg<<"\n"; return 1; }
  std::vector<uint8_t> outv(out.data, out.data+out.size);
  write_all(out_path, outv);
  ppc_free(out.data);
  return 0;
}
