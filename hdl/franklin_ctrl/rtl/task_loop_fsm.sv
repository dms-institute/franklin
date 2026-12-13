// Task-loop FSM: observe → validate → execute → judge.
// Saying "done" does not make it done — judge consumes observation only.
// plan_ok / objective_pass are combinational inputs (same-cycle safe).
// Explicit ports (no SV interfaces) so Icarus -g2012 can compile.

module task_loop_fsm (
    input  logic                         clk,
    input  logic                         rst_n,
    input  logic                         start,
    input  logic                         observe_ack,
    input  franklin_pkg::observation_t   observation,
    input  logic                         plan_valid,
    input  logic [3:0]                   plan_len,
    input  logic                         estop,
    input  logic                         torque_limit_hit,
    input  logic                         collision_stop,
    input  logic                         authorized,
    input  logic                         objective_pass,
    input  logic                         plan_ok,
    input  franklin_pkg::fail_code_e     plan_fail_code,
    input  logic                         exec_done,
    input  logic                         exec_fault,
    output logic                         observe_req,
    output logic                         busy,
    output logic                         done,
    output logic                         passed,
    output franklin_pkg::fail_code_e     fail_code,
    output franklin_pkg::task_state_e    state,
    output logic                         exec_go,
    output logic                         judge_go
);
  import franklin_pkg::*;

  task_state_e state_q, state_d;
  fail_code_e  fail_q, fail_d;
  logic        passed_q, passed_d;

  assign state       = state_q;
  assign fail_code   = fail_q;
  assign passed      = passed_q;
  assign busy        = (state_q != ST_IDLE) && (state_q != ST_DONE) && (state_q != ST_FAULT);
  assign done        = (state_q == ST_DONE) || (state_q == ST_FAULT);
  assign observe_req = (state_q == ST_OBSERVE);

  always_comb begin
    state_d   = state_q;
    fail_d    = fail_q;
    passed_d  = passed_q;
    exec_go   = 1'b0;
    judge_go  = 1'b0;

    case (state_q)
      ST_IDLE: begin
        if (start) begin
          if (!authorized) begin
            state_d = ST_FAULT;
            fail_d  = FAIL_UNAUTHORIZED;
          end else if (estop) begin
            state_d = ST_FAULT;
            fail_d  = FAIL_ESTOP;
          end else begin
            state_d  = ST_OBSERVE;
            fail_d   = FAIL_NONE;
            passed_d = 1'b0;
          end
        end
      end

      ST_OBSERVE: begin
        if (estop || collision_stop) begin
          state_d = ST_FAULT;
          fail_d  = estop ? FAIL_ESTOP : FAIL_COLLISION_STOP;
        end else if (observe_ack && observation.valid) begin
          state_d = ST_VALIDATE;
        end
      end

      ST_VALIDATE: begin
        if (!plan_valid || plan_len == 0) begin
          state_d = ST_FAULT;
          fail_d  = FAIL_PREFLIGHT;
        end else if (!plan_ok) begin
          state_d = ST_FAULT;
          fail_d  = fail_code_e'(plan_fail_code);
        end else begin
          state_d = ST_EXECUTE;
        end
      end

      ST_EXECUTE: begin
        exec_go = 1'b1;
        if (estop) begin
          state_d = ST_FAULT;
          fail_d  = FAIL_ESTOP;
        end else if (torque_limit_hit) begin
          state_d = ST_FAULT;
          fail_d  = FAIL_TORQUE_LIMIT;
        end else if (collision_stop) begin
          state_d = ST_FAULT;
          fail_d  = FAIL_COLLISION_STOP;
        end else if (exec_fault) begin
          state_d = ST_FAULT;
          fail_d  = FAIL_ACTUATION;
        end else if (exec_done) begin
          state_d = ST_JUDGE;
        end
      end

      ST_JUDGE: begin
        judge_go = 1'b1;
        if (objective_pass) begin
          state_d  = ST_DONE;
          passed_d = 1'b1;
          fail_d   = FAIL_NONE;
        end else begin
          state_d  = ST_FAULT;
          passed_d = 1'b0;
          fail_d   = FAIL_OBJECTIVE;
        end
      end

      ST_DONE, ST_FAULT: begin
        state_d = state_q;
      end

      default: state_d = ST_IDLE;
    endcase
  end

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      state_q  <= ST_IDLE;
      fail_q   <= FAIL_NONE;
      passed_q <= 1'b0;
    end else begin
      state_q  <= state_d;
      fail_q   <= fail_d;
      passed_q <= passed_d;
    end
  end

endmodule
