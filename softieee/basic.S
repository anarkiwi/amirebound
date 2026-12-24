| Fast paths for normalized operands and zeros. Anything else leaves the
| operands untouched and continues in the portable C code.
	.equ	FPCR, 48
	.equ	FPSR, 52
	.equ	ROUNDING, FPCR+3
	.equ	STATUS_KEPT, 0x00ff00f8
	.equ	CONVERSION_KEPT, 0x0fff00f8
	.equ	NEGATIVE, 0x08000000
	.equ	ZERO, 0x04000000
	.equ	INEXACT, 0x208
	.equ	SAVED_A1, 24

	.macro	entry name
	.globl	\name\()_entry
\name\()_entry:
	.endm

	.macro	begin name
	entry	\name
	movem.l	%d2-%d7/%a1,-(%sp)
	.endm

	.macro	end
	movem.l	(%sp)+,%d2-%d7/%a1
	rts
	.endm

	.macro	slow name
\name\()_slow:
	movem.l	%d0-%d1/%a0-%a1/%a6,-(%sp)
	jsr	\name
	lea	20(%sp),%sp
	rts
	.endm

| Branch if the sign and exponent word in reg denotes infinity or NaN.
	.macro	if_special reg, scratch, target
	move.w	\reg,\scratch
	not.w	\scratch
	add.w	\scratch,\scratch
	jbeq	\target
	.endm

	.macro	kept_status reg
	move.l	FPSR(%a6),\reg
	and.l	#STATUS_KEPT,\reg
	.endm

| Load normalized operands: d0:d1, d2:d3, sign and exponent in d4 and d5.
	.macro	operands name
	move.l	4(%a0),%d0
	jbpl	\name\()_general
	move.l	4(%a1),%d2
	jbpl	\name\()_general
	move.l	8(%a0),%d1
	move.l	8(%a1),%d3
	move.w	(%a0),%d4
	move.w	(%a1),%d5
	.endm

	.text
| Round d0:d1:d5 with sign and exponent d4 to the format selected by FPCR,
| store it at a0 with status d7, and return from a function that used begin.
round_result:
	move.w	%d4,%d6
	or.w	#0x8001,%d6
	addq.w	#1,%d6
	jbeq	round_general
	tst.b	ROUNDING(%a6)
	jbne	round_general
	tst.l	%d5
	jbeq	store_result
	or.w	#INEXACT,%d7
	add.l	%d5,%d5
	jbcc	store_result
	jbne	1f
	btst	#0,%d1
	jbeq	store_result
1:	addq.l	#1,%d1
	jbcc	store_result
	addq.l	#1,%d0
	jbcc	store_result
carried:
	moveq	#1,%d0
	ror.l	#1,%d0
	addq.w	#1,%d4
store_result:
	tst.w	%d4
	jbpl	1f
	or.l	#NEGATIVE,%d7
1:	swap	%d4
	clr.w	%d4
	move.l	%d4,(%a0)
	move.l	%d0,4(%a0)
	move.l	%d1,8(%a0)
	move.l	%d7,FPSR(%a6)
	end

round_general:
	move.w	%d4,%d3
	and.l	#0x7fff,%d3
	moveq	#0,%d6
	move.b	ROUNDING(%a6),%d6
	btst	#6,%d6
	jbne	1f
	tst.b	%d6
	jbmi	2f
	subq.w	#1,%d3
	cmp.w	#0x7ffd,%d3
	jbcc	round_portably
	moveq	#0,%d2
	moveq	#1,%d3
	jra	3f
1:	sub.w	#0x3f81,%d3
	cmp.w	#0x407e-0x3f81,%d3
	jbcc	round_portably
	or.l	%d1,%d5
	sne	%d5
	and.l	#1,%d5
	move.b	%d0,%d2
	ror.l	#8,%d2
	clr.w	%d2
	and.l	#0xff000000,%d2
	or.l	%d2,%d5
	clr.b	%d0
	moveq	#0,%d1
	move.l	#0x100,%d2
	moveq	#0,%d3
	jra	3f
2:	sub.w	#0x3c01,%d3
	cmp.w	#0x43fe-0x3c01,%d3
	jbcc	round_portably
	tst.l	%d5
	sne	%d5
	and.l	#1,%d5
	move.l	%d1,%d2
	moveq	#21,%d3
	lsl.l	%d3,%d2
	or.l	%d2,%d5
	and.w	#0xf800,%d1
	moveq	#0,%d2
	move.l	#0x800,%d3
3:	tst.l	%d5
	jbeq	store_result
	or.w	#INEXACT,%d7
	and.w	#0x30,%d6
	jbeq	5f
	btst	#5,%d6
	jbeq	store_result
	btst	#4,%d6
	jbeq	4f
	tst.w	%d4
	jbpl	6f
	jra	store_result
4:	tst.w	%d4
	jbmi	6f
	jra	store_result
5:	add.l	%d5,%d5
	jbcc	store_result
	jbne	6f
	move.l	%d0,%d6
	and.l	%d2,%d6
	move.l	%d1,%d5
	and.l	%d3,%d5
	or.l	%d5,%d6
	jbeq	store_result
6:	add.l	%d3,%d1
	addx.l	%d2,%d0
	jbcc	store_result
	jra	carried

