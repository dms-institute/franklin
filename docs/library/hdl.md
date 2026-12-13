# Control HDL co-model

Optional control HDL binding for co-model checks against declared I/O and drives.

## Surfaces

- MCP: `bind_control_hdl`, `check_control_hdl_binding`
- CLI: `hdl-lint`, `hdl-vectors`, `hdl-sim`
- Tree: `hdl/franklin_ctrl/` (rtl/tb/sva); Python helpers under `hdl/`
- Adapter: `franklin_ctrl_hdl` (partial)

Firmware compile must not flash hardware or bypass authorization. See [Firmware compile](compile-firmware.md).
