// Walk a validated plan one op at a time while exec_go is high.
// Emits op_fire pulses; host/plant returns op_done / op_fault.

module operation_sequencer (
    input  logic                     clk,
    input  logic                     rst_n,
    input  logic                     enable,      // from FSM exec_go
    input  logic                     abort,       // estop / straps
    input  logic [3:0]               plan_len,
    input  franklin_pkg::operation_t plan [0:franklin_pkg::MAX_OPS-1],
    input  logic                     op_done,
    input  logic                     op_fault,
    output logic                     busy,
    output logic                     seq_done,
    output logic                     seq_fault,
    output logic [3:0]               op_index,
    output franklin_pkg::operation_t op_current,
    output logic                     op_fire
);
  import franklin_pkg::*;

  typedef enum logic [1:0] {
    S_IDLE  = 2'd0,
    S_FIRE  = 2'd1,
    S_WAIT  = 2'd2,
    S_DONE  = 2'd3
  } seq_e;

  seq_e state_q, state_d;
  logic [3:0] idx_q, idx_d;
  logic fault_q, fault_d;
  logic done_q, done_d;

  assign busy       = (state_q == S_FIRE) || (state_q == S_WAIT);
  assign seq_done   = done_q;
  assign seq_fault  = fault_q;
  assign op_index   = idx_q;
  assign op_current = plan[idx_q];
  assign op_fire    = (state_q == S_FIRE);

  always_comb begin
    state_d = state_q;
    idx_d   = idx_q;
    fault_d = fault_q;
    done_d  = done_q;

    case (state_q)
      S_IDLE: begin
        done_d  = 1'b0;
        fault_d = 1'b0;
        if (enable && plan_len != 0) begin
          idx_d   = 4'd0;
          state_d = S_FIRE;
        end
      end
      S_FIRE: begin
        if (abort) begin
          state_d = S_DONE;
          fault_d = 1'b1;
        end else begin
          state_d = S_WAIT;
        end
      end
      S_WAIT: begin
        if (abort || op_fault) begin
          state_d = S_DONE;
          fault_d = 1'b1;
        end else if (op_done) begin
          if (idx_q + 4'd1 >= plan_len) begin
            state_d = S_DONE;
            done_d  = 1'b1;
          end else begin
            idx_d   = idx_q + 4'd1;
            state_d = S_FIRE;
          end
        end
      end
      S_DONE: begin
        if (!enable) state_d = S_IDLE;
      end
      default: state_d = S_IDLE;
    endcase
  end

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      state_q <= S_IDLE;
      idx_q   <= '0;
      fault_q <= 1'b0;
      done_q  <= 1'b0;
    end else begin
      state_q <= state_d;
      idx_q   <= idx_d;
      fault_q <= fault_d;
      done_q  <= done_d;
    end
  end

endmodule
