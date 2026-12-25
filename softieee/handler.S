| Trap entry of the FPU emulator for the 68LC060.
|
| The saved state on the supervisor stack is d0-d7, a0-a6, a slot for a7 and
| the exception frame. Common instructions of user programs finish here and
| everything else is left to emulate() in emulator.c.
	.equ	SLOT, 60
	.equ	STATUS, 64
	.equ	NEXT, 66
	.equ	FORMAT, 70
	.equ	ADDRESS, 72
	.equ	FAULT, 76
	.equ	STATE_LONGS, 20
	.equ	GAP, 112
	.equ	DISABLED_FRAME, 0x402c
	.equ	SLOW_STATUS, 0xe000

	.equ	ThisTask, 276
	.equ	tc_MemEntry, 74
	.equ	ln_Name, 10
	.equ	ml_Address, 16

	.equ	IN_USE, 44
	.equ	FPCR, 48
	.equ	ENABLED, FPCR+2
	.equ	ROUNDING, FPCR+3
	.equ	FPSR, 52
	.equ	FPIAR, 56
	.equ	REGISTERS, 60
	.equ	REGISTER_SIZE, 12

	.equ	EXPONENT_SHIFT, 0x3f80
	.equ	STATUS_KEPT, 0x00ff00f8
	.equ	NEGATIVE, 0x08000000

	.globl	trap_entry, trap_return, execute, trampoline

	.macro	save_state
	subq.l	#4,%sp
	movem.l	%d0-%d7/%a0-%a6,-(%sp)
	.endm

	.text
	.balign	16
trap_entry:
	save_state
	move.l	%sp,%a5
	move.w	STATUS(%a5),%d0
	and.w	#SLOW_STATUS,%d0
	jbne	slow
	cmp.w	#DISABLED_FRAME,FORMAT(%a5)
	jbne	slow
	move.l	sysbase,%a0
	move.l	ThisTask(%a0),%a0
	move.l	tc_MemEntry(%a0),%d0
	jbeq	slow
	move.l	%d0,%a0
	cmp.l	#context_name,ln_Name(%a0)
	jbne	slow
	move.l	ml_Address(%a0),%a6
	tst.b	ENABLED(%a6)
	jbne	slow
	move.l	%usp,%a0
	move.l	%a0,SLOT(%a5)
	move.l	FAULT(%a5),%a2
	move.l	(%a2),%d7
	jbsr	dispatch
	tst.l	%d0
	jbne	slow
	move.l	SLOT(%sp),%a0
	move.l	%a0,%usp
	movem.l	(%sp)+,%d0-%d7/%a0-%a6
	addq.l	#4,%sp
trap_return:
	rte

| Work on a copy, so that a supervisor program can push registers.
slow:	lea	STATE_LONGS*4(%sp),%a0
	lea	-GAP(%sp),%sp
	lea	STATE_LONGS*4(%sp),%a1
	moveq	#STATE_LONGS-1,%d0
1:	move.l	-(%a0),-(%a1)
	dbf	%d0,1b
	move.l	%sp,-(%sp)
	jbsr	emulate
	move.l	%d0,%sp
	movem.l	(%sp)+,%d0-%d7/%a0-%a6
	rts

| int execute(state *, context *, u32 instruction)
execute:
	movem.l	%d2-%d7/%a2-%a6,-(%sp)
	movem.l	48(%sp),%a5-%a6
	move.l	56(%sp),%d7
	move.l	FAULT(%a5),%a2
	jbsr	dispatch
	movem.l	(%sp)+,%d2-%d7/%a2-%a6
	rts

| Allocate a context in user mode, then run the trapped instruction again.
trampoline:
	movem.l	%d0-%d1/%a0-%a1/%a6,-(%sp)
	move.w	%ccr,-(%sp)
	jbsr	create_context
	move.w	(%sp)+,%ccr
	movem.l	(%sp)+,%d0-%d1/%a0-%a1/%a6
	rts

| a0 = register number d0 of the FPU
	.macro	fp_register number, scratch, address
	move.l	\number,\scratch
	add.l	\scratch,\scratch
	add.l	\number,\scratch
	lea	REGISTERS(%a6,\scratch*4),\address
	.endm

