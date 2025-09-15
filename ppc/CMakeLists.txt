cmake_minimum_required(VERSION 3.19)
project(ppc LANGUAGES CXX C)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)

include_directories(${CMAKE_SOURCE_DIR}/include)

add_subdirectory(cpp)
add_executable(ppc cli/main.cpp)
target_link_libraries(ppc PRIVATE ppc_cpp)
