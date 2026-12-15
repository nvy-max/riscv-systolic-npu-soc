    .section .text.start, "ax", @progbits
    .globl _start
    .type _start, @function

_start:
    la sp, __stack_top

    la a0, __data_load
    la a1, __data_start
    la a2, __data_end
    bgeu a1, a2, .Lclear_bss
.Lcopy_data:
    lw t0, 0(a0)
    sw t0, 0(a1)
    addi a0, a0, 4
    addi a1, a1, 4
    bltu a1, a2, .Lcopy_data

.Lclear_bss:
    la a0, __bss_start
    la a1, __bss_end
    bgeu a0, a1, .Lrun
.Lzero_word:
    sw zero, 0(a0)
    addi a0, a0, 4
    bltu a0, a1, .Lzero_word

.Lrun:
    call main
.Lhalt:
    j .Lhalt

    .size _start, . - _start
    .section .note.GNU-stack, "", @progbits
