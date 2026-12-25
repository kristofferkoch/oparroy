#include "link_scheduler.hpp"

#include "duplex.hpp"

// Compile both ports against the target MMIO accessors. Timeout is a
// diagnostic build parameter pending trace measurements on the kits.
template class x035::LinkScheduler<x035::Port::Left, 40, 60000>;
template class x035::LinkScheduler<x035::Port::Right, 40, 60000>;
