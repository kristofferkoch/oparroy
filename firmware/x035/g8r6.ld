/* User flash at its boot alias. Keep BOOT intact and PIOC unused.
 * datasheets/CH32X035/notes/startup.md#link-and-entry */
OUTPUT_FORMAT("elf32-littleriscv")
OUTPUT_ARCH(riscv)
ENTRY(x035_entry)

MEMORY {
    FLASH (rx) : ORIGIN = 0, LENGTH = 62K
    RAM (rw) : ORIGIN = 0x20000000, LENGTH = 20K
}

PHDRS {
    text PT_LOAD FLAGS(5);
    data PT_LOAD FLAGS(6);
}

SECTIONS {
    .text : {
        KEEP(*(.entry))
        *(.text .text.*)
        *(.rodata .rodata.* .srodata .srodata.*)
    } > FLASH :text
    ASSERT(x035_entry == ORIGIN(FLASH), "reset jump must start at zero")

    .vectors ALIGN(256) : {
        KEEP(*(.vectors))
    } > FLASH :text
    ASSERT(SIZEOF(.vectors) == 55 * 4, "wrong X035 vector count")

    .data : {
        __global_pointer$ = . + 0x800;
        data_begin = .;
        *(.data .data.* .sdata .sdata.*)
        . = ALIGN(4);
        data_end = .;
    } > RAM AT > FLASH :data
    data_load = LOADADDR(.data);
    ASSERT(data_load % 4 == 0, "unaligned initialization image")
    .bss (NOLOAD) : {
        bss_begin = .;
        *(.bss .bss.* .sbss .sbss.*)
        *(COMMON)
        . = ALIGN(4);
        bss_end = .;
    } > RAM :data
    stack_top = ORIGIN(RAM) + LENGTH(RAM);
    stack_bottom = stack_top - 2048;
    ASSERT(bss_end <= stack_bottom, "static data overlaps reserved stack")

    /DISCARD/ : {
        *(.comment .note* .eh_frame*)
    }
}
