SECTIONS
{
  .text 0 : { *(.text.start) *(.text) *(.rodata .rodata.*) *(.text.unlikely .text.*) }
  /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) }
}
