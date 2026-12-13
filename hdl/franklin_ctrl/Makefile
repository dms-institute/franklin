# Franklin control HDL — SystemVerilog reference for task-loop + joint drive.
#
# In-scope: block-move task loop, plan preflight, objective judge, joint drive,
#           safety straps (estop / torque / collision / auth).
# Out of scope: WBC, gait, perception hardware deploy.
# Fidelity: estimated verification model — not silicon-validated.

.PHONY: help lint sim sim-docker vectors clean

ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
BUILD := $(ROOT)/build
FILELIST := $(ROOT)/filelist.f
REPO := $(abspath $(ROOT)/../..)
VERILATOR_IMAGE ?= verilator/verilator:latest

help:
	@echo "Targets: lint | vectors | sim | sim-docker | clean"
	@echo "sim/sim-docker depend on vectors: the TB compares its state"
	@echo "sequence against the Python co-model, and a missing golden"
	@echo "would silently skip that check"
	@echo "sim requires host verilator (>=5 with --binary)"
	@echo "sim-docker uses $(VERILATOR_IMAGE) (preferred CI path)"
	@echo "Icarus is not used: packed structs/packages are incomplete there"

lint:
	@cd $(REPO) && PYTHONPATH=src python3 src/physical_agent/hdl/lint_sources.py --root $(ROOT)

vectors:
	@cd $(ROOT)/../.. && PYTHONPATH=src python3 -m physical_agent.hdl.export_vectors --out $(BUILD)/vectors

sim: vectors
	@mkdir -p $(BUILD)
	@if command -v verilator >/dev/null 2>&1; then \
	  verilator --binary -j 0 -I$(ROOT)/include -Wno-fatal --top-module tb_franklin_ctrl \
	    -Mdir $(BUILD)/obj_dir -f $(FILELIST) $(ROOT)/tb/tb_franklin_ctrl.sv && \
	  $(BUILD)/obj_dir/Vtb_franklin_ctrl; \
	else \
	  echo "No host verilator — try: make sim-docker"; \
	  exit 2; \
	fi

sim-docker: vectors
	@mkdir -p $(BUILD)
	@docker run --rm -v $(REPO):/work -w /work/hdl/franklin_ctrl $(VERILATOR_IMAGE) \
	  --binary -j 0 -Iinclude -Wno-fatal --top-module tb_franklin_ctrl \
	  -Mdir build/obj_dir -f filelist.f tb/tb_franklin_ctrl.sv
	@docker run --rm --entrypoint ./build/obj_dir/Vtb_franklin_ctrl \
	  -v $(REPO):/work -w /work/hdl/franklin_ctrl $(VERILATOR_IMAGE)

clean:
	rm -rf $(BUILD) $(ROOT)/obj_dir
