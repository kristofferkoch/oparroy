layout = files('g8r6.ld')
image = executable('x035-smoke.elf',
  ['reset.S', 'smoke.cpp'],
  cpp_args: ['-Os', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables'],
  link_args: ['-T', meson.current_source_dir() / 'g8r6.ld', '-Wl,--build-id=none'],
  link_depends: layout,
)
custom_target('x035-smoke.bin',
  output: 'x035-smoke.bin',
  input: image,
  command: [find_program('riscv64-none-elf-objcopy'), '-O', 'binary',
            '@INPUT@', '@OUTPUT@'],
  build_by_default: true,
)
