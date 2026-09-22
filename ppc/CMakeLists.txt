cmake_minimum_required(VERSION 3.19)
project(ppc LANGUAGES CXX C)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)

enable_testing()

add_subdirectory(cpp)

add_executable(ppc cli/main.cpp)
target_link_libraries(ppc PRIVATE ppc_cpp)
target_compile_options(ppc PRIVATE
  $<$<CXX_COMPILER_ID:GNU,Clang>:-Wall -Wextra -Wpedantic -Werror>
)
