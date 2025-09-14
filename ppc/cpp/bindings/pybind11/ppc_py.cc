#include <pybind11/pybind11.h>
#include "ppc/ppc.h"
namespace py = pybind11;

PYBIND11_MODULE(ppc_cpp, m) {
  m.def("encode", [](py::bytes b, int level){ /* call ppc_encode via ABI */ return py::bytes(/* bitstream */); });
  m.def("decode", [](py::bytes bs){ /* ... */ return py::bytes(/* raw */); });
}
