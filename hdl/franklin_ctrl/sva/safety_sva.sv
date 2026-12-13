// SVA: safety latch properties.

module safety_sva (
    input logic clk,
    input logic rst_n,
    input logic estop_in,
    input logic estop,
    input logic authorized,
    input logic clear_estop_req,
    input logic freeze_actuators,
    input logic torque_limit_hit,
    input logic collision_stop
);

  // Sticky: estop_in sets estop; clear only when authorized.
  property p_estop_sets;
    @(posedge clk) disable iff (!rst_n)
      estop_in |=> estop;
  endproperty
  a_estop_sets: assert property (p_estop_sets);

  property p_unauthorized_clear_ignored;
    @(posedge clk) disable iff (!rst_n)
      (clear_estop_req && !authorized && estop) |=> estop;
  endproperty
  a_unauthorized_clear_ignored: assert property (p_unauthorized_clear_ignored);

  property p_freeze_or;
    @(posedge clk) disable iff (!rst_n)
      (estop || torque_limit_hit || collision_stop || !authorized) |-> freeze_actuators;
  endproperty
  a_freeze_or: assert property (p_freeze_or);

endmodule
