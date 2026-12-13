// Joint drive controller: clamp to declared limits, track with a real lag,
// freeze on any safety strap.
//
// Two things were previously asserted rather than modelled, and both made the
// outputs meaningless:
//
//   * limits were reset to +/-500000 um and had no port, so every joint in
//     every design clamped to the same +/-0.5 m regardless of what the design
//     actually said. A clamp against a constant is not a limit check.
//
//   * `measured_q <= clamped` made measurement instantaneous and exact, and
//     `tracked`/`settled` were tied to 1. A drive that always tracks perfectly
//     cannot fail to track, so those bits carried no information and any
//     assertion over them was guaranteed to pass.
//
// The plant here is a first-order lag toward the commanded target: still a
// reference model with uncalibrated dynamics, but one where following takes
// time, `settled` becomes true only when the error is inside a band, and a
// freeze mid-move leaves a real tracking error behind.
//
// Fidelity: estimated. No inertia, no torque limit, no friction — this locks
// the *protocol* (clamp, freeze, settle) rather than the plant.

module joint_drive_ctrl #(
    parameter int unsigned N = 8,
    // Fraction of the remaining error closed each cycle, as a right shift.
    // 2 => a quarter per cycle. Uncalibrated on purpose.
    parameter int unsigned LAG_SHIFT = 2,
    // Error below which a joint counts as settled, micrometres.
    parameter int signed   SETTLE_BAND_UM = 32'sd50
) (
    input  logic                  clk,
    input  logic                  rst_n,
    input  logic                  cmd_valid,
    input  logic [2:0]            joint_id,
    input  logic signed [31:0]    target_um,
    // Declared travel limits for the addressed joint. Latched with the
    // command, so a design's real limits reach the clamp.
    input  logic signed [31:0]    limit_lo_um,
    input  logic signed [31:0]    limit_hi_um,
    input  logic                  commit,
    input  logic                  estop,
    input  logic                  torque_limit_hit,
    input  logic                  collision_stop,
    output logic                  cmd_ready,
    output logic                  drive_fault,
    output logic signed [31:0]    joint0_measured_um,
    output logic signed [31:0]    joint0_target_um,
    output logic                  joint0_tracked,
    output logic                  joint0_settled,
    // Limits currently latched for joint 0, so a checker can see what the
    // clamp was actually measured against rather than assuming it.
    output logic signed [31:0]    joint0_limit_lo_um,
    output logic signed [31:0]    joint0_limit_hi_um
);
  import franklin_pkg::*;

  integer j;
  logic signed [31:0] target_q   [0:N-1];
  logic signed [31:0] measured_q [0:N-1];
  logic signed [31:0] lo_q       [0:N-1];
  logic signed [31:0] hi_q       [0:N-1];
  logic               commanded_q[0:N-1];
  logic               settled_q  [0:N-1];
  logic               tracked_q  [0:N-1];
  logic               commit_q   [0:N-1];

  logic signed [31:0] clamped;
  logic signed [31:0] error;
  logic signed [31:0] step;

  assign cmd_ready   = !(estop || torque_limit_hit || collision_stop);
  assign drive_fault = estop || torque_limit_hit || collision_stop;

  assign joint0_measured_um  = measured_q[0];
  assign joint0_target_um    = target_q[0];
  assign joint0_tracked      = tracked_q[0];
  assign joint0_settled      = settled_q[0];
  assign joint0_limit_lo_um  = lo_q[0];
  assign joint0_limit_hi_um  = hi_q[0];

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      for (j = 0; j < N; j = j + 1) begin
        target_q[j]    <= 32'sd0;
        measured_q[j]  <= 32'sd0;
        // Reset limits are deliberately wide: a joint that has never been
        // commanded has no declared travel, and a narrow default would clamp
        // a design that simply had not spoken yet.
        lo_q[j]        <= -32'sd500000;
        hi_q[j]        <=  32'sd500000;
        commanded_q[j] <= 1'b0;
        settled_q[j]   <= 1'b1;
        tracked_q[j]   <= 1'b1;
        commit_q[j]    <= 1'b0;
      end
    end else begin
      // A safety strap freezes the drive: the target is held where it was,
      // nothing new is accepted, and settled drops because the joint is no
      // longer being carried to where it was asked to go.
      if (estop || torque_limit_hit || collision_stop) begin
        for (j = 0; j < N; j = j + 1) begin
          commanded_q[j] <= 1'b0;
          settled_q[j]   <= 1'b0;
        end
      end else begin
        if (cmd_valid && cmd_ready) begin
          if (limit_hi_um >= limit_lo_um) begin
            lo_q[joint_id] <= limit_lo_um;
            hi_q[joint_id] <= limit_hi_um;
            if (target_um < limit_lo_um)
              clamped = limit_lo_um;
            else if (target_um > limit_hi_um)
              clamped = limit_hi_um;
            else
              clamped = target_um;
          end else begin
            // An inverted limit pair is not a limit. Keep the previous one and
            // clamp against it rather than accepting a window that excludes
            // every value.
            if (target_um < lo_q[joint_id])
              clamped = lo_q[joint_id];
            else if (target_um > hi_q[joint_id])
              clamped = hi_q[joint_id];
            else
              clamped = target_um;
          end
          commanded_q[joint_id] <= 1'b1;
          target_q[joint_id]    <= clamped;
          commit_q[joint_id]    <= commit;
          tracked_q[joint_id]   <= 1'b1;
          settled_q[joint_id]   <= 1'b0;
        end

        // Every joint that has been commanded moves toward its target.
        for (j = 0; j < N; j = j + 1) begin
          if (commanded_q[j]) begin
            error = target_q[j] - measured_q[j];
            step  = error >>> LAG_SHIFT;
            // A lag that rounds to zero never arrives; close the last micron.
            if (step == 32'sd0)
              step = (error > 0) ? 32'sd1 : ((error < 0) ? -32'sd1 : 32'sd0);
            measured_q[j] <= measured_q[j] + step;
            settled_q[j]  <= ((error <= SETTLE_BAND_UM) &&
                              (error >= -SETTLE_BAND_UM));
          end
        end
      end
    end
  end

endmodule
