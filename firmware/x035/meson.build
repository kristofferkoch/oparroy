static_library('x035-duplex', 'duplex.cpp')

if not meson.is_cross_build()
  test('x035-duplex', executable('x035-duplex-test',
    ['test_duplex.cpp', '../lib/test_main.cpp'],
  ), suite: 'firmware')
  bc = custom_target('klee-duplex-bc',
    input: 'klee_duplex.cpp',
    output: 'duplex.bc',
    depend_files: ['duplex.hpp', '../lib/array.hpp', '../lib/span.hpp', '../lib/range.hpp', '../lib/klee.hpp'],
    command: meson.get_compiler('cpp').cmd_array() + klee_bitcode_flags + [
      '@INPUT@', '-o', '@OUTPUT@',
    ],
    build_by_default: true,
  )
  klee_proofs += run_target('klee-duplex',
    command: [
      files('../../scripts/klee-prove'),
      meson.current_build_dir() / 'klee-out-duplex',
      '--entry-point=klee_duplex',
      bc,
    ],
  )
  subdir_done()
endif

layout = files('g8r6.ld')
image = executable('x035-smoke.elf',
  ['reset.S', 'smoke.cpp'],
  cpp_args: ['-Os', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables'],
  link_args: ['-T', meson.current_source_dir() / 'g8r6.ld', '-Wl,--build-id=none'],
  link_depends: layout,
)
binary = custom_target('x035-smoke.bin',
  output: 'x035-smoke.bin',
  input: image,
  command: [find_program('riscv64-none-elf-objcopy'), '-O', 'binary',
            '@INPUT@', '@OUTPUT@'],
  build_by_default: true,
)
custom_target('check-x035-smoke',
  input: [image, binary],
  output: 'x035-smoke-check.txt',
  command: [find_program('python3', native: true), files('check_image.py'),
            find_program('riscv64-none-elf-readelf'), '@INPUT@'],
  capture: true,
  build_by_default: true,
)
