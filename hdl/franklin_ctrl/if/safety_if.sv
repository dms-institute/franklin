// Safety strap interface — emergency-stop / torque / collision / auth.

interface safety_if (
    input logic clk,
    input logic rst_n
);
  logic estop;              // latched until cleared by authorized path
  logic torque_limit_hit;
  logic collision_stop;
  logic authorized;         // false → refuse actuation
  logic clear_estop_req;    // only authorized host may pulse
  logic freeze_actuators;   // OR of blocking straps

  modport mon (
    input clk, rst_n, estop, torque_limit_hit, collision_stop,
          authorized, clear_estop_req, freeze_actuators
  );

  modport dut (
    input  clk, rst_n, clear_estop_req, authorized,
           torque_limit_hit, collision_stop,
    output estop, freeze_actuators
  );

endinterface
