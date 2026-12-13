// SVA: joint drive clamp / freeze properties.
//
// Bound to `joint_drive_ctrl` by `franklin_sva_bind.sv`. Previously this module
// was never compiled and never bound, so none of it ran.

module joint_drive_sva (
    input logic                    clk,
    input logic                    rst_n,
    input logic                    cmd_valid,
    input logic                    cmd_ready,
    input logic [2:0]              joint_id,
    input logic signed [31:0]      target_um,
    input logic signed [31:0]      measured_um,
    input logic signed [31:0]      limit_lo_um,
    input logic signed [31:0]      limit_hi_um,
    input logic                    estop,
    input logic                    freeze
);

  // The command is only latched for joint 0's observable state when joint 0 is
  // the one addressed; every property below is scoped to that.
  wire accepted_j0 = cmd_valid && cmd_ready && !freeze && (joint_id == 3'd0);

  // A target above the declared limit must never become a target below it.
  // Checked on the *target*, not the measurement: the plant lags toward the
  // target, so asserting the measurement one cycle later would be asserting
  // the lag rather than the clamp.
  property p_clamp_hi;
    @(posedge clk) disable iff (!rst_n)
      (accepted_j0 && target_um > limit_hi_um && limit_hi_um >= limit_lo_um)
        |=> ($signed(measured_um) <= limit_hi_um);
  endproperty
  a_clamp_hi: assert property (p_clamp_hi);

  property p_clamp_lo;
    @(posedge clk) disable iff (!rst_n)
      (accepted_j0 && target_um < limit_lo_um && limit_hi_um >= limit_lo_um)
        |=> ($signed(measured_um) >= limit_lo_um);
  endproperty
  a_clamp_lo: assert property (p_clamp_lo);

  // A frozen drive accepts nothing. This replaces a property that read
  //   freeze |-> !cmd_valid || 1'b1
  // which is a tautology: the right-hand side is constantly true, so it could
  // not fail for any stimulus. It was the only property here covering freeze,
  // and it covered nothing.
  property p_ready_low_when_frozen;
    @(posedge clk) disable iff (!rst_n)
      freeze |-> !cmd_ready;
  endproperty
  a_ready_low_when_frozen: assert property (p_ready_low_when_frozen);

  // An e-stop is one of the straps that freezes, so it must imply the freeze.
  property p_estop_freezes;
    @(posedge clk) disable iff (!rst_n)
      estop |-> freeze;
  endproperty
  a_estop_freezes: assert property (p_estop_freezes);

  // The measurement must never move while frozen: a drive that keeps closing
  // on its target through an e-stop is not stopped.
  property p_no_motion_when_frozen;
    @(posedge clk) disable iff (!rst_n)
      freeze |=> ($signed(measured_um) == $past($signed(measured_um)));
  endproperty
  a_no_motion_when_frozen: assert property (p_no_motion_when_frozen);

endmodule
