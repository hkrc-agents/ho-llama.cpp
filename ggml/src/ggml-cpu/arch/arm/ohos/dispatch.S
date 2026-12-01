// AAPCS64 entry: preserve integer/vector arguments and the indirect result
// register across the first selection call. After selection, tail-branch.
.text
.hidden ggml_ohos_cpu_table
.hidden ggml_ohos_cpu_select
.macro GGML_OHOS_ENTRY name, offset
.p2align 2
.global \name
.type \name, %function
\name:
    .cfi_startproc
1:
    adrp x9, ggml_ohos_cpu_table
    add x9, x9, :lo12:ggml_ohos_cpu_table
    ldar x9, [x9]
    cbz x9, 2f
    ldr x9, [x9, #\offset]
    br x9
2:
    stp x8, x30, [sp, #-208]!
    .cfi_def_cfa_offset 208
    .cfi_offset 30, -200
    stp x0, x1, [sp, #16]
    stp x2, x3, [sp, #32]
    stp x4, x5, [sp, #48]
    stp x6, x7, [sp, #64]
    stp q0, q1, [sp, #80]
    stp q2, q3, [sp, #112]
    stp q4, q5, [sp, #144]
    stp q6, q7, [sp, #176]
    bl ggml_ohos_cpu_select
    ldp q6, q7, [sp, #176]
    ldp q4, q5, [sp, #144]
    ldp q2, q3, [sp, #112]
    ldp q0, q1, [sp, #80]
    ldp x6, x7, [sp, #64]
    ldp x4, x5, [sp, #48]
    ldp x2, x3, [sp, #32]
    ldp x0, x1, [sp, #16]
    ldp x8, x30, [sp], #208
    .cfi_def_cfa_offset 0
    .cfi_restore 30
    b 1b
    .cfi_endproc
.size \name, .-\name
.endm
.section .note.GNU-stack,"",%progbits
.text
