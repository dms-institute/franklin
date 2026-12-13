// SVA: task-loop protocol properties (port-based bind target).

module task_loop_sva (
    input logic                       clk,
    input logic                       rst_n,
    input franklin_pkg::task_state_e  state,
    input franklin_pkg::fail_code_e   fail_code,
    input logic                       busy,
    input logic                       passed,
    input logic                       start,
    input logic                       authorized,
    input logic                       estop,
    input logic                       plan_valid,
    input logic                       exec_go,
    input logic                       judge_go
);
  import franklin_pkg::*;

  property p_no_exec_before_observe;
    @(posedge clk) disable iff (!rst_n)
      (state == ST_EXECUTE) |-> $past(state == ST_VALIDATE || state == ST_EXECUTE);
  endproperty
  a_no_exec_before_observe: assert property (p_no_exec_before_observe);

  property p_bad_plan_faults;
    @(posedge clk) disable iff (!rst_n)
      (state == ST_VALIDATE && !plan_valid) |=> (state == ST_FAULT);
  endproperty
  a_bad_plan_faults: assert property (p_bad_plan_faults)
    else $error("bad_plan_faults: state=%0d plan_valid=%0b -> next state=%0d",
                $past(state), $past(plan_valid), state);

  property p_estop_faults;
    @(posedge clk) disable iff (!rst_n)
      (estop && busy) |=> (state == ST_FAULT || fail_code == FAIL_ESTOP);
  endproperty
  a_estop_faults: assert property (p_estop_faults);

  property p_no_pass_while_exec;
    @(posedge clk) disable iff (!rst_n)
      (state == ST_EXECUTE) |-> !passed;
  endproperty
  a_no_pass_while_exec: assert property (p_no_pass_while_exec);

  property p_unauthorized;
    @(posedge clk) disable iff (!rst_n)
      (start && !authorized && state == ST_IDLE) |=> (fail_code == FAIL_UNAUTHORIZED);
  endproperty
  a_unauthorized: assert property (p_unauthorized);

endmodule
