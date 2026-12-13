// Scoreboard: compare expected vs measured pass/fail at episode end.

module objective_scoreboard (
    input  logic                       clk,
    input  logic                       rst_n,
    input  logic                       clear,
    input  logic                       sample,
    input  logic                       expected_pass,
    input  logic                       actual_pass,
    input  franklin_pkg::fail_code_e   expected_fail,
    input  franklin_pkg::fail_code_e   actual_fail,
    output logic                       match,
    output logic                       checked,
    output logic [31:0]                mismatch_count
);
  import franklin_pkg::*;

  logic match_q;
  logic checked_q;
  logic [31:0] mismatches_q;

  assign match = match_q;
  assign checked = checked_q;
  assign mismatch_count = mismatches_q;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      match_q <= 1'b1;
      checked_q <= 1'b0;
      mismatches_q <= 32'd0;
    end else if (clear) begin
      match_q <= 1'b1;
      checked_q <= 1'b0;
      mismatches_q <= 32'd0;
    end else if (sample) begin
      checked_q <= 1'b1;
      if ((expected_pass != actual_pass) ||
          (!expected_pass && expected_fail != actual_fail && expected_fail != FAIL_NONE)) begin
        match_q <= 1'b0;
        mismatches_q <= mismatches_q + 32'd1;
      end
    end
  end

endmodule
