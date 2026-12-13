// Plan preflight (combinational): reject empty / unknown / out-of-workspace
// before any actuation. Combinational so ST_VALIDATE sees a fresh verdict.

module plan_validator (
    input  logic [3:0]                    plan_len,
    input  franklin_pkg::operation_t      plan [0:franklin_pkg::MAX_OPS-1],
    input  franklin_pkg::aabb_um_t        workspace_um,
    output logic                          plan_ok,
    output franklin_pkg::fail_code_e      fail_code
);
  import franklin_pkg::*;

  integer i;
  operation_t op;

  always_comb begin
    plan_ok   = 1'b1;
    fail_code = FAIL_NONE;
    op        = '0;
    if (plan_len == 4'd0 || int'(plan_len) > MAX_OPS) begin
      plan_ok   = 1'b0;
      fail_code = FAIL_PREFLIGHT;
    end else begin
      for (i = 0; i < MAX_OPS; i++) begin
        if (i < int'(plan_len)) begin
          op = plan[i];
          if (op.kind == OP_NOP) begin
            plan_ok   = 1'b0;
            fail_code = FAIL_PREFLIGHT;
          end else if ((op.kind == OP_MOVE_TCP || op.kind == OP_PLACE_BLOCK)
                       && !inside_aabb(op.x_um, op.y_um, op.z_um, workspace_um)) begin
            plan_ok   = 1'b0;
            fail_code = FAIL_UNREACHABLE;
          end
        end
      end
    end
  end

endmodule