| Out of the format's normal range: build a num and let the C code round it.
round_portably:
	move.l	%d5,-(%sp)
	movem.l	%d0-%d1,-(%sp)
	move.l	%d4,%d0
	and.l	#0x7fff,%d0
	move.l	%d0,-(%sp)
	swap	%d4
	and.l	#0x80000000,%d4
	move.l	%d4,-(%sp)
	move.l	%sp,%d0
	and.l	#0x200,%d7
	move.l	%d7,-(%sp)
	move.l	%d0,-(%sp)
	move.l	%a0,-(%sp)
	move.l	%a6,-(%sp)
	jsr	store_rounded
	lea	36(%sp),%sp
	end

| Store a zero with the sign in d4.
store_zero:
	kept_status %d7
	or.l	#ZERO,%d7
	swap	%d4
	and.l	#0x80000000,%d4
	jbpl	1f
	or.l	#NEGATIVE,%d7
1:	move.l	%d4,(%a0)
	clr.l	4(%a0)
	clr.l	8(%a0)
	move.l	%d7,FPSR(%a6)
	end

| Shift d2:d3 right by d7, leaving the lost bits in d5 with a sticky end.
	.macro	align name
	moveq	#32,%d6
	sub.l	%d7,%d6
	jbls	2f
	move.l	%d3,%d5
	lsl.l	%d6,%d5
	lsr.l	%d7,%d3
	move.l	%d2,%a1
	lsl.l	%d6,%d2
	or.l	%d2,%d3
	move.l	%a1,%d2
	lsr.l	%d7,%d2
	jra	5f
2:	neg.l	%d6
	moveq	#32,%d7
	sub.l	%d6,%d7
	jbls	4f
	move.l	%d3,%d5
	lsr.l	%d6,%d5
	lsl.l	%d7,%d3
	jbeq	3f
	bset	#0,%d5
3:	move.l	%d2,%d3
	lsl.l	%d7,%d2
	or.l	%d2,%d5
	lsr.l	%d6,%d3
	moveq	#0,%d2
	jra	5f
4:	addq.l	#1,%d7
	jbgt	\name\()_general
	moveq	#0,%d2
	moveq	#0,%d3
	moveq	#1,%d5
5:
	.endm

	.macro	addition name, flip
	begin	\name
	operands \name
	.if	\flip
	bchg	#15,%d5
	.endif
	move.w	%d4,%d6
	eor.w	%d5,%d6
	move.l	#0x7fff,%d7
	and.l	%d7,%d5
	and.l	%d4,%d7
	cmp.w	#0x7fff,%d5
	jbeq	\name\()_general
	cmp.w	#0x7fff,%d7
	jbeq	\name\()_general
	sub.l	%d5,%d7
	jbpl	1f
	exg	%d0,%d2
	exg	%d1,%d3
	eor.w	%d6,%d4
	neg.l	%d7
1:	tst.w	%d6
	jbmi	\name\()_subtract
	align	\name
	add.l	%d3,%d1
	addx.l	%d2,%d0
	jbcc	1f
	roxr.l	#1,%d0
	roxr.l	#1,%d1
	roxr.l	#1,%d5
	jbcc	2f
	bset	#0,%d5
2:	addq.w	#1,%d4
1:	kept_status %d7
	jra	round_result
\name\()_subtract:
	align	\name
	neg.l	%d5
	subx.l	%d3,%d1
	subx.l	%d2,%d0
	jbcc	1f
	neg.l	%d1
	negx.l	%d0
	bchg	#15,%d4
1:	tst.l	%d0
	jbmi	4f
	jbne	2f
	move.l	%d1,%d0
	move.l	%d5,%d1
	moveq	#0,%d5
	moveq	#32,%d3
	tst.l	%d0
	jbne	3f
	tst.l	%d1
	jbne	5f
	tst.b	ROUNDING(%a6)
	jbne	5f
	moveq	#0,%d4
	jra	store_zero
