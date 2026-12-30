static_library('x035-duplex', 'duplex.cpp')
x035_ac_framing = static_library('x035-ac-framing', ['ac_framing.cpp', 'link_scheduler.cpp'])

if not meson.is_cross_build()
  test('x035-link-scheduler', executable('x035-link-scheduler-test',
    ['test_link_scheduler.cpp', '../lib/test_main.cpp'],
    link_with: x035_ac_framing,
  ), suite: 'firmware')
  test('x035-link-tx-queue', executable('x035-link-tx-queue-test',
    ['test_link_tx_queue.cpp', '../lib/test_main.cpp'],
    link_with: x035_ac_framing,
  ), suite: 'firmware')
  test('x035-ac-framing', executable('x035-ac-framing-test',
    ['test_ac_framing.cpp', '../lib/test_main.cpp'],
    link_with: x035_ac_framing,
  ), suite: 'firmware')
  test('x035-loopback', executable('x035-loopback-test',
    ['test_loopback.cpp', '../lib/test_main.cpp'],
  ), suite: 'firmware')
  test('x035-duplex', executable('x035-duplex-test',
    ['test_duplex.cpp', '../lib/test_main.cpp'],
  ), suite: 'firmware')
  foreach proof : ['duplex', 'loopback']
    bc = custom_target('klee-' + proof + '-bc',
      input: 'klee_' + proof + '.cpp',
      output: proof + '.bc',
      depend_files: [
        'duplex.hpp', 'register_model.hpp', 'loopback.hpp',
        '../lib/array.hpp', '../lib/span.hpp', '../lib/range.hpp', '../lib/klee.hpp',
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

# Separate bench image. Select the C++ entry at assembly preprocessing
# time so the smoke reset path and its artifact audit stay unchanged.
loopback = executable('x035-loopback.elf',
  ['reset.S', 'loopback.cpp'],
  cpp_args: ['-Os', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables',
             '-Dx035_smoke=x035_loopback'],
  link_args: ['-T', meson.current_source_dir() / 'g8r6.ld', '-Wl,--build-id=none'],
  link_depends: layout,
)
custom_target('x035-loopback.bin',
  output: 'x035-loopback.bin',
  input: loopback,
  command: [find_program('riscv64-none-elf-objcopy'), '-O', 'binary',
            '@INPUT@', '@OUTPUT@'],
  build_by_default: true,
)
