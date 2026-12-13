// Top-level Franklin control reference: safety + task loop + sequencer + joints.
// No SV interfaces in the elaboration path — Icarus / Verilator friendly.

module franklin_ctrl_top (
    input  logic clk,
    input  logic rst_n,

    // Task host
    input  logic                         start,
    input  logic                         observe_ack,
    input  franklin_pkg::observation_t   observation,
    input  logic                         plan_valid,
    input  logic [3:0]                   plan_len,
    input  franklin_pkg::operation_t     plan [0:franklin_pkg::MAX_OPS-1],
    input  franklin_pkg::aabb_um_t       workspace_um,
    input  franklin_pkg::aabb_um_t       container_um,
    input  logic                         op_done_pulse,
    input  logic                         op_fault_pulse,

    output logic                         observe_req,
    output logic                         busy,
    output logic                         done,
    output logic                         passed,
    output franklin_pkg::fail_code_e     fail_code,
    output franklin_pkg::task_state_e    state,
    output logic                         exec_go,
    output logic                         op_fire,
    output logic [3:0]                   op_index,
    output franklin_pkg::operation_t     op_current,

    // Joint host
    input  logic                         joint_cmd_valid,
    input  logic [2:0]                   joint_id,
    input  franklin_pkg::pos_um_t        joint_target_um,
    // Declared travel limits for the addressed joint. Without these the drive
    // clamped every joint of every design to the same hardcoded window.
    input  franklin_pkg::pos_um_t        joint_limit_lo_um,
    input  franklin_pkg::pos_um_t        joint_limit_hi_um,
    input  logic                         joint_commit,
    output logic                         joint_cmd_ready,
    output logic                         joint_drive_fault,
    output franklin_pkg::pos_um_t        joint0_measured_um,
    output franklin_pkg::pos_um_t        joint0_target_um,
    output logic                         joint0_tracked,
    output logic                         joint0_settled,

    // Safety
    input  logic                         estop_in,
    input  logic                         torque_limit_hit,
    input  logic                         collision_stop,
    input  logic                         authorized,
    input  logic                         clear_estop_req,
    output logic                         estop,
    output logic                         freeze_actuators,

    // Optional scoreboard (tie expected_* to TB)
    input  logic                         sb_clear,
    input  logic                         sb_expected_pass,
    input  franklin_pkg::fail_code_e     sb_expected_fail,
    output logic                         sb_match,
    output logic                         sb_checked
);
  import franklin_pkg::*;

  logic plan_ok;
  fail_code_e plan_fail;
  logic objective_pass_comb;
  logic objective_pass_q;
  logic check_inside, check_rest, check_released;
  logic judge_go;
  logic seq_done, seq_fault, seq_busy;
  logic exec_go_w;
  logic joint_cmd_gated;

  assign exec_go = exec_go_w;
  assign joint_cmd_gated = joint_cmd_valid && !freeze_actuators;

  safety_latch u_safety (
      .clk(clk),
      .rst_n(rst_n),
      .estop_in(estop_in),
      .torque_limit_hit(torque_limit_hit),
      .collision_stop(collision_stop),
      .authorized(authorized),
      .clear_estop_req(clear_estop_req),
      .estop(estop),
      .freeze_actuators(freeze_actuators)
  );

  plan_validator u_plan (
      .plan_len(plan_len),
      .plan(plan),
      .workspace_um(workspace_um),
      .plan_ok(plan_ok),
      .fail_code(plan_fail)
  );

  objective_judge u_judge (
      .clk(clk),
      .rst_n(rst_n),
      .sample(judge_go),
      .obs(observation),
      .container_um(container_um),
      .rest_lim_ums(DEFAULT_REST_LIM_UMS),
      .passed_comb(objective_pass_comb),
      .passed(objective_pass_q),
      .check_inside(check_inside),
      .check_rest(check_rest),
      .check_released(check_released)
  );

  operation_sequencer u_seq (
      .clk(clk),
      .rst_n(rst_n),
      .enable(exec_go_w),
      .abort(estop || torque_limit_hit || collision_stop),
      .plan_len(plan_len),
      .plan(plan),
      .op_done(op_done_pulse),
      .op_fault(op_fault_pulse),
      .busy(seq_busy),
      .seq_done(seq_done),
      .seq_fault(seq_fault),
      .op_index(op_index),
      .op_current(op_current),
      .op_fire(op_fire)
  );

  task_loop_fsm u_fsm (
      .clk(clk),
      .rst_n(rst_n),
      .start(start),
      .observe_ack(observe_ack),
      .observation(observation),
      .plan_valid(plan_valid),
      .plan_len(plan_len),
      .estop(estop),
      .torque_limit_hit(torque_limit_hit),
      .collision_stop(collision_stop),
      .authorized(authorized),
      .objective_pass(objective_pass_comb),
      .plan_ok(plan_ok),
      .plan_fail_code(plan_fail),
      .exec_done(seq_done),
      .exec_fault(seq_fault),
      .observe_req(observe_req),
      .busy(busy),
      .done(done),
      .passed(passed),
      .fail_code(fail_code),
      .state(state),
      .exec_go(exec_go_w),
      .judge_go(judge_go)
  );

  joint_drive_ctrl u_joints (
      .clk(clk),
      .rst_n(rst_n),
      .cmd_valid(joint_cmd_gated),
      .joint_id(joint_id),
      .target_um(joint_target_um),
      .limit_lo_um(joint_limit_lo_um),
      .limit_hi_um(joint_limit_hi_um),
      .commit(joint_commit),
      .estop(estop),
      .torque_limit_hit(torque_limit_hit),
      .collision_stop(collision_stop),
      .cmd_ready(joint_cmd_ready),
      .drive_fault(joint_drive_fault),
      .joint0_measured_um(joint0_measured_um),
      .joint0_target_um(joint0_target_um),
      .joint0_tracked(joint0_tracked),
      .joint0_settled(joint0_settled),
      .joint0_limit_lo_um(),
      .joint0_limit_hi_um()
  );

  objective_scoreboard u_sb (
      .clk(clk),
      .rst_n(rst_n),
      .clear(sb_clear || start),
      .sample(done),
      .expected_pass(sb_expected_pass),
      .actual_pass(passed),
      .expected_fail(sb_expected_fail),
      .actual_fail(fail_code),
      .match(sb_match),
      .checked(sb_checked),
      .mismatch_count()
  );

endmodule
