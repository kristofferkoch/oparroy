# Protocol core: the host-testable cut-through logic of
# DESIGN.md §2, KLEE-proved and fuzzed per §8. Header-only constexpr, so
# each KLEE harness compiles to bitcode as a single TU; protocol.cpp is
# the translation unit that keeps the GCC cross build (rv32ec) and
# clang-tidy compiling the same headers. fuzz/ holds the libFuzzer
# harnesses and fault-injection shims.

static_library('protocol', 'protocol.cpp')

if not meson.is_cross_build()
  test('dual-rx', executable('dual-rx-test',
    ['test_dual_rx.cpp', '../lib/test_main.cpp'],
  ), suite: 'firmware')

  test('enum-wire', executable('enum-wire-test',
    ['test_enum_wire.cpp', '../lib/test_main.cpp'],
  ), suite: 'firmware')

  foreach proof : ['cell', 'cut_through', 'dual_rx', 'echo', 'enum', 'garbage', 'rx', 'tx']
    bc = custom_target('klee-' + proof + '-bc',
      input: 'klee' / (proof + '.cpp'),
      output: proof + '.bc',
      # custom_target scans no includes; list the header-only core by
      # hand or a header edit would rerun klee on stale bitcode.
      depend_files: [
        'dual_rx.hpp',
        'bits.hpp', 'cell.hpp', 'enum.hpp', 'node.hpp', 'rx.hpp', 'tx.hpp',
        '..' / 'lib' / 'array.hpp',
        '..' / 'lib' / 'klee.hpp',
        '..' / 'lib' / 'range.hpp',
        '..' / 'lib' / 'span.hpp',
        '..' / 'lib' / 'verify.hpp',
      ],
      command: meson.get_compiler('cpp').cmd_array() + klee_bitcode_flags + [
        '@INPUT@', '-o', '@OUTPUT@',
      ],
      build_by_default: true,
    )
    klee_proofs += run_target('klee-' + proof,
      command: [
        files('../../scripts/klee-prove'),
        meson.current_build_dir() / ('klee-out-' + proof),
        '--entry-point=klee_' + proof,
        bc,
      ],
    )
  endforeach

  # Fuzz harnesses (DESIGN.md §8 — alongside KLEE, not instead of it):
  # libFuzzer + ASan/UBSan over the same protocol core, driven by the
  # fault-injection shims in fuzz/fuzz.hpp. -O1 (the fuzz_optimization
  # default) because buildtype=plain injects no optimization and the
  # fuzzer wants some; scripts/coverage-release sets -O2 so coverage is
  # measured at the release optimization. The entry point is the
  # engine-agnostic LLVMFuzzerTestOneInput, so AFL++'s compat driver
  # can reuse these harnesses unchanged.
  fuzz_flags = ['-fsanitize=fuzzer,address,undefined', get_option('fuzz_optimization')]
  fuzz_runs = []
  foreach harness : ['cell', 'cut_through', 'node', 'ring', 'ring_tx', 'rx', 'tx']
    fuzz_exe = executable('fuzz-' + harness, 'fuzz' / (harness + '.cpp'),
      cpp_args: fuzz_flags,
      link_args: fuzz_flags,
    )
    fuzz_runs += run_target('fuzz-' + harness,
      command: [
        files('../../scripts/fuzz-run'),
        meson.current_build_dir() / ('fuzz-out-' + harness),
        meson.current_source_dir() / 'fuzz' / 'corpus' / harness,
        fuzz_exe,
      ],
    )
    # The seed corpora double as the meson test suite: -runs=0 executes
    # every seed once (no mutation, no corpus writes), so `meson test`
    # is the regression pass scripts/coverage-release measures (§8:
    # coverage of the release configuration, driven by the test suite).
    test('fuzz-' + harness, fuzz_exe,
      args: ['-runs=0', meson.current_source_dir() / 'fuzz' / 'corpus' / harness],
      suite: 'firmware',
    )
  endforeach

  # ninja fuzz: bounded regression runs of every fuzz harness.
  alias_target('fuzz', fuzz_runs)
endif