5:	jra	\name\()_general
2:	moveq	#0,%d3
3:	bfffo	%d0{#0:#32},%d6
	moveq	#32,%d7
	sub.l	%d6,%d7
	lsl.l	%d6,%d0
	move.l	%d1,%d2
	lsr.l	%d7,%d2
	or.l	%d2,%d0
	lsl.l	%d6,%d1
	move.l	%d5,%d2
	lsr.l	%d7,%d2
	or.l	%d2,%d1
	lsl.l	%d6,%d5
	add.w	%d3,%d6
	move.w	%d4,%d7
	and.w	#0x7fff,%d7
	cmp.w	%d6,%d7
	jbls	\name\()_general
	sub.w	%d6,%d4
4:	kept_status %d7
	jra	round_result
\name\()_general:
	move.w	#\flip<<15,%d6
	jra	addition_special
	slow	\name
	.endm

	addition ExtAdd, 0
	addition ExtSub, 1

| One operand may be zero; d6 is the change of sign of the second one.
addition_special:
	move.l	SAVED_A1(%sp),%a1
	move.w	(%a0),%d4
	move.w	(%a1),%d5
	eor.w	%d6,%d5
	movem.l	4(%a0),%d0-%d1
	movem.l	4(%a1),%d2-%d3
	move.l	%d0,%d7
	or.l	%d1,%d7
	jbne	1f
	if_special %d4, %d7, 3f
	move.w	%d5,%d4
	move.l	%d2,%d0
	move.l	%d3,%d1
	jra	2f
1:	or.l	%d2,%d3
	jbne	3f
	if_special %d5, %d7, 3f
2:	tst.l	%d0
	jbpl	3f
	if_special %d4, %d7, 3f
	moveq	#0,%d5
	kept_status %d7
	jra	round_result
3:	tst.w	%d6
	movem.l	(%sp)+,%d2-%d7/%a1
	jbeq	ExtAdd_slow
	jra	ExtSub_slow

| Combine the sign and biased exponents of d4 and d5 into d4, less two.
	.macro	exponents name, divide
	move.w	%d4,%d6
	eor.w	%d5,%d6
	move.l	#0x7fff,%d7
	and.l	%d7,%d4
	and.l	%d7,%d5
	cmp.w	%d7,%d4
	jbeq	\name\()_general
	cmp.w	%d7,%d5
	jbeq	\name\()_general
	.if	\divide
	sub.l	%d5,%d4
	add.l	#0x3fff-2,%d4
	.else
	add.l	%d5,%d4
	sub.l	#0x3ffe+2,%d4
	.endif
	cmp.l	#0x7ff9,%d4
	jbhi	\name\()_general
	and.w	#0x8000,%d6
	or.w	%d6,%d4
	.endm

| high:low = the product of longwords at x and y; mid and other are scratch.
	.macro	multiply x, y, high, low, mid, other
	move.w	2+\x,\low
	mulu.w	2+\y,\low
	move.w	\x,\high
	mulu.w	\y,\high
	move.w	\x,\mid
	mulu.w	2+\y,\mid
	move.w	2+\x,\other
	mulu.w	\y,\other
	add.l	\other,\mid
	jbcc	9f
	add.l	#0x10000,\high
9:	swap	\mid
	moveq	#0,\other
	move.w	\mid,\other
	clr.w	\mid
	add.l	\mid,\low
	addx.l	\other,\high
	.endm

	begin	ExtMul
	operands ExtMul
	exponents ExtMul, 0
	or.l	%d3,%d1
	jbne	1f
	moveq	#0,%d5
	multiply 4(%a0), 4(%a1), %d0, %d1, %d2, %d3
	jra	3f
1:	multiply 8(%a0), 8(%a1), %d5, %d2, %d6, %d7
	move.l	%d2,-(%sp)
	multiply 4(%a0), 4(%a1), %d0, %d1, %d6, %d7
	.irp	x, 4, 8
	multiply \x(%a0), 12-\x(%a1), %d3, %d2, %d6, %d7
	add.l	%d2,%d5
	addx.l	%d3,%d1
	moveq	#0,%d3
	addx.l	%d3,%d0
	.endr
	tst.l	(%sp)+
	jbeq	3f
	bset	#0,%d5
3:	kept_status %d7
	addq.w	#2,%d4
	tst.l	%d0
	jbmi	round_result
	add.l	%d5,%d5
	addx.l	%d1,%d1
	addx.l	%d0,%d0
	subq.w	#1,%d4
	jra	round_result

ExtMul_general:
	move.l	4(%a0),%d0
	or.l	8(%a0),%d0
	jbeq	1f
	move.l	4(%a1),%d0
	or.l	8(%a1),%d0
	jbne	2f
1:	move.w	(%a0),%d4
	move.w	(%a1),%d5
	if_special %d4, %d7, 2f
	if_special %d5, %d7, 2f
	eor.w	%d5,%d4
	jra	store_zero
2:	movem.l	(%sp)+,%d2-%d7/%a1
	slow	ExtMul

| Next 16 quotient bits, left in d2, of the remainder d0:d1 followed by next
| over the normalized divisor at 4(a1). The remainder is below the divisor.
| Uses d3 and d5-d7.
	.macro	quotient_word next
	divu.w	4(%a1),%d0
	bvs.s	5f
	move.w	%d0,%d2
	swap	%d1
	move.w	%d1,%d0
	move.w	\next,%d1
	move.w	%d2,%d3
	mulu.w	6(%a1),%d3
	move.w	%d2,%d5
	mulu.w	10(%a1),%d5
	move.w	%d2,%d6
	mulu.w	8(%a1),%d6
	swap	%d6
	moveq	#0,%d7
	move.w	%d6,%d7
	clr.w	%d6
	add.l	%d6,%d5
	addx.l	%d7,%d3
	jra	6f
5:	quotient_overflow \next
	jra	8f
6:	sub.l	%d5,%d1
	subx.l	%d3,%d0
	jbcc	8f
	movem.l	4(%a1),%d3/%d5
7:	subq.w	#1,%d2
	add.l	%d5,%d1
	addx.l	%d3,%d0
	jbcc	7b
8:
	.endm

| The same for a divisor whose low longword is zero.
	.macro	short_quotient_word next
	divu.w	4(%a1),%d0
	bvs.s	5f
	move.w	%d0,%d2
	swap	%d1
	move.w	%d1,%d0
	move.w	\next,%d1
	move.w	%d2,%d3
	mulu.w	6(%a1),%d3
	sub.l	%d3,%d0
	jbcc	8f
7:	subq.w	#1,%d2
	add.l	4(%a1),%d0
	jbcc	7b
	jra	8f
5:	quotient_overflow \next
8:
	.endm

| Quotient word for a divisor whose top word equals that of the remainder.
	.macro	quotient_overflow next
	move.w	\next,%d2
	jbsr	largest_word
	.endm

| The quotient word is all ones or slightly less, and the new remainder
| R * 2^16 - (2^16 - 1) * D is D - (D - R) * 2^16.
largest_word:
	movem.l	4(%a1),%d3/%d5
	sub.l	%d1,%d5
	subx.l	%d0,%d3
	swap	%d3
	swap	%d5
	move.w	%d5,%d3
	clr.w	%d5
	moveq	#0,%d7
	move.w	%d2,%d7
	moveq	#0,%d6
	sub.l	%d7,%d5
	subx.l	%d6,%d3
	movem.l	4(%a1),%d0-%d1
	moveq	#-1,%d2
	sub.l	%d5,%d1
	subx.l	%d3,%d0
	jbcc	2f
	movem.l	4(%a1),%d3/%d5
1:	subq.w	#1,%d2
	add.l	%d5,%d1
	addx.l	%d3,%d0
	jbcc	1b
2:	rts

	begin	ExtDiv
	operands ExtDiv
	exponents ExtDiv, 1
	addq.w	#1,%d4
	moveq	#0,%d6
	move.l	%d1,%d7
	sub.l	%d3,%d7
	move.l	%d0,%d7
	subx.l	%d2,%d7
	jbcs	1f
	addq.w	#1,%d4
	lsr.l	#1,%d0
	roxr.l	#1,%d1
	roxr.w	#1,%d6
1:	subq.l	#8,%sp
	move.w	%d6,(%sp)
	tst.l	%d3
	jbeq	2f
	quotient_word (%sp)
	move.w	%d2,(%sp)
	.irp	x, 2, 4, 6
	quotient_word #0
	move.w	%d2,\x(%sp)
	.endr
	jra	3f
2:	short_quotient_word (%sp)
	move.w	%d2,(%sp)
	.irp	x, 2, 4, 6
	short_quotient_word #0
	move.w	%d2,\x(%sp)
	.endr
3:	move.l	%d0,%d2
	move.l	%d1,%d3
	movem.l	(%sp)+,%d0-%d1
	kept_status %d7
	moveq	#0,%d5
	move.l	%d2,%d6
	or.l	%d3,%d6
	jbeq	round_result
	moveq	#1,%d5
	add.l	%d3,%d3
	addx.l	%d2,%d2
	jbcs	4f
	sub.l	8(%a1),%d3
	move.l	4(%a1),%d6
	subx.l	%d6,%d2
	jbcs	round_result
4:	bset	#31,%d5
	jra	round_result

ExtDiv_general:
	move.l	4(%a0),%d0
	or.l	8(%a0),%d0
	jbne	2f
	tst.b	4(%a1)
	jbpl	2f
	move.w	(%a0),%d4
	move.w	(%a1),%d5
	if_special %d4, %d7, 2f
	if_special %d5, %d7, 2f
	eor.w	%d5,%d4
	jra	store_zero
2:	movem.l	(%sp)+,%d2-%d7/%a1
	slow	ExtDiv

| u32 digit(u64 *remainder, u32 low, const u64 *divisor)
	.globl	digit
digit:	movem.l	%d2-%d7,-(%sp)
	move.l	28(%sp),%a0
	move.l	36(%sp),%a1
	subq.l	#4,%a1
	movem.l	(%a0),%d0-%d1
	quotient_word 32(%sp)
	move.w	%d2,%d4
	swap	%d4
	quotient_word 34(%sp)
	move.w	%d2,%d4
	movem.l	%d0-%d1,(%a0)
	move.l	%d4,%d0
	movem.l	(%sp)+,%d2-%d7
	rts

| u64 mulhi(u64 a, u64 b), at most three units low.
	.equ	A, 24
	.equ	B, 32
	.globl	mulhi
mulhi:	movem.l	%d2-%d6,-(%sp)
	moveq	#0,%d5
	move.w	A(%sp),%d0
	mulu.w	B(%sp),%d0
	move.w	A+2(%sp),%d1
	mulu.w	B+2(%sp),%d1
	.irp	x, 0, 4
	move.w	A+\x(%sp),%d2
	mulu.w	B+4-\x(%sp),%d2
	add.l	%d2,%d1
	addx.l	%d5,%d0
	.endr
	move.w	A(%sp),%d2
	mulu.w	B+2(%sp),%d2
	move.w	A+2(%sp),%d6
	mulu.w	B(%sp),%d6
	add.l	%d6,%d2
	jbcc	1f
	add.l	#0x10000,%d0
1:	move.w	A(%sp),%d3
	mulu.w	B+6(%sp),%d3
	.irp	x, 2, 4, 6
	move.w	A+\x(%sp),%d4
	mulu.w	B+6-\x(%sp),%d4
	add.l	%d4,%d3
	addx.l	%d5,%d2
	jbcc	2f
	add.l	#0x10000,%d0
2:
	.endr
	swap	%d2
	move.w	%d2,%d5
	swap	%d3
	move.w	%d3,%d2
	add.l	%d2,%d1
	addx.l	%d5,%d0
	movem.l	(%sp)+,%d2-%d6
	rts

| Copy a value after changing its sign.
	.macro	signed name, operation
	entry	\name
	moveq	#-64,%d0
	and.b	ROUNDING(%a6),%d0
	jbne	3f
	move.w	(%a0),%d0
	if_special %d0, %d1, \name\()_slow
	.ifnc	"\operation",""
	\operation	#15,%d0
	.endif
	kept_status %d1
	tst.b	4(%a0)
	jbmi	1f
	tst.l	4(%a0)
	jbne	\name\()_slow
	tst.l	8(%a0)
	jbne	\name\()_slow
	and.w	#0x8000,%d0
	or.l	#ZERO,%d1
1:	tst.w	%d0
	jbpl	2f
	or.l	#NEGATIVE,%d1
2:	move.w	%d0,(%a0)
	clr.w	2(%a0)
	move.l	%d1,FPSR(%a6)
	rts
3:	tst.b	4(%a0)
	jbpl	\name\()_slow
	move.w	(%a0),%d0
	if_special %d0, %d1, \name\()_slow
	movem.l	%d2-%d7/%a1,-(%sp)
	move.w	%d0,%d4
	.ifnc	"\operation",""
	\operation	#15,%d4
	.endif
	movem.l	4(%a0),%d0-%d1
	moveq	#0,%d5
	kept_status %d7
	jra	round_result
	slow	\name
	.endm

	signed	ExtNeg, bchg
	signed	ExtAbs, bclr
	signed	ExtNormalize

| Load an integral value candidate: d0:d1 and the number d3 of fraction bits.
| Values without a fraction or below the limit exponent take other paths.
	.macro	integral name, limit, small
	move.w	(%a0),%d4
	tst.b	4(%a0)
	jbpl	\name\()_general
	move.w	%d4,%d3
	and.w	#0x7fff,%d3
	cmp.w	#\limit,%d3
	jbcs	\small
	sub.w	#0x403e,%d3
	jbcc	\name\()_general
	neg.w	%d3
	movem.l	4(%a0),%d0-%d1
	kept_status %d7
	.endm

	begin	ExtRoundToZero
truncate_value:
	integral ExtRoundToZero, 0x3fff, below_one
	moveq	#-1,%d2
	cmp.w	#32,%d3
	jbcc	1f
	move.l	%d1,%d6
	lsl.l	%d3,%d2
	and.l	%d2,%d1
	cmp.l	%d1,%d6
	jra	2f
1:	move.l	%d0,%d6
	sub.w	#32,%d3
	lsl.l	%d3,%d2
	and.l	%d2,%d0
	sub.l	%d0,%d6
	or.l	%d1,%d6
	moveq	#0,%d1
	tst.l	%d6
2:	jbeq	3f
	or.w	#INEXACT,%d7
3:	moveq	#0,%d5
	jra	round_result
| A normalized magnitude below one half, or below one when truncating.
below_one:
	kept_status %d7
	or.l	#ZERO+INEXACT,%d7
	and.l	#0x8000,%d4
	jbeq	1f
	or.l	#NEGATIVE,%d7
1:	swap	%d4
	move.l	%d4,(%a0)
	clr.l	4(%a0)
	clr.l	8(%a0)
	move.l	%d7,FPSR(%a6)
	end

ExtRoundToZero_general:
	move.l	4(%a0),%d0
	or.l	8(%a0),%d0
	jbne	1f
	if_special %d4, %d7, 1f
	jra	store_zero
1:	movem.l	(%sp)+,%d2-%d7/%a1
	slow	ExtRoundToZero

| Add half a unit, then clear the fraction and, after a tie, the unit itself.
	begin	ExtRound
	moveq	#0x30,%d0
	and.b	ROUNDING(%a6),%d0
	jbeq	1f
	cmp.b	#0x10,%d0
	jbeq	truncate_value
	jra	ExtRound_portable
1:	integral ExtRound, 0x3fff, 7f
	move.l	%d4,%a1
	moveq	#0,%d2
	subq.w	#1,%d3
	moveq	#0,%d5
	cmp.w	#32,%d3
	jbcc	2f
	bset	%d3,%d5
	jra	3f
2:	bset	%d3,%d2
3:	move.l	%d2,%d4
	move.l	%d5,%d3
	add.l	%d3,%d3
	addx.l	%d4,%d4
	jbcs	ExtRound_portable
	subq.l	#1,%d3
	jbcc	4f
	subq.l	#1,%d4
4:	move.l	%d3,%d6
	and.l	%d1,%d6
	jbne	5f
	move.l	%d4,%d6
	and.l	%d0,%d6
	jbeq	9f
5:	or.w	#INEXACT,%d7
	add.l	%d5,%d1
	addx.l	%d2,%d0
	scs	%d5
	move.l	%d3,%d6
	and.l	%d1,%d6
	jbne	6f
	move.l	%d4,%d6
	and.l	%d0,%d6
	jbne	6f
	add.l	%d3,%d3
	addx.l	%d4,%d4
	bset	#0,%d3
6:	not.l	%d3
	not.l	%d4
	and.l	%d3,%d1
	and.l	%d4,%d0
	tst.b	%d5
	jbeq	9f
	addq.w	#1,%a1
	bset	#31,%d0
9:	move.l	%a1,%d4
	tst.l	%d0
	jbpl	ExtRound_portable
	moveq	#0,%d5
	jra	round_result
| Magnitudes above one half round to one.
7:	cmp.w	#0x3ffe,%d3
	jbne	below_one
	move.l	4(%a0),%d0
	add.l	%d0,%d0
	or.l	8(%a0),%d0
	jbeq	below_one
	kept_status %d7
	or.w	#INEXACT,%d7
	addq.w	#1,%d4
	moveq	#1,%d0
	ror.l	#1,%d0
	moveq	#0,%d1
	moveq	#0,%d5
	jra	round_result
ExtRound_general:
	move.l	4(%a0),%d0
	or.l	8(%a0),%d0
	jbne	ExtRound_portable
	if_special %d4, %d7, ExtRound_portable
	jra	store_zero
ExtRound_portable:
	movem.l	(%sp)+,%d2-%d7/%a1
	slow	ExtRound

	entry	ExtToInt
	move.w	(%a0),%d0
	if_special %d0, %d1, ExtToInt_slow
	kept_status %d1
	tst.b	4(%a0)
	jbmi	1f
	move.l	4(%a0),%d0
	or.l	8(%a0),%d0
	jbne	1f
	or.l	#ZERO,%d1
1:	tst.b	(%a0)
	jbpl	2f
	or.l	#NEGATIVE,%d1
2:	move.l	%d1,FPSR(%a6)

| Truncate the value at a0 to d0, leaving the condition codes alone.
to_integer:
	tst.b	4(%a0)
	jbpl	3f
	move.w	(%a0),%d0
	and.l	#0x7fff,%d0
	move.l	#0x401e,%d1
	sub.l	%d0,%d1
	jbls	ExtToInt_slow
	cmp.w	#31,%d1
	jbhi	4f
	move.l	%d2,-(%sp)
	move.l	4(%a0),%d0
	move.l	%d0,%d2
	lsr.l	%d1,%d0
	ror.l	%d1,%d2
	eor.l	%d0,%d2
	move.l	FPSR(%a6),%d1
	and.l	#CONVERSION_KEPT,%d1
	or.l	8(%a0),%d2
	jbeq	1f
	or.w	#INEXACT,%d1
1:	move.l	%d1,FPSR(%a6)
	tst.b	(%a0)
	jbpl	2f
	neg.l	%d0
2:	move.l	(%sp)+,%d2
	rts
3:	move.l	4(%a0),%d0
	or.l	8(%a0),%d0
	jbne	ExtToInt_slow
	move.w	(%a0),%d0
	if_special %d0, %d1, ExtToInt_slow
	moveq	#0,%d0
	jra	5f
4:	move.l	#INEXACT,%d0
5:	move.l	FPSR(%a6),%d1
	and.l	#CONVERSION_KEPT,%d1
	or.l	%d0,%d1
	move.l	%d1,FPSR(%a6)
	moveq	#0,%d0
	rts
	slow	ExtToInt

| Convert the integer d0, exactly unless it is rounded to single precision.
	entry	IntToExt
	move.l	%d0,%d1
	jbeq	3f
	btst	#6,ROUNDING(%a6)
	jbne	IntToExt_slow
	movem.l	%d2-%d3,-(%sp)
	kept_status %d3
	move.l	#0x401e0000,%d2
	tst.l	%d0
	jbpl	1f
	neg.l	%d0
	bset	#31,%d2
	or.l	#NEGATIVE,%d3
1:	bfffo	%d0{#0:#32},%d1
	lsl.l	%d1,%d0
	swap	%d1
	sub.l	%d1,%d2
	move.l	%d2,(%a0)
	move.l	%d0,4(%a0)
	clr.l	8(%a0)
	move.l	%d3,FPSR(%a6)
	movem.l	(%sp)+,%d2-%d3
	rts
3:	kept_status %d1
	or.l	#ZERO,%d1
	move.l	%d1,FPSR(%a6)
	move.l	%d0,(%a0)
	move.l	%d0,4(%a0)
	move.l	%d0,8(%a0)
	rts
	slow	IntToExt

| The formats are numbered as in the source specifier of fmove.
	entry	GenericToExt
	and.w	#7,%d0
	jbeq	1f
	subq.w	#1,%d0
	jbeq	SingleToExt_entry
	subq.w	#1,%d0
	jbeq	5f
	subq.w	#3,%d0
	jbeq	DoubleToExt_entry
	addq.w	#1,%d0
	jbeq	2f
	subq.w	#2,%d0
	jbeq	3f
	addq.w	#6,%d0
	jra	GenericToExt_slow
1:	move.l	(%a0),%d0
	jra	4f
2:	move.w	(%a0),%d0
	ext.l	%d0
	jra	4f
3:	move.b	(%a0),%d0
	extb.l	%d0
4:	move.l	%a1,%a0
	jra	IntToExt_entry
5:	move.l	(%a0)+,(%a1)
	move.l	(%a0)+,4(%a1)
	move.l	(%a0),8(%a1)
	move.l	%a1,%a0
	jra	ExtNormalize_entry
	slow	GenericToExt

	entry	ExtToGeneric
	move.l	%d1,-(%sp)
	move.w	(%a0),%d1
	and.w	#0x7fff,%d1
	cmp.w	#0x7fff,%d1
	jbeq	4f
	and.w	#7,%d0
	jbeq	1f
	cmp.w	#1,%d0
	jbeq	5f
	cmp.w	#5,%d0
	jbeq	6f
	cmp.w	#4,%d0
	jbeq	2f
	cmp.w	#6,%d0
	jbeq	3f
	jra	4f
1:	cmp.w	#0x3fff+31,%d1
	jbcc	4f
	addq.l	#4,%sp
	jbsr	to_integer
	move.l	%d0,(%a1)
	rts
2:	cmp.w	#0x3fff+15,%d1
	jbcc	4f
	addq.l	#4,%sp
	jbsr	to_integer
	move.w	%d0,(%a1)
	rts
3:	cmp.w	#0x3fff+7,%d1
	jbcc	4f
	addq.l	#4,%sp
	jbsr	to_integer
	move.b	%d0,(%a1)
	rts
5:	addq.l	#4,%sp
	jra	ExtToSingle_entry
6:	addq.l	#4,%sp
	jra	ExtToDouble_entry
4:	move.l	(%sp)+,%d1
	slow	ExtToGeneric

	entry	SingleToExt
	move.l	(%a0),%d0
	move.l	%d0,%d1
	lsl.l	#8,%d1
	swap	%d0
	lsr.w	#7,%d0
	and.l	#0xff,%d0
	jbeq	2f
	cmp.w	#0xff,%d0
	jbeq	SingleToExt_slow
	add.w	#0x3f80,%d0
	bset	#31,%d1
	move.l	%d1,4(%a1)
	kept_status %d1
	tst.b	(%a0)
	jbpl	1f
	bset	#15,%d0
	or.l	#NEGATIVE,%d1
1:	move.w	%d0,(%a1)
	clr.w	2(%a1)
	clr.l	8(%a1)
	move.l	%d1,FPSR(%a6)
	rts
2:	move.l	(%a0),%d1
	add.l	%d1,%d1
	jbne	SingleToExt_slow
	jra	ieee_zero
	slow	SingleToExt

| Store the zero whose sign is that of the byte at a0.
ieee_zero:
	kept_status %d1
	or.l	#ZERO,%d1
	moveq	#0,%d0
	tst.b	(%a0)
	jbpl	1f
	bset	#31,%d0
	or.l	#NEGATIVE,%d1
1:	move.l	%d0,(%a1)
	clr.l	4(%a1)
	clr.l	8(%a1)
	move.l	%d1,FPSR(%a6)
	rts

	entry	DoubleToExt
	btst	#6,ROUNDING(%a6)
	jbne	DoubleToExt_slow
	move.w	(%a0),%d0
	lsr.w	#4,%d0
	and.l	#0x7ff,%d0
	jbeq	2f
	cmp.w	#0x7ff,%d0
	jbeq	DoubleToExt_slow
	add.w	#0x3c00,%d0
	kept_status %d1
	tst.b	(%a0)
	jbpl	1f
	bset	#15,%d0
	or.l	#NEGATIVE,%d1
1:	move.l	%d1,FPSR(%a6)
	swap	%d0
	clr.w	%d0
	movem.l	%d2-%d4,-(%sp)
	movem.l	(%a0),%d1-%d2
	moveq	#11,%d3
	lsl.l	%d3,%d1
	bset	#31,%d1
	move.l	%d2,%d4
	lsl.l	%d3,%d2
	moveq	#21,%d3
	lsr.l	%d3,%d4
	or.l	%d4,%d1
	movem.l	%d0-%d2,(%a1)
	movem.l	(%sp)+,%d2-%d4
	rts
2:	move.l	(%a0),%d1
	add.l	%d1,%d1
	or.l	4(%a0),%d1
	jbeq	ieee_zero
	slow	DoubleToExt

| Leave the biased exponent of the value at a0 in d0 if it is in range.
	.macro	to_ieee name, minimum, maximum
	entry	\name
	moveq	#0x30,%d0
	and.b	ROUNDING(%a6),%d0
	jbne	\name\()_slow
	tst.b	4(%a0)
	jbpl	\name\()_special
	move.w	(%a0),%d0
	and.l	#0x7fff,%d0
	sub.l	#\minimum,%d0
	cmp.l	#\maximum-\minimum-1,%d0
	jbhi	\name\()_slow
	.endm

	.macro	ieee_special name
\name\()_special:
	move.l	4(%a0),%d0
	or.l	8(%a0),%d0
	jbne	\name\()_slow
	move.w	(%a0),%d0
	if_special %d0, %d1, \name\()_slow
	and.l	#CONVERSION_KEPT,FPSR(%a6)
	moveq	#0,%d0
	tst.b	(%a0)
	jbpl	1f
	bset	#31,%d0
	.endm

	to_ieee	ExtToSingle, 0x3f81, 0x407e
	movem.l	%d2-%d3,-(%sp)
	moveq	#23,%d1
	lsl.l	%d1,%d0
	move.l	4(%a0),%d1
	move.l	%d1,%d2
	lsr.l	#8,%d1
	add.l	%d1,%d0
	move.l	FPSR(%a6),%d3
	and.l	#CONVERSION_KEPT,%d3
	moveq	#24,%d1
	lsl.l	%d1,%d2
	tst.l	8(%a0)
	jbeq	1f
	bset	#0,%d2
1:	tst.l	%d2
	jbeq	3f
	or.w	#INEXACT,%d3
	add.l	%d2,%d2
	jbcc	3f
	jbne	2f
	btst	#0,%d0
	jbeq	3f
2:	addq.l	#1,%d0
3:	move.l	%d3,FPSR(%a6)
	tst.b	(%a0)
	jbpl	4f
	bset	#31,%d0
4:	move.l	%d0,(%a1)
	movem.l	(%sp)+,%d2-%d3
	rts
	ieee_special ExtToSingle
1:	move.l	%d0,(%a1)
	rts
	slow	ExtToSingle

	to_ieee	ExtToDouble, 0x3c01, 0x43fe
	movem.l	%d2-%d6,-(%sp)
	moveq	#20,%d1
	lsl.l	%d1,%d0
	movem.l	4(%a0),%d2-%d3
	moveq	#11,%d4
	moveq	#21,%d5
	move.l	%d3,%d1
	lsr.l	%d4,%d1
	lsl.l	%d5,%d3
	move.l	%d2,%d6
	lsl.l	%d5,%d2
	or.l	%d2,%d1
	move.l	%d6,%d2
	lsr.l	%d4,%d2
	add.l	%d2,%d0
	move.l	FPSR(%a6),%d4
	and.l	#CONVERSION_KEPT,%d4
	tst.l	%d3
	jbeq	2f
	or.w	#INEXACT,%d4
	add.l	%d3,%d3
	jbcc	2f
	jbne	1f
	btst	#0,%d1
	jbeq	2f
1:	moveq	#0,%d3
	addq.l	#1,%d1
	addx.l	%d3,%d0
2:	move.l	%d4,FPSR(%a6)
	tst.b	(%a0)
	jbpl	3f
	bset	#31,%d0
3:	movem.l	%d0-%d1,(%a1)
	movem.l	(%sp)+,%d2-%d6
	rts
	ieee_special ExtToDouble
1:	move.l	%d0,(%a1)
	clr.l	4(%a1)
	rts
	slow	ExtToDouble

	entry	ExtCmp
	tst.b	4(%a1)
	jbpl	5f
	tst.b	4(%a0)
	jbpl	6f
	move.l	%d2,-(%sp)
	move.l	#0x7fff0000,%d2
	move.l	(%a0),%d0
	and.l	%d2,%d0
	move.l	(%a1),%d1
	and.l	%d2,%d1
	cmp.l	%d2,%d0
	jbeq	ExtCmp_general
	cmp.l	%d2,%d1
	jbeq	ExtCmp_general
	move.b	(%a0),%d2
	move.b	(%a1),%d0
	eor.b	%d2,%d0
	jbmi	2f
	move.w	(%a0),%d0
	cmp.w	(%a1),%d0
	jbne	1f
	move.l	4(%a0),%d0
	cmp.l	4(%a1),%d0
	jbne	1f
	move.l	8(%a0),%d0
	cmp.l	8(%a1),%d0
	jbeq	ExtCmp_general
1:	jbcc	2f
	not.b	%d2
2:	move.l	FPSR(%a6),%d1
	and.l	#STATUS_KEPT,%d1
	moveq	#1,%d0
	tst.b	%d2
	jbpl	3f
	moveq	#-1,%d0
	or.l	#NEGATIVE,%d1
3:	move.l	%d1,FPSR(%a6)
	move.l	(%sp)+,%d2
	rts
6:	move.l	4(%a0),%d0
	or.l	8(%a0),%d0
	jbne	ExtCmp_slow
	move.w	(%a0),%d0
	if_special %d0, %d1, ExtCmp_slow
	move.w	(%a1),%d0
	if_special %d0, %d1, ExtCmp_slow
	kept_status %d1
	moveq	#1,%d0
	tst.b	(%a1)
	jbmi	7f
	moveq	#-1,%d0
	or.l	#NEGATIVE,%d1
7:	move.l	%d1,FPSR(%a6)
	rts
| Comparing a finite value with zero is testing it.
5:	move.l	4(%a1),%d0
	or.l	8(%a1),%d0
	jbne	ExtCmp_slow
	move.w	(%a1),%d0
	if_special %d0, %d1, ExtCmp_slow
	move.w	(%a0),%d0
	if_special %d0, %d1, ExtCmp_slow
	jra	ExtTst_entry
ExtCmp_general:
	move.l	(%sp)+,%d2
	slow	ExtCmp

	entry	ExtTst
	move.w	(%a0),%d0
	if_special %d0, %d1, ExtTst_slow
	kept_status %d1
	moveq	#1,%d0
	tst.b	4(%a0)
	jbmi	1f
	tst.l	4(%a0)
	jbne	1f
	tst.l	8(%a0)
	jbne	1f
	moveq	#0,%d0
	or.l	#ZERO,%d1
1:	tst.b	(%a0)
	jbpl	2f
	neg.l	%d0
	or.l	#NEGATIVE,%d1
2:	move.l	%d1,FPSR(%a6)
	rts
	slow	ExtTst
