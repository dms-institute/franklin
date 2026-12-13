// Safety latch: estop sticks until authorized clear. Freeze OR of straps.
// Explicit ports for Icarus compatibility.

module safety_latch (
    input  logic clk,
    input  logic rst_n,
    input  logic estop_in,
    input  logic torque_limit_hit,
    input  logic collision_stop,
    input  logic authorized,
    input  logic clear_estop_req,
    output logic estop,
    output logic freeze_actuators
);
  logic estop_q;

  assign estop = estop_q;
  assign freeze_actuators =
      estop_q || torque_limit_hit || collision_stop || !authorized;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      estop_q <= 1'b0;
    end else begin
      if (estop_in)
        estop_q <= 1'b1;
      else if (clear_estop_req && authorized)
        estop_q <= 1'b0;
      // Unauthorized clear is ignored — agent must not clear e-stop.
    end
  end

endmodule
