// Geometric objective judge — combinational checks + registered sample.
// Pass = inside container ∧ at rest ∧ gripper released.

module objective_judge (
    input  logic                       clk,
    input  logic                       rst_n,
    input  logic                       sample,   // capture on judge step
    input  franklin_pkg::observation_t obs,
    input  franklin_pkg::aabb_um_t     container_um,
    input  franklin_pkg::vel_ums_t     rest_lim_ums,
    output logic                       passed_comb,
    output logic                       passed,
    output logic                       check_inside,
    output logic                       check_rest,
    output logic                       check_released
);
  import franklin_pkg::*;

  logic inside_c, rest_c, released_c;

  always_comb begin
    inside_c   = obs.valid && inside_aabb(
        obs.block_x_um, obs.block_y_um, obs.block_z_um, container_um
    );
    rest_c     = obs.valid && at_rest(
        obs.block_vx_ums, obs.block_vy_ums, obs.block_vz_ums, rest_lim_ums
    );
    released_c = obs.valid && !obs.gripper_holding;
    passed_comb = inside_c && rest_c && released_c;
  end

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      passed         <= 1'b0;
      check_inside   <= 1'b0;
      check_rest     <= 1'b0;
      check_released <= 1'b0;
    end else if (sample) begin
      passed         <= passed_comb;
      check_inside   <= inside_c;
      check_rest     <= rest_c;
      check_released <= released_c;
    end
  end

endmodule
