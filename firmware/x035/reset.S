/* User boot alias. No clock, GPIO, option byte or peripheral changes.
 * datasheets/CH32X035/notes/startup.md#link-and-entry */
.section .entry,"ax"
.global x035_entry
x035_entry:
    .option push
    .option norvc
    j x035_reset
    .option pop

.section .vectors,"a"
.global x035_vectors
x035_vectors:
    .word x035_entry, 0, x035_trap, x035_trap
    .word 0, x035_trap, 0, 0
    .word x035_trap, x035_trap, 0, 0
    .word x035_trap, 0, x035_trap, 0
    .word x035_trap, x035_trap, x035_trap, 0
    .rept 35
    .word x035_trap
    .endr

.text
.global x035_reset
x035_reset:
    csrci mstatus, 8
    fence.i  /* WCH RM 7.5.2, synchronize the global interrupt mask. */
    .option push
    .option norelax
    la gp, __global_pointer$
    .option pop
    la sp, stack_top
    la t0, x035_vectors
    ori t0, t0, 3
    csrw mtvec, t0

    la a0, data_load
    la a1, data_begin
    la a2, data_end
1:
    bgeu a1, a2, 2f
    lw t0, 0(a0)
    sw t0, 0(a1)
    addi a0, a0, 4
    addi a1, a1, 4
    j 1b
2:
    la a1, bss_begin
    la a2, bss_end
3:
    bgeu a1, a2, 4f
    sw zero, 0(a1)
    addi a1, a1, 4
    j 3b
4:
    tail x035_smoke

/* Halt on an unexpected exception for the two-wire probe. */
.global x035_trap
x035_trap:
    j x035_trap
