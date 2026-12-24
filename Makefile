ARCHIVE ?= /synology/scratch-archive/retro/commodore/amiga
OUTPUT ?= $(CURDIR)/build
IMAGE ?= amirebound:local
PROFILE ?= a600-furia
SIZE_MIB ?= 1024
RUN = docker run --rm --network none --read-only --user "$$(id -u):$$(id -g)" --group-add 3001
INPUT = --mount "type=bind,src=$(ARCHIVE),dst=/archive,readonly"
OUT = --mount "type=bind,src=$(OUTPUT),dst=/out"

.PHONY: install image check prepare pack test
install: image
	mkdir -p "$(OUTPUT)"
	$(RUN) --tmpfs /tmp:mode=1777 $(INPUT) $(OUT) $(IMAGE) install $(PROFILE) /out/$(PROFILE).img --size-mib $(SIZE_MIB)

image:
	docker build -t $(IMAGE) .

check: image
	$(RUN) $(INPUT) $(IMAGE) check $(PROFILE)

prepare: image
	mkdir -p "$(OUTPUT)"
	$(RUN) $(INPUT) $(OUT) $(IMAGE) prepare $(PROFILE) /out/$(PROFILE)

pack: image
	$(RUN) $(OUT) $(IMAGE) pack /out/$(PROFILE)/system /out/$(PROFILE).img --size-mib $(SIZE_MIB) --overlay /out/$(PROFILE)/overlay

test:
	docker build --target test -t amirebound:test .
	docker run --rm --network none -e PYTEST_XDIST_AUTO_NUM_WORKERS=2 -e OPENBLAS_NUM_THREADS=2 -e OMP_NUM_THREADS=2 -e MKL_NUM_THREADS=2 amirebound:test
