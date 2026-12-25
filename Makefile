ARCHIVE ?= /synology/scratch-archive/retro/commodore/amiga
OUTPUT ?= $(CURDIR)/build
IMAGE ?= amirebound:local
FPU060 ?= https://github.com/anarkiwi/fpu060.git\#3d9f5a891ff82a510fdd831c1aae87120993d154
FPU060_IMAGE ?= amirebound-fpu060:local
PROFILE ?= a600-furia
SIZE_MIB ?= 1024
RUN = docker run --rm --network none --read-only --user "$$(id -u):$$(id -g)" --group-add 3001
INPUT = --mount "type=bind,src=$(ARCHIVE),dst=/archive,readonly"
OUT = --mount "type=bind,src=$(OUTPUT),dst=/out"

ifneq ($(strip $(DATA)),)
DATA_MOUNT = --mount "type=bind,src=$(DATA),dst=/data,readonly"
DATA_ARG = --data /data
endif

ifneq ($(strip $(WHDLOAD)),)
WHD_MOUNT = --mount "type=bind,src=$(WHDLOAD),dst=/whdload,readonly"
WHD_ARG = --whdload /whdload
endif

ifneq ($(strip $(FAST_SOFTIEEE)),)
CPU_ARG = --fast-softieee
endif

ifneq ($(strip $(FAST_FPU)),)
FPU_ARG = --fast-fpu
endif

ifneq ($(strip $(ROUND_INTEGERS)),)
FPU_ARG += --round-integers
endif

.PHONY: install image check prepare pack fpu060 test
install: image
	mkdir -p "$(OUTPUT)"
	$(RUN) --tmpfs /tmp:mode=1777 $(INPUT) $(OUT) $(DATA_MOUNT) $(WHD_MOUNT) $(IMAGE) install $(PROFILE) /out/$(PROFILE).img --size-mib $(SIZE_MIB) $(DATA_ARG) $(WHD_ARG) $(CPU_ARG) $(FPU_ARG)

image: fpu060
	docker build --build-arg FPU060=$(FPU060_IMAGE) -t $(IMAGE) .

check: image
	$(RUN) $(INPUT) $(IMAGE) check $(PROFILE)

prepare: image
	mkdir -p "$(OUTPUT)"
	$(RUN) $(INPUT) $(OUT) $(IMAGE) prepare $(PROFILE) /out/$(PROFILE) $(CPU_ARG)

pack: image
	$(RUN) $(OUT) $(DATA_MOUNT) $(IMAGE) pack /out/$(PROFILE)/system /out/$(PROFILE).img --size-mib $(SIZE_MIB) $(DATA_ARG) --overlay /out/$(PROFILE)/overlay

fpu060:
	docker build --target dist -t $(FPU060_IMAGE) "$(FPU060)"

test:
	docker build --target test -t amirebound:test .
	docker run --rm --network none -e PYTEST_XDIST_AUTO_NUM_WORKERS=2 -e OPENBLAS_NUM_THREADS=2 -e OMP_NUM_THREADS=2 -e MKL_NUM_THREADS=2 amirebound:test
