// Task-loop host interface: observe / validate / execute / judge handshake.

interface task_loop_if (
    input logic clk,
    input logic rst_n
);
  import franklin_pkg::*;

  logic         start;
  logic         observe_req;
  logic         observe_ack;
  observation_t observation;

  logic         plan_valid;
  logic [3:0]   plan_len;
  operation_t   plan [MAX_OPS];

  logic         busy;
  logic         done;
  logic         passed;
  fail_code_e   fail_code;
  task_state_e  state;

  // Safety straps — agent layer must not clear these (AGENTS.md invariant).
  logic estop;
  logic torque_limit_hit;
  logic collision_stop;
  logic authorized;

  modport ctrl (
    input  clk, rst_n, start, observe_ack, observation,
           plan_valid, plan_len, plan,
           estop, torque_limit_hit, collision_stop, authorized,
    output observe_req, busy, done, passed, fail_code, state
  );

  modport tb (
    input  clk, rst_n, observe_req, busy, done, passed, fail_code, state,
    output start, observe_ack, observation, plan_valid, plan_len, plan,
           estop, torque_limit_hit, collision_stop, authorized
  );

endinterface
