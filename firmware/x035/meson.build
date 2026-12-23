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
