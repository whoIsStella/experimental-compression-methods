cmake_minimum_required(VERSION 3.19)
project(ppc LANGUAGES CXX C)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)

enable_testing()

add_subdirectory(cpp)

add_executable(ppc cli/main.cpp)
target_link_libraries(ppc PRIVATE ppc_cpp)
if(CMAKE_CXX_COMPILER_ID MATCHES "^(GNU|Clang|AppleClang)$")
  target_compile_options(ppc PRIVATE -Wall -Wextra -Wpedantic -Werror)
endif()