| Emulate instruction d7 at a2 with state a5 and context a6. The next program
| counter and, for modes with extension words, the address are in the frame.
| Return zero in d0 unless the instruction is left to the caller.
dispatch:
	move.l	%d7,%d0
	swap	%d0
	sub.w	#0xf200,%d0
	and.l	#0xffff,%d0
	cmp.w	#0x40,%d0
	jbcc	branch
	tst.w	%d7
	jbmi	unhandled
	move.l	%d7,%d3
	moveq	#10,%d1
	lsr.l	%d1,%d3
	moveq	#7,%d1
	and.l	%d1,%d3
	move.l	%d7,%d2
	lsr.l	#7,%d2
	and.l	%d1,%d2
	fp_register %d2, %d1, %a4
	btst	#14,%d7
	jbeq	from_register
	btst	#13,%d7
	jbne	to_memory
	cmp.w	#7,%d3
	jbeq	constant
	moveq	#0x7f,%d6
	and.l	%d7,%d6
	lea	operations,%a3
	move.l	(%a3,%d6*4),%a3
	tst.l	%a3
	jbeq	unhandled
	jbsr	operand
	jbne	unhandled
	lea	format_routines,%a0
	move.l	(%a0,%d3*4),%a0
	jmp	(%a0)

from_register:
	btst	#13,%d7
	jbne	unhandled
	fp_register %d3, %d1, %a1

	moveq	#0x7f,%d6
	and.l	%d7,%d6
	lea	operations,%a3
	move.l	(%a3,%d6*4),%a3
	tst.l	%a3
	jbeq	unhandled

| Apply operation d6 with routine a3 to destination a4 and source a1.
operate:
	move.l	%a4,%a0
	cmp.w	#0x40,%d6
	jbcc	fixed_precision
	jsr	(%a3)
completed:
	st	IN_USE(%a6)
	move.l	%a2,FPIAR(%a6)
	moveq	#0,%d0
	rts
unhandled:
	moveq	#-1,%d0
	rts

fixed_precision:
	move.b	ROUNDING(%a6),%d4
	moveq	#0x3f,%d0
	and.b	%d4,%d0
	btst	#2,%d6
	jbeq	1f
	add.b	#0x40,%d0
1:	add.b	#0x40,%d0
	move.b	%d0,ROUNDING(%a6)
	jsr	(%a3)
	move.b	%d4,ROUNDING(%a6)
	jra	completed

constant:
	tst.w	%d0
	jbne	unhandled
	moveq	#0x7f,%d0
	and.l	%d7,%d0
	move.l	%a4,%a0
	jbsr	ExtMoveCR_entry
	jra	completed

to_memory:
	jbsr	operand
	jbne	unhandled
	move.l	%d7,%d1
	cmp.w	#7,%d3
	jbne	1f
	lsr.l	#4,%d1
	moveq	#7,%d0
	and.l	%d0,%d1
	move.l	(%a5,%d1*4),%d1
1:	add.b	%d1,%d1
	asr.b	#1,%d1
	extb.l	%d1
	move.l	%a4,%a0
	move.l	%d3,%d0
	jbsr	ExtToGeneric_entry
	jra	completed

| a1 = the operand of format d3 for the mode and register in d0. Return with
| the zero flag clear if the combination is invalid.
operand:
	move.w	%d0,%d1
	lsr.w	#3,%d1
	and.w	#7,%d0
	move.w	modes(%pc,%d1.w*2),%d1
	jmp	modes(%pc,%d1.w)
modes:
	.word	data_register-modes, invalid-modes, indirect-modes, increment-modes
	.word	decrement-modes, extended-modes, extended-modes, absolute-modes
data_register:
	moveq	#0x53,%d1
	btst	%d3,%d1
	jbeq	invalid
	lea	(%a5,%d0.w*4),%a1
	jra	small_offset
indirect:
	move.l	32(%a5,%d0.w*4),%a1
	cmp.w	%d0,%d0
	rts
increment:
	move.l	32(%a5,%d0.w*4),%a1
	jbsr	operand_size
	add.l	%d1,32(%a5,%d0.w*4)
	cmp.w	%d0,%d0
	rts
decrement:
	jbsr	operand_size
	sub.l	%d1,32(%a5,%d0.w*4)
	move.l	32(%a5,%d0.w*4),%a1
	cmp.w	%d0,%d0
	rts
absolute:
	cmp.w	#4,%d0
	jbeq	immediate
	jbhi	invalid
