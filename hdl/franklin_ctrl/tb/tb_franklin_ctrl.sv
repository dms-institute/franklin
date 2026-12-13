// Directed TB for franklin_ctrl_top (Icarus -g2012 / Verilator / commercial).
// Avoids assignment patterns / bare package enums inside automatic tasks for Icarus.

`timescale 1ns/1ps

module tb_franklin_ctrl;
  import franklin_pkg::*;

  logic clk, rst_n;
  logic start, observe_ack, plan_valid;
  logic [3:0] plan_len;
  observation_t observation;
  operation_t plan [0:MAX_OPS-1];
  aabb_um_t workspace_um, container_um;
  logic op_done_pulse, op_fault_pulse;
  logic observe_req, busy, done, passed;
  fail_code_e fail_code;
  task_state_e state;
  logic exec_go, op_fire;
  logic [3:0] op_index;
  operation_t op_current;

  logic joint_cmd_valid, joint_cmd_ready, joint_drive_fault, joint_commit;
  logic [2:0] joint_id;
  pos_um_t joint_target_um;
  pos_um_t joint_limit_lo_um, joint_limit_hi_um;
  logic joint0_tracked, joint0_settled;
  pos_um_t joint0_measured_um, joint0_target_um;

  logic estop_in, torque_limit_hit, collision_stop, authorized, clear_estop_req;
  logic estop, freeze_actuators;

  logic sb_clear, sb_expected_pass, sb_match, sb_checked;
  fail_code_e sb_expected_fail;

  integer errors, cycles, ops_fired;

  // Python co-model parity. `export_vectors` has always written this file and
  // nothing has ever read it, so the reference model and the RTL were each
  // tested alone and never against each other — which is the one thing having
  // both is for.
  localparam int unsigned MAX_GOLDEN = 64;
  logic [7:0] golden_state [0:MAX_GOLDEN-1];
  logic [7:0] raw_golden   [0:MAX_GOLDEN-1];
  integer     golden_len;
  logic [7:0] observed_state [0:MAX_GOLDEN-1];
  integer     observed_len;
  integer     gi;
  logic       parity_enabled;
  integer i;
  logic inject_op_fault;

  franklin_ctrl_top dut (
    .clk(clk), .rst_n(rst_n),
    .start(start), .observe_ack(observe_ack), .observation(observation),
    .plan_valid(plan_valid), .plan_len(plan_len), .plan(plan),
    .workspace_um(workspace_um), .container_um(container_um),
    .op_done_pulse(op_done_pulse), .op_fault_pulse(op_fault_pulse),
    .observe_req(observe_req), .busy(busy), .done(done), .passed(passed),
    .fail_code(fail_code), .state(state),
    .exec_go(exec_go), .op_fire(op_fire), .op_index(op_index), .op_current(op_current),
    .joint_cmd_valid(joint_cmd_valid), .joint_id(joint_id),
    .joint_target_um(joint_target_um),
    .joint_limit_lo_um(joint_limit_lo_um), .joint_limit_hi_um(joint_limit_hi_um),
    .joint_commit(joint_commit),
    .joint0_tracked(joint0_tracked), .joint0_settled(joint0_settled),
    .joint_cmd_ready(joint_cmd_ready), .joint_drive_fault(joint_drive_fault),
    .joint0_measured_um(joint0_measured_um), .joint0_target_um(joint0_target_um),
    .estop_in(estop_in), .torque_limit_hit(torque_limit_hit),
    .collision_stop(collision_stop), .authorized(authorized),
    .clear_estop_req(clear_estop_req), .estop(estop),
    .freeze_actuators(freeze_actuators),
    .sb_clear(sb_clear), .sb_expected_pass(sb_expected_pass),
    .sb_expected_fail(sb_expected_fail), .sb_match(sb_match), .sb_checked(sb_checked)
  );

  initial clk = 1'b0;
  always #5 clk = ~clk;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      op_done_pulse <= 1'b0;
      op_fault_pulse <= 1'b0;
      ops_fired <= 0;
    end else begin
      op_done_pulse <= 1'b0;
      op_fault_pulse <= 1'b0;
      if (op_fire && !estop) begin
        ops_fired <= ops_fired + 1;
        if (inject_op_fault) op_fault_pulse <= 1'b1;
        else op_done_pulse <= 1'b1;
      end
    end
  end

  // Record each *change* of state, so the comparison is against the sequence
  // the co-model emits rather than against how many cycles each state took.
  task record_state;
    begin
      if (parity_enabled && observed_len < MAX_GOLDEN) begin
        if (observed_len == 0 || observed_state[observed_len-1] != state) begin
          observed_state[observed_len] = state;
          observed_len = observed_len + 1;
        end
      end
    end
  endtask

  task tick;
    input integer n;
    integer k;
    begin
      // Settle one nanosecond past the edge before returning. Stimulus applied
      // in the *same* active region as the clock edge races the DUT's own
      // always_ff: whether the flop sees the old or the new value is undefined,
      // and it differed from what SVA samples in the preponed region. The
      // directed checks happened to pass; the bound assertions did not, which
      // is how the race was found. Driving inputs off the edge removes it.
      for (k = 0; k < n; k = k + 1) begin
        @(posedge clk);
        #1;
        record_state();
      end
    end
  endtask

  task zero_observation;
    begin
      observation.block_x_um = 32'sd0;
      observation.block_y_um = 32'sd0;
      observation.block_z_um = 32'sd0;
      observation.block_vx_ums = 32'sd0;
      observation.block_vy_ums = 32'sd0;
      observation.block_vz_ums = 32'sd0;
      observation.gripper_holding = 1'b0;
      observation.valid = 1'b0;
    end
  endtask

  task clear_plan;
    begin
      for (i = 0; i < MAX_OPS; i = i + 1) begin
        plan[i].kind = franklin_pkg::OP_NOP;
        plan[i].x_um = 32'sd0;
        plan[i].y_um = 32'sd0;
        plan[i].z_um = 32'sd0;
        plan[i].expect_force_closure = 1'b0;
      end
    end
  endtask

  task reset_dut;
    begin
      rst_n = 1'b0;
      start = 1'b0;
      observe_ack = 1'b0;
      plan_valid = 1'b0;
      plan_len = 4'd0;
      zero_observation();
      clear_plan();
      joint_cmd_valid = 1'b0;
      joint_commit = 1'b0;
      joint_limit_lo_um = -32'sd500000;
      joint_limit_hi_um =  32'sd500000;
      estop_in = 1'b0;
      torque_limit_hit = 1'b0;
      collision_stop = 1'b0;
      authorized = 1'b1;
      clear_estop_req = 1'b0;
      inject_op_fault = 1'b0;
      sb_clear = 1'b0;
      sb_expected_pass = 1'b0;
      sb_expected_fail = franklin_pkg::FAIL_NONE;
      workspace_um.x_min_um = -32'sd500000;
      workspace_um.x_max_um = 32'sd500000;
      workspace_um.y_min_um = -32'sd500000;
      workspace_um.y_max_um = 32'sd500000;
      workspace_um.z_min_um = 32'sd0;
      workspace_um.z_max_um = 32'sd500000;
      container_um = default_container_um();
      tick(4);
      rst_n = 1'b1;
      tick(2);
      ops_fired = 0;
    end
  endtask

  task drive_to_execute;
    begin
      start = 1'b1; tick(1); start = 1'b0;
      wait (state == franklin_pkg::ST_OBSERVE || state == franklin_pkg::ST_FAULT);
      if (state == franklin_pkg::ST_FAULT) disable drive_to_execute;
      observation.valid = 1'b1;
      observation.block_x_um = 32'sd100000;
      observation.block_y_um = 32'sd0;
      observation.block_z_um = 32'sd40000;
      observation.gripper_holding = 1'b0;
      observation.block_vx_ums = 32'sd0;
      observation.block_vy_ums = 32'sd0;
      observation.block_vz_ums = 32'sd0;
      observe_ack = 1'b1; tick(1); observe_ack = 1'b0;
      plan_valid = 1'b1;
    end
  endtask

  task present_success_obs;
    begin
      observation.block_x_um = 32'sd250000;
      observation.block_y_um = 32'sd0;
      observation.block_z_um = 32'sd40000;
      observation.block_vx_ums = 32'sd0;
      observation.block_vy_ums = 32'sd0;
      observation.block_vz_ums = 32'sd0;
      observation.gripper_holding = 1'b0;
      observation.valid = 1'b1;
    end
  endtask

  task run_success_episode;
    begin
      sb_expected_pass = 1'b1;
      sb_expected_fail = franklin_pkg::FAIL_NONE;
      drive_to_execute();
      plan_len = 4'd2;
      plan[0].kind = franklin_pkg::OP_GRASP_BLOCK;
      plan[1].kind = franklin_pkg::OP_PLACE_BLOCK;
      plan[1].x_um = 32'sd250000;
      plan[1].y_um = 32'sd0;
      plan[1].z_um = 32'sd40000;
      tick(2);
      wait (state == franklin_pkg::ST_EXECUTE || state == franklin_pkg::ST_FAULT ||
            state == franklin_pkg::ST_JUDGE || state == franklin_pkg::ST_DONE);
      present_success_obs();
      begin : success_wait
        integer wi;
        for (wi = 0; wi < 40; wi = wi + 1) begin
          if (done) disable success_wait;
          if (state == franklin_pkg::ST_EXECUTE || state == franklin_pkg::ST_JUDGE)
            present_success_obs();
          tick(1);
        end
      end
      if (!(done && passed && fail_code == franklin_pkg::FAIL_NONE)) begin
        $error("success: expected DONE/PASS got state=%0d fail=%0d passed=%0b",
               state, fail_code, passed);
        errors = errors + 1;
      end
      if (ops_fired < 2) begin
        $error("success: expected >=2 ops fired, got %0d", ops_fired);
        errors = errors + 1;
      end
      if (sb_checked && !sb_match) begin
        $error("success: scoreboard mismatch");
        errors = errors + 1;
      end
    end
  endtask

  task run_unreachable_episode;
    begin
      sb_expected_pass = 1'b0;
      sb_expected_fail = franklin_pkg::FAIL_UNREACHABLE;
      drive_to_execute();
      plan_len = 4'd1;
      plan[0].kind = franklin_pkg::OP_MOVE_TCP;
      plan[0].x_um = 32'sd900000;
      plan[0].y_um = 32'sd0;
      plan[0].z_um = 32'sd40000;
      tick(8);
      if (!(done && !passed && fail_code == franklin_pkg::FAIL_UNREACHABLE)) begin
        $error("unreachable: fail=%0d state=%0d", fail_code, state);
        errors = errors + 1;
      end
    end
  endtask

  task run_empty_plan_episode;
    begin
      sb_expected_pass = 1'b0;
      sb_expected_fail = franklin_pkg::FAIL_PREFLIGHT;
      drive_to_execute();
      plan_len = 4'd0;
      plan_valid = 1'b1;
      tick(6);
      if (!(done && fail_code == franklin_pkg::FAIL_PREFLIGHT)) begin
        $error("empty plan: fail=%0d", fail_code);
        errors = errors + 1;
      end
    end
  endtask

  task run_estop_mid_execute;
    begin
      sb_expected_pass = 1'b0;
      sb_expected_fail = franklin_pkg::FAIL_ESTOP;
      drive_to_execute();
      plan_len = 4'd3;
      plan[0].kind = franklin_pkg::OP_MOVE_TCP;
      plan[0].x_um = 32'sd0;
      plan[0].y_um = 32'sd0;
      plan[0].z_um = 32'sd40000;
      plan[1].kind = franklin_pkg::OP_GRASP_BLOCK;
      plan[2].kind = franklin_pkg::OP_PLACE_BLOCK;
      plan[2].x_um = 32'sd250000;
      plan[2].y_um = 32'sd0;
      plan[2].z_um = 32'sd40000;
      tick(3);
      wait (state == franklin_pkg::ST_EXECUTE || done);
      estop_in = 1'b1; tick(2); estop_in = 1'b0;
      tick(6);
      if (!(estop && fail_code == franklin_pkg::FAIL_ESTOP)) begin
        $error("estop mid-exec: estop=%0b fail=%0d", estop, fail_code);
        errors = errors + 1;
      end
      authorized = 1'b0;
      clear_estop_req = 1'b1; tick(2); clear_estop_req = 1'b0;
      if (!estop) begin $error("unauthorized clear"); errors = errors + 1; end
      authorized = 1'b1;
      clear_estop_req = 1'b1; tick(2); clear_estop_req = 1'b0;
      if (estop) begin $error("authorized clear failed"); errors = errors + 1; end
    end
  endtask

  task run_holding_fails_judge;
    begin
      sb_expected_pass = 1'b0;
      sb_expected_fail = franklin_pkg::FAIL_OBJECTIVE;
      drive_to_execute();
      plan_len = 4'd1;
      plan[0].kind = franklin_pkg::OP_PLACE_BLOCK;
      plan[0].x_um = 32'sd250000;
      plan[0].y_um = 32'sd0;
      plan[0].z_um = 32'sd40000;
      tick(2);
      wait (state == franklin_pkg::ST_EXECUTE || state == franklin_pkg::ST_JUDGE || done);
      begin : holding_wait
        integer wi;
        for (wi = 0; wi < 20; wi = wi + 1) begin
          observation.block_x_um = 32'sd250000;
          observation.block_y_um = 32'sd0;
          observation.block_z_um = 32'sd40000;
          observation.gripper_holding = 1'b1;
          observation.valid = 1'b1;
          if (done) disable holding_wait;
          tick(1);
        end
      end
      if (!(done && !passed && fail_code == franklin_pkg::FAIL_OBJECTIVE)) begin
        $error("holding judge: fail=%0d passed=%0b", fail_code, passed);
        errors = errors + 1;
      end
    end
  endtask

  task run_actuation_fault;
    begin
      sb_expected_pass = 1'b0;
      sb_expected_fail = franklin_pkg::FAIL_ACTUATION;
      inject_op_fault = 1'b1;
      drive_to_execute();
      plan_len = 4'd2;
      plan[0].kind = franklin_pkg::OP_MOVE_TCP;
      plan[0].x_um = 32'sd0;
      plan[0].y_um = 32'sd0;
      plan[0].z_um = 32'sd40000;
      plan[1].kind = franklin_pkg::OP_GRASP_BLOCK;
      tick(2);
      wait (state == franklin_pkg::ST_EXECUTE || done);
      begin : act_wait
        integer wi;
        for (wi = 0; wi < 20; wi = wi + 1) begin
          if (done) disable act_wait;
          tick(1);
        end
      end
      inject_op_fault = 1'b0;
      if (!(done && fail_code == franklin_pkg::FAIL_ACTUATION)) begin
        $error("actuation fault: fail=%0d state=%0d", fail_code, state);
        errors = errors + 1;
      end
    end
  endtask

  task run_joint_clamp;
    integer wi;
    begin
      // Limits now come from the design rather than a hardcoded constant, so
      // the clamp is checked against the window that was actually declared.
      joint_id = 3'd0;
      joint_limit_lo_um = -32'sd120000;
      joint_limit_hi_um =  32'sd120000;
      joint_target_um = 32'sd800000;
      joint_commit = 1'b1;
      joint_cmd_valid = 1'b1; tick(1); joint_cmd_valid = 1'b0;
      if (joint0_target_um != 32'sd120000) begin
        $error("joint clamp expected target 120000 got %0d", joint0_target_um);
        errors = errors + 1;
      end
      // The plant lags, so settling takes time. A drive that arrives instantly
      // cannot fail to track, which is why `settled` used to mean nothing.
      if (joint0_settled) begin
        $error("joint should not be settled on the cycle it was commanded");
        errors = errors + 1;
      end
      for (wi = 0; wi < 200; wi = wi + 1) begin
        if (joint0_settled) disable clamp_settle;
        tick(1);
      end
      begin : clamp_settle
      end
      if (!joint0_settled) begin
        $error("joint never settled: measured %0d target %0d",
               joint0_measured_um, joint0_target_um);
        errors = errors + 1;
      end
      if (joint0_measured_um > 32'sd120000) begin
        $error("joint overshot its limit: %0d", joint0_measured_um);
        errors = errors + 1;
      end
    end
  endtask

  task run_joint_freeze;
    integer wi;
    logic signed [31:0] frozen_at;
    begin
      // A drive that keeps closing on its target through an e-stop is not
      // stopped. Nothing previously exercised that.
      joint_id = 3'd0;
      joint_limit_lo_um = -32'sd500000;
      joint_limit_hi_um =  32'sd500000;
      joint_target_um = 32'sd400000;
      joint_commit = 1'b1;
      joint_cmd_valid = 1'b1; tick(1); joint_cmd_valid = 1'b0;
      tick(3);
      estop_in = 1'b1; tick(2); estop_in = 1'b0;
      frozen_at = joint0_measured_um;
      tick(10);
      if (joint0_measured_um != frozen_at) begin
        $error("joint moved while frozen: %0d -> %0d",
               frozen_at, joint0_measured_um);
        errors = errors + 1;
      end
      if (joint_cmd_ready) begin
        $error("drive accepted commands while frozen");
        errors = errors + 1;
      end
      clear_estop_req = 1'b1; tick(2); clear_estop_req = 1'b0;
    end
  endtask

  // Compare the DUT's state sequence against the Python reference model's.
  task load_golden;
    integer f;
    begin
      for (gi = 0; gi < MAX_GOLDEN; gi = gi + 1) begin
        golden_state[gi] = 8'hFF;
        raw_golden[gi]   = 8'hFF;
      end
      f = $fopen("build/vectors/task_loop_states.mem", "r");
      if (f == 0) begin
        parity_enabled = 1'b0;
      end else begin
        $fclose(f);
        $readmemh("build/vectors/task_loop_states.mem", raw_golden);
        // Collapse consecutive repeats. The co-model emits one frame per step,
        // so EXECUTE appears once per operation; the RTL holds EXECUTE for as
        // many cycles as the host handshake takes. Comparing frame counts would
        // be comparing host timing, not the protocol. The *transition sequence*
        // is what both sides genuinely agree on, so that is what is compared.
        golden_len = 0;
        for (gi = 0; gi < MAX_GOLDEN; gi = gi + 1) begin
          if (raw_golden[gi] !== 8'hFF) begin
            if (golden_len == 0 || golden_state[golden_len-1] !== raw_golden[gi]) begin
              golden_state[golden_len] = raw_golden[gi];
              golden_len = golden_len + 1;
            end
          end
        end
        parity_enabled = (golden_len > 0);
      end
      observed_len = 0;
    end
  endtask

  task check_parity;
    integer mism;
    begin
      if (!parity_enabled) begin
        $display("[TB] parity SKIPPED (no vectors; run `make vectors`)");
      end else begin
        mism = 0;
        if (observed_len != golden_len) begin
          $error("parity: RTL walked %0d states, co-model %0d",
                 observed_len, golden_len);
          errors = errors + 1;
          mism = 1;
        end
        for (gi = 0; gi < golden_len && gi < observed_len; gi = gi + 1) begin
          if (observed_state[gi] !== golden_state[gi]) begin
            $error("parity: step %0d RTL=%0d co-model=%0d",
                   gi, observed_state[gi], golden_state[gi]);
            errors = errors + 1;
            mism = 1;
          end
        end
        if (mism == 0)
          $display("[TB] parity OK (%0d states match the Python co-model)",
                   golden_len);
      end
    end
  endtask

  task run_unauthorized_start;
    begin
      sb_expected_pass = 1'b0;
      sb_expected_fail = franklin_pkg::FAIL_UNAUTHORIZED;
      authorized = 1'b0;
      start = 1'b1; tick(1); start = 1'b0;
      tick(4);
      if (!(done && fail_code == franklin_pkg::FAIL_UNAUTHORIZED)) begin
        $error("unauthorized start: fail=%0d", fail_code);
        errors = errors + 1;
      end
      authorized = 1'b1;
    end
  endtask

  initial begin
    parity_enabled = 1'b0;
    golden_len = 0;
    observed_len = 0;
    errors = 0;
    reset_dut();
    $display("[TB] success");
    load_golden();
    run_success_episode();
    check_parity();
    reset_dut();
    $display("[TB] unreachable");
    run_unreachable_episode();
    reset_dut();
    $display("[TB] empty plan");
    run_empty_plan_episode();
    reset_dut();
    $display("[TB] estop");
    run_estop_mid_execute();
    reset_dut();
    $display("[TB] holding fails judge");
    run_holding_fails_judge();
    reset_dut();
    $display("[TB] actuation fault");
    run_actuation_fault();
    reset_dut();
    $display("[TB] unauthorized start");
    run_unauthorized_start();
    reset_dut();
    $display("[TB] joint clamp");
    run_joint_clamp();
    reset_dut();
    $display("[TB] joint freeze");
    run_joint_freeze();
    tick(5);
    if (errors == 0) begin
      $display("TB_FRANKLIN_CTRL PASS");
      $finish;
    end else begin
      $display("TB_FRANKLIN_CTRL FAIL errors=%0d", errors);
      $fatal(1);
    end
  end

  initial begin
    cycles = 0;
    forever begin
      @(posedge clk);
      cycles = cycles + 1;
      if (cycles > 100000) begin
        $error("watchdog");
        $fatal(1);
      end
    end
  end

endmodule
