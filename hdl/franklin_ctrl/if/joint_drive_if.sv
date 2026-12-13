// Per-joint drive interface (design-session joint drive, not WBC).

interface joint_drive_if #(
    parameter int unsigned N = franklin_pkg::MAX_JOINTS
) (
    input logic clk,
    input logic rst_n
);
  import franklin_pkg::*;

  logic            cmd_valid;
  logic            cmd_ready;
  logic [2:0]      joint_id;
  pos_um_t         target_um;
  logic            commit;       // write measured pose back (DesignSession.commit)
  logic            auto_stroke;

  joint_status_t   status [N];
  logic            any_untracked;
  logic            any_unsettled;
  logic            drive_fault;

  // Safety — drive must freeze when asserted.
  logic            estop;
  logic            torque_limit_hit;
  logic            collision_stop;

  modport ctrl (
    input  clk, rst_n, cmd_valid, joint_id, target_um, commit, auto_stroke,
           estop, torque_limit_hit, collision_stop,
    output cmd_ready, status, any_untracked, any_unsettled, drive_fault
  );

  modport tb (
    input  clk, rst_n, cmd_ready, status, any_untracked, any_unsettled, drive_fault,
    output cmd_valid, joint_id, target_um, commit, auto_stroke,
           estop, torque_limit_hit, collision_stop
  );

endinterface