extended:
	move.l	ADDRESS(%a5),%a1
	cmp.w	%d0,%d0
	rts
immediate:
	btst	#13,%d7
	jbne	invalid
	lea	4(%a2),%a1
	cmp.w	#6,%d3
	jbne	1f
	addq.l	#1,%a1
1:	cmp.w	%d0,%d0
	rts
invalid:
	moveq	#1,%d1
	rts
| Words and bytes occupy the low end of a data register.
small_offset:
	cmp.w	#4,%d3
	jbcs	1f
	addq.l	#2,%a1
	jbeq	1f
	addq.l	#1,%a1
1:	cmp.w	%d0,%d0
	rts

operand_size:
	moveq	#0,%d1
	move.b	sizes(%pc,%d3.w),%d1
	jbpl	1f
	moveq	#1,%d1
	cmp.w	#7,%d0
	jbne	1f
	moveq	#2,%d1
1:	rts
sizes:	.byte	4,4,12,12,2,8,-1,12

format_routines:
	.long	convert, from_single, from_extended, from_packed, convert, convert, convert

	.equ	from_extended, operate

| Normalized values need no library call and never raise an exception.
from_single:
	move.l	(%a1),%d0
	move.l	%d0,%d1
	add.l	%d1,%d1
	rol.l	#8,%d1
	and.l	#0xff,%d1
	jbeq	convert
	cmp.b	#0xff,%d1
	jbeq	convert
	add.w	#EXPONENT_SHIFT,%d1
	move.l	%d0,%d2
	lsl.l	#8,%d2
	bset	#31,%d2
	moveq	#0,%d4
	tst.l	%d0
	jbpl	1f
	bset	#15,%d1
	move.l	#NEGATIVE,%d4
1:	swap	%d1
	clr.w	%d1
	tst.w	%d6
	jbne	2f
	move.l	%d1,(%a4)
	move.l	%d2,4(%a4)
	clr.l	8(%a4)
	move.l	FPSR(%a6),%d0
	and.l	#STATUS_KEPT,%d0
	or.l	%d4,%d0
	move.l	%d0,FPSR(%a6)
	jra	completed
2:	clr.l	-(%sp)
	move.l	%d2,-(%sp)
	move.l	%d1,-(%sp)
	jra	converted

| The conversion is exact, the operation rounds and reports its exceptions.
convert:
	move.l	%a1,%a0
	lea	-REGISTER_SIZE(%sp),%sp
	move.l	%sp,%a1
	move.b	ROUNDING(%a6),%d4
	clr.b	ROUNDING(%a6)
	move.l	%d3,%d0
	jbsr	GenericToExt_entry
	move.b	%d4,ROUNDING(%a6)
	move.w	FPSR+2(%a6),%d4
	and.w	#0x4000,%d4
	jbne	signaling
converted:
	move.l	%sp,%a1
	jbsr	operate
	lea	REGISTER_SIZE(%sp),%sp
	rts
| The library has quieted the NaN, so restore the exception afterwards.
signaling:
	move.l	%sp,%a1
	jbsr	operate
	lea	REGISTER_SIZE(%sp),%sp
	or.w	#0x4080,FPSR+2(%a6)
	rts

| Decimal conversions round and report it as INEX1.
from_packed:
	move.l	%a1,%a0
	lea	-REGISTER_SIZE(%sp),%sp
	move.l	%sp,%a1
	move.b	ROUNDING(%a6),%d4
	tst.w	%d6
	jbeq	1f
	and.b	#0x30,ROUNDING(%a6)
1:	moveq	#3,%d0
	jbsr	GenericToExt_entry
	move.b	%d4,ROUNDING(%a6)
	move.w	FPSR+2(%a6),%d5
	and.w	#0x7f00,%d5
	move.l	%sp,%a1
	jbsr	operate
	lea	REGISTER_SIZE(%sp),%sp
	btst	#9,%d5
	jbeq	1f
	eor.w	#0x300,%d5
1:	or.w	%d5,FPSR+2(%a6)
	rts

| Branches: d0 is the instruction less 0xf200.
branch:
	sub.w	#0x80,%d0
	jbcs	unhandled
	cmp.w	#0x80,%d0
	jbcc	unhandled
	moveq	#0x3f,%d1
	and.w	%d0,%d1
	cmp.w	#0x20,%d1
	jbcc	unhandled
	moveq	#0x0f,%d2
	and.b	FPSR(%a6),%d2
	btst	#0,%d2
	jbeq	1f
	cmp.w	#0x10,%d1
	jbcc	unhandled
