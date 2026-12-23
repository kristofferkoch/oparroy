#include "duplex.hpp"

// Compile the trial for both on-chip ports even before board bring-up.
// The count is a test size. Each instantiation takes its own buffers.
template class x035::Trial<x035::Port::Left, 32>;
template class x035::Trial<x035::Port::Right, 32>;
template x035::Trial<x035::Port::Left, 32> x035::on_chip<x035::Port::Left>(x035::Buffers<32>&);
template x035::Trial<x035::Port::Right, 32> x035::on_chip<x035::Port::Right>(x035::Buffers<32>&);
