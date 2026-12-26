ARCHIVE ?= /synology/scratch-archive/retro/commodore/amiga
OUTPUT ?= $(CURDIR)/build
IMAGE ?= amirebound:local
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

ifeq ($(strip $(DIAGNOSTICS)),0)
DIAG_ARG = --no-diagnostics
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

ifneq ($(strip $(KICKSTARTS)),)
KICKSTART_MOUNT = --mount "type=bind,src=$(KICKSTARTS),dst=/kickstarts,readonly"
KICKSTART_ARG = --kickstarts /kickstarts
endif

ifneq ($(strip $(UPDATE)),)
NEW_MOUNT = --mount "type=bind,src=$(UPDATE),dst=/update.lha,readonly"
NEW_ARG = --update /update.lha
endif

ifneq ($(strip $(ROM)),)
ROM_MOUNT = --mount "type=bind,src=$(ROM),dst=/rom,readonly"
ROM_ARG = --rom /rom
endif

COMMA := ,

.PHONY: release rom install image check prepare pack test collection selection sync
install: image
	mkdir -p "$(OUTPUT)"
	$(RUN) --tmpfs /tmp:mode=1777 $(INPUT) $(OUT) $(DATA_MOUNT) $(WHD_MOUNT) $(NEW_MOUNT) $(ROM_MOUNT) $(IMAGE) install $(PROFILE) /out/$(PROFILE).img --size-mib $(SIZE_MIB) $(DATA_ARG) $(WHD_ARG) $(DIAG_ARG) $(CPU_ARG) $(FPU_ARG) $(NEW_ARG) $(ROM_ARG)

release: rom install

image:
	docker build -t $(IMAGE) .

rom: image
	mkdir -p "$(OUTPUT)"
	$(RUN) --tmpfs /tmp:mode=1777 --entrypoint python $(INPUT) $(OUT) $(NEW_MOUNT) $(ROM_MOUNT) $(IMAGE) rom.py $(firstword $(subst -, ,$(PROFILE))) /out/rom $(NEW_ARG) $(ROM_ARG)

check: image
	$(RUN) $(INPUT) $(NEW_MOUNT) $(IMAGE) check $(PROFILE) $(NEW_ARG)

prepare: image
	mkdir -p "$(OUTPUT)"
	$(RUN) $(INPUT) $(OUT) $(NEW_MOUNT) $(ROM_MOUNT) $(IMAGE) prepare $(PROFILE) /out/$(PROFILE) $(CPU_ARG) $(NEW_ARG) $(ROM_ARG)

pack: image
	$(RUN) $(OUT) $(DATA_MOUNT) $(IMAGE) pack /out/$(PROFILE)/system /out/$(PROFILE).img --size-mib $(SIZE_MIB) $(DATA_ARG) --overlay /out/$(PROFILE)/overlay

LIBRARY = $(RUN) --tmpfs /tmp:mode=1777,exec --entrypoint python

collection: image
	mkdir -p "$(COLLECTION)" "$(OUTPUT)/work"
	$(LIBRARY) -e TMPDIR=/work --mount "type=bind,src=$(OUTPUT)/work,dst=/work" \
		--mount "type=bind,src=$(COLLECTION),dst=/collection" \
		$(foreach s,$(SOURCES),--mount "type=bind,src=$(s),dst=/sources/$(notdir $(s)),readonly") \
		$(IMAGE) library.py import /collection $(foreach s,$(SOURCES),"/sources/$(notdir $(s))")

selection: image
	mkdir -p "$(OUTPUT)"
	$(LIBRARY) --mount "type=bind,src=$(COLLECTION),dst=/collection,readonly" $(OUT) \
		$(KICKSTART_MOUNT) \
		$(IMAGE) library.py select /collection $(PROFILE) /out/$(PROFILE)-data \
		$(KICKSTART_ARG) $(if $(PREFER),--prefer "$(PREFER)")

sync: image
	mkdir -p "$(OUTPUT)"
	$(RUN) --tmpfs /tmp:mode=1777 --entrypoint python $(OUT) $(DATA_MOUNT) --group-add "$$(stat -c %g "$(CARD)")" \
		$(if $(filter /dev/%,$(CARD)),--device "$(CARD):/card:$(if $(strip $(WRITE)),rw,r)",--mount "type=bind,src=$(CARD),dst=/card$(if $(strip $(WRITE)),,$(COMMA)readonly)") \
		$(IMAGE) sync.py /card /data "/out/backup-$$(date +%Y%m%d-%H%M%S)" \
		$(if $(strip $(WRITE)),--write) $(if $(strip $(DISCARD)),--discard)

test:
	docker build --target test -t amirebound:test .
	docker run --rm --network none -e PYTEST_XDIST_AUTO_NUM_WORKERS=2 -e OPENBLAS_NUM_THREADS=2 -e OMP_NUM_THREADS=2 -e MKL_NUM_THREADS=2 amirebound:test
