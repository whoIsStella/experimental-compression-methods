add_library(ppc_cpp
  core_lz/lz_codec.cc
  abi/ppc_cpp_abi.cc
)

target_include_directories(ppc_cpp
  PUBLIC
    ${CMAKE_SOURCE_DIR}/include
  PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}
)

target_compile_options(ppc_cpp PRIVATE
  $<$<CXX_COMPILER_ID:GNU,Clang>:-Wall -Wextra -Wpedantic -Werror>
)

add_executable(ppc_cpp_tests tests/test_codec.cc)
target_link_libraries(ppc_cpp_tests PRIVATE ppc_cpp)
target_include_directories(ppc_cpp_tests PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})

add_test(NAME ppc_cpp_roundtrip COMMAND ppc_cpp_tests)
