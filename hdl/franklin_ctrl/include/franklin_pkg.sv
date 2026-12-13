// Franklin control HDL package — types and constants shared across RTL/SVA/TB.
//
// Models the *in-scope* Control surface (task-loop block-move + joint drive).
// Whole-body control, gait, and hardware perception remain out of scope.
// Fidelity: estimated reference model for verification — not silicon-validated.

`ifndef FRANKLIN_PKG_SV
`define FRANKLIN_PKG_SV

package franklin_pkg;

  // Fixed-point: positions in micrometres (1e-6 m). Velocities in um/s.
  // Keeps SI boundary explicit without inventing calibrated plant numbers.
  typedef logic signed [31:0] pos_um_t;
  typedef logic signed [31:0] vel_ums_t;
  typedef logic signed [31:0] torque_mnm_t;  // millinewton-metres

  localparam int unsigned MAX_JOINTS = 8;
  localparam int unsigned MAX_OPS    = 16;

  // Task-loop phases mirror AgentSession: observe → (plan) → execute → judge.
  typedef enum logic [2:0] {
    ST_IDLE      = 3'd0,
    ST_OBSERVE   = 3'd1,
    ST_VALIDATE  = 3'd2,
    ST_EXECUTE   = 3'd3,
    ST_JUDGE     = 3'd4,
    ST_DONE      = 3'd5,
    ST_FAULT     = 3'd6
  } task_state_e;

  typedef enum logic [2:0] {
    OP_NOP         = 3'd0,
    OP_MOVE_TCP    = 3'd1,
    OP_SET_GRIPPER = 3'd2,
    OP_GRASP_BLOCK = 3'd3,
    OP_PLACE_BLOCK = 3'd4
  } op_kind_e;

  typedef enum logic [3:0] {
    FAIL_NONE              = 4'd0,
    FAIL_PREFLIGHT         = 4'd1,
    FAIL_UNREACHABLE       = 4'd2,
    FAIL_PRECONDITION      = 4'd3,
    FAIL_ACTUATION         = 4'd4,
    FAIL_OBJECTIVE         = 4'd5,
    FAIL_ESTOP             = 4'd6,
    FAIL_TORQUE_LIMIT      = 4'd7,
    FAIL_COLLISION_STOP    = 4'd8,
    FAIL_UNAUTHORIZED      = 4'd9
  } fail_code_e;

  typedef struct packed {
    op_kind_e        kind;
    pos_um_t         x_um;
    pos_um_t         y_um;
    pos_um_t         z_um;
    logic            expect_force_closure;
  } operation_t;

  typedef struct packed {
    pos_um_t  block_x_um;
    pos_um_t  block_y_um;
    pos_um_t  block_z_um;
    vel_ums_t block_vx_ums;
    vel_ums_t block_vy_ums;
    vel_ums_t block_vz_ums;
    logic     gripper_holding;
    logic     valid;
  } observation_t;

  typedef struct packed {
    pos_um_t x_min_um;
    pos_um_t x_max_um;
    pos_um_t y_min_um;
    pos_um_t y_max_um;
    pos_um_t z_min_um;
    pos_um_t z_max_um;
  } aabb_um_t;

  typedef struct packed {
    logic     commanded;
    pos_um_t  target_um;
    pos_um_t  measured_um;
    pos_um_t  limit_lo_um;
    pos_um_t  limit_hi_um;
    logic     tracked;
    logic     settled;
    logic     commit;
  } joint_status_t;

  function automatic logic inside_aabb(
      input pos_um_t x, y, z,
      input aabb_um_t box
  );
    return (x >= box.x_min_um) && (x <= box.x_max_um)
        && (y >= box.y_min_um) && (y <= box.y_max_um)
        && (z >= box.z_min_um) && (z <= box.z_max_um);
  endfunction

  function automatic logic at_rest(
      input vel_ums_t vx, vy, vz,
      input vel_ums_t lim_ums
  );
    logic signed [31:0] ax, ay, az;
    ax = (vx < 0) ? -vx : vx;
    ay = (vy < 0) ? -vy : vy;
    az = (vz < 0) ? -vz : vz;
    return (ax <= lim_ums) && (ay <= lim_ums) && (az <= lim_ums);
  endfunction

  // Default block-move container interior (matches typical BlockMoveScene scale).
  // Labeled estimated — scene JSON is the source of truth at system boundary.
  // Split scalars for Icarus compatibility (no packed-struct localparam patterns).
  localparam pos_um_t DEFAULT_CONTAINER_X_MIN_UM =  150_000;
  localparam pos_um_t DEFAULT_CONTAINER_X_MAX_UM =  350_000;
  localparam pos_um_t DEFAULT_CONTAINER_Y_MIN_UM = -100_000;
  localparam pos_um_t DEFAULT_CONTAINER_Y_MAX_UM =  100_000;
  localparam pos_um_t DEFAULT_CONTAINER_Z_MIN_UM =    5_000;
  localparam pos_um_t DEFAULT_CONTAINER_Z_MAX_UM =   80_000;

  function automatic aabb_um_t default_container_um();
    aabb_um_t box;
    box.x_min_um = DEFAULT_CONTAINER_X_MIN_UM;
    box.x_max_um = DEFAULT_CONTAINER_X_MAX_UM;
    box.y_min_um = DEFAULT_CONTAINER_Y_MIN_UM;
    box.y_max_um = DEFAULT_CONTAINER_Y_MAX_UM;
    box.z_min_um = DEFAULT_CONTAINER_Z_MIN_UM;
    box.z_max_um = DEFAULT_CONTAINER_Z_MAX_UM;
    return box;
  endfunction

  localparam vel_ums_t DEFAULT_REST_LIM_UMS = 10_000; // 0.01 m/s

endpackage

`endif
