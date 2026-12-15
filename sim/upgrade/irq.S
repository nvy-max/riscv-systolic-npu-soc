    .section .text
    .balign 4
    .global irq_entry
irq_entry:
    addi sp,sp,-16
    sw t0,0(sp)
    sw t1,4(sp)
    sw t2,8(sp)
    lui t0,0x70000
    lw t1,0x110(t0)
    sw t1,0x110(t0)
    lui t0,0x10000
    sw t1,40(t0)
    csrr t2,mcause
    sw t2,44(t0)
    lw t1,36(t0)
    addi t1,t1,1
    sw t1,36(t0)
    lw t0,0(sp)
    lw t1,4(sp)
    lw t2,8(sp)
    addi sp,sp,16
    mret
