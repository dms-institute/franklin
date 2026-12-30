// Where each piece of the arm is for a set of joint angles.
import { chain } from './engine.js';

const spin = (axis, a, at) => { const c = Math.cos(a), s = Math.sin(a); return axis === 'z' ? [[c, -s, 0, at[0]], [s, c, 0, at[1]], [0, 0, 1, at[2]]] : [[c, 0, s, at[0]], [0, 1, 0, at[1]], [-s, 0, c, at[2]]]; };
/** angles: one per joint, in radians; open: how far each finger is from the middle, m. */
export function robotPose(room, angles, open = 0.03) {
  let P = [[1, 0, 0, room.robot_at[0]], [0, 1, 0, room.robot_at[1]], [0, 0, 1, room.robot_at[2]]]; const out = {};
  room.joints.forEach((j, i) => { P = chain(P, spin(j.axis, angles[i], j.at)); out['robot ' + j.name] = P; });
  for (const [n, s] of [['left', 1], ['right', -1]]) out['robot ' + n] = chain(P, [[1, 0, 0, 0], [0, 1, 0, s * open], [0, 0, 1, 0]]);
  return out;
}
export const REST = [0.0, 0.10, 2.30, 0.0, Math.PI / 2 - 2.40, 0.0];
