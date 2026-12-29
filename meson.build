project('oparroy', 'cpp',
  version: '0.1.0',
  meson_version: '>=1.3',
  default_options: [
    'cpp_std=c++23',
    # warning_level=3 is exactly -Wall -Wextra -Wpedantic for both clang
    # and gcc; with werror the set matches freestanding_flags below.
    'warning_level=3',
    'werror=true',
    # plain: meson injects no -O/-g — build flavors are chosen per build
    # dir at setup time (release for coverage measurement, etc.). This also
    # dodges the nix cc-wrapper's fortify hardening, which appends
    # -D_FORTIFY_SOURCE=2 after all user flags whenever it sees an
    # explicit -O (meson's debug -O0 included) — glibc's features.h then
    # #errors under -Werror, and freestanding has no libc for fortify to
    # call into anyway.
    'buildtype=plain',
  ],
)

if get_option('sim_only')
  subdir('circuits')
  subdir_done()
endif

# Freestanding flag set (code-std-cpp.md#1-language-and-toolchain) — the single source, replacing
# scripts/freestanding-flags.sh. Meson targets get -std=c++23
# -Wall -Wextra -Wpedantic -Werror from default_options above; custom
# compiles (the KLEE bitcode targets in firmware/protocol and
# firmware/node) must compose the full set by hand: ['-std=c++23',
# '-Wall', '-Wextra', '-Wpedantic', '-Werror'] + freestanding_flags +
# repro_flags.
freestanding_flags = [
  '-ffreestanding',
  '-fno-exceptions',
  '-fno-rtti',
  '-Wconversion',
  '-Wsign-conversion',
  '-Wdouble-promotion',
  '-Wshadow',
  '-Wundef',
  '-Wswitch-enum',
  '-Wold-style-cast',
  '-Wcast-qual',
  '-Wnull-dereference',
]

# Reproducibility (DESIGN.md §8): same source tree + same flake.lock
# must give byte-identical artifacts on any machine, so no build paths
# may leak into outputs. -ffile-prefix-map covers debug and macro
# prefix maps too.
repro_flags = [
  '-ffile-prefix-map=' + meson.project_source_root() + '=/src/oparroy',
  '-ffile-prefix-map=' + meson.project_build_root() + '=/build/oparroy',
]

add_project_arguments(freestanding_flags + repro_flags, language: 'cpp')

if not meson.is_cross_build()
  # Configure-time existence check; proofs run through
  # scripts/klee-prove.
  klee = find_program('klee')

  # Bitcode recipe: the meson-covered part of the freestanding set plus
  # freestanding_flags + repro_flags composed by hand — see the
  # freestanding_flags comment above. The nix cc-wrapper enables -O2.
  # Keep the proofs scalar to avoid ShuffleVector instructions.
  # KLEE 3.3 lowers memory intrinsics and strips lifetime markers.
  klee_bitcode_flags = [
    '-std=c++23', '-Wall', '-Wextra', '-Wpedantic', '-Werror',
  ] + freestanding_flags + repro_flags + [
    # Marks the proof build for lib/verify.hpp: VERIFY becomes
    # klee_report_error, so a reachable contract violation is a proof
    # failure with a counterexample.
    '-DOPARROY_KLEE',
    '-fno-vectorize', '-fno-slp-vectorize',
    '-emit-llvm', '-c',
  ]

  # Every subdir's run_targets accumulate here; the alias is created
  # after the last subdir.
  klee_proofs = []
endif

if meson.is_cross_build() and host_machine.cpu() == 'rv32imac'
  subdir('firmware/x035')
else
  subdir('firmware/lib')
  subdir('firmware/protocol')
  subdir('firmware/node')
  subdir('circuits')
endif

if not meson.is_cross_build()
  subdir('firmware/x035')
  subdir('firmware/supervisor')
  # ninja klee-proofs: run every KLEE proof (protocol core, node
  # runtime).
  alias_target('klee-proofs', klee_proofs)
endif

# Reproducibility gate (DESIGN.md §8): builds every configuration twice
# and compares artifact hashes — a mismatch is red like a failing test.
run_target('check-reproducible',
  command: find_program('scripts/check-reproducible'),
)

# Coverage on the release build (DESIGN.md §8, SQLite doctrine): branch
# coverage of the release-optimized freestanding configuration, driven
# by the meson test suite.
run_target('coverage-release',
  command: find_program('scripts/coverage-release'),
)
