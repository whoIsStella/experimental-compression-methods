add_library(ppc_cpp
  core_lz/comprez_out_lz.cc
  entropy/rans_stub.cc
  container/container.cc
  abi/ppc_cpp_abi.cc
)
target_include_directories(ppc_cpp PUBLIC ${CMAKE_SOURCE_DIR}/include)
target_compile_definitions(ppc_cpp PRIVATE PPC_IMPL_CPP=1)
