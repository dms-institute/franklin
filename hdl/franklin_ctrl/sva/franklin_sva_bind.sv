// Bind the assertion modules to the RTL.
//
// Without this file the SVA in this directory were dead text: not listed in
// `filelist.f`, never elaborated, never attached to anything. Four property
// modules compiled by nothing and checked nothing, while reading — in the
// tree, in the README table — as if the protocol contracts were formally
// guarded. An assertion that cannot fail is worse than no assertion, because
// it is counted as evidence.
//
// `bind` is used rather than instantiation inside the RTL so the checkers stay
// out of the synthesizable path: the same `franklin_ctrl_top` elaborates with
// or without this file, and the assertions are a verification artefact rather
// than logic that would end up on a device.

`ifndef FRANKLIN_SVA_BIND_SV
`define FRANKLIN_SVA_BIND_SV

bind safety_latch safety_sva u_safety_sva (
    .clk(clk),
    .rst_n(rst_n),
    .estop_in(estop_in),
    .estop(estop),
    .authorized(authorized),
    .clear_estop_req(clear_estop_req),
    .freeze_actuators(freeze_actuators),
    .torque_limit_hit(torque_limit_hit),
    .collision_stop(collision_stop)
);

// `objective_judge` names the sampling strobe `sample`; the property module
// calls it `judge_go`. Binding by name across that difference is the point of
// a port-based checker.
bind objective_judge objective_sva u_objective_sva (
    .clk(clk),
    .rst_n(rst_n),
    .judge_go(sample),
    .passed_comb(passed_comb),
    .passed(passed),
    .check_inside(check_inside),
    .check_rest(check_rest),
    .check_released(check_released)
);

bind joint_drive_ctrl joint_drive_sva u_joint_drive_sva (
    .clk(clk),
    .rst_n(rst_n),
    .cmd_valid(cmd_valid),
    .cmd_ready(cmd_ready),
    .joint_id(joint_id),
    .target_um(target_um),
    .measured_um(joint0_measured_um),
    // The *latched* limits, not the command's — that is what the clamp was
    // actually measured against.
    .limit_lo_um(joint0_limit_lo_um),
    .limit_hi_um(joint0_limit_hi_um),
    .estop(estop),
    .freeze(drive_fault)
);

bind task_loop_fsm task_loop_sva u_task_loop_sva (
    .clk(clk),
    .rst_n(rst_n),
    .state(state),
    .fail_code(fail_code),
    .busy(busy),
    .passed(passed),
    .start(start),
    .authorized(authorized),
    .estop(estop),
    .plan_valid(plan_valid),
    .exec_go(exec_go),
    .judge_go(judge_go)
);

`endif