1:	and.w	#0x0f,%d1
	move.w	truth(%pc,%d1.w*2),%d1
	btst	%d2,%d1
	jbeq	2f
	addq.l	#2,%a2
	btst	#6,%d0
	jbeq	1f
	add.l	(%a2),%a2
	move.l	%a2,NEXT(%a5)
	moveq	#0,%d0
	rts
1:	add.w	%d7,%a2
	move.l	%a2,NEXT(%a5)
2:	moveq	#0,%d0
	rts

| Bit cc of word n tells whether predicate n holds for the condition codes
| cc, which are N, Z, I and NAN from bit 3 to bit 0.
	.globl	truth
truth:	.word	0x0000,0xf0f0,0x0005,0xf0f5,0x0500,0xf5f0,0x0505,0x5555
	.word	0xaaaa,0xfafa,0xaaaf,0xfaff,0xafaa,0xfffa,0x0f0f,0xffff

	.macro	two_operands name
do_\name:
	jra	\name\()_entry
	.endm
	.macro	one_operand name
do_\name:
	cmp.l	%a0,%a1
	jbeq	1f
	move.l	(%a1),(%a0)
	move.l	4(%a1),4(%a0)
	move.l	8(%a1),8(%a0)
1:	jra	\name\()_entry
	.endm

	.irp	name, ExtNormalize,ExtRound,ExtSinh,ExtRoundToZero,ExtSqrt,ExtLogXP1
	one_operand \name
	.endr
	.irp	name, ExtExpM1,ExtTanh,ExtAtan,ExtAsin,ExtAtanh,ExtSin,ExtTan,ExtExp
	one_operand \name
	.endr
	.irp	name, ExtTwoToX,ExtTenToX,ExtLog,ExtLog10,ExtLog2,ExtAbs,ExtCosh,ExtNeg
	one_operand \name
	.endr
	.irp	name, ExtAcos,ExtCos,ExtGetExp,ExtGetMan
	one_operand \name
	.endr
do_ExtTst:
	move.l	%a1,%a0
	jra	ExtTst_entry
do_ExtSinCos:
	move.l	(%a1),(%a0)
	move.l	4(%a1),4(%a0)
	move.l	8(%a1),8(%a0)
	moveq	#7,%d0
	and.l	%d7,%d0
	fp_register %d0, %d1, %a1
	jra	ExtSinCos_entry

	.balign	4
operations:
	.long	do_ExtNormalize, do_ExtRound, do_ExtSinh, do_ExtRoundToZero
	.long	do_ExtSqrt, 0, do_ExtLogXP1, 0
	.long	do_ExtExpM1, do_ExtTanh, do_ExtAtan, 0
	.long	do_ExtAsin, do_ExtAtanh, do_ExtSin, do_ExtTan
	.long	do_ExtExp, do_ExtTwoToX, do_ExtTenToX, 0
	.long	do_ExtLog, do_ExtLog10, do_ExtLog2, 0
	.long	do_ExtAbs, do_ExtCosh, do_ExtNeg, 0
	.long	do_ExtAcos, do_ExtCos, do_ExtGetExp, do_ExtGetMan
	.long	ExtDiv_entry, ExtMod_entry, ExtAdd_entry, ExtMul_entry
	.long	ExtSglDiv_entry, ExtRem_entry, ExtScale_entry, ExtSglMul_entry
	.long	ExtSub_entry, 0, 0, 0, 0, 0, 0, 0
	.rept	8
	.long	do_ExtSinCos
	.endr
	.long	ExtCmp_entry, 0, do_ExtTst, 0, 0, 0, 0, 0
	.long	do_ExtNormalize, do_ExtSqrt, 0, 0, do_ExtNormalize, do_ExtSqrt, 0, 0
	.fill	16, 4, 0
	.long	do_ExtAbs, 0, do_ExtNeg, 0, do_ExtAbs, 0, do_ExtNeg, 0
	.long	ExtDiv_entry, 0, ExtAdd_entry, ExtMul_entry
	.long	ExtDiv_entry, 0, ExtAdd_entry, ExtMul_entry
	.long	ExtSub_entry, 0, 0, 0, ExtSub_entry, 0, 0, 0
	.fill	16, 4, 0
