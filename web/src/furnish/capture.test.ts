import { describe, expect, it } from "vitest";

import { cameraOfShot, lookDirection } from "./capture";

describe("capture", () => {
  it("looks down -Z without rotation", () => {
    const d = lookDirection([0, 0, 0, 1]);
    expect(d.map((v) => Math.round(v * 1e6) / 1e6)).toEqual([0, 0, -1]);
  });

  it("derives a target from the rotation when the shot has none", () => {
    // 90° about Y: -Z turns into -X
    const s = Math.SQRT1_2;
    const cam = cameraOfShot({ position: [1, 2, 3], quaternion: [0, s, 0, s], target: null }, 5);
    expect(cam.target.map((v) => Math.round(v * 1e6) / 1e6)).toEqual([-4, 2, 3]);
    expect(cam.projection).toBe("perspective");
  });

  it("keeps the target of an orbit shot", () => {
    expect(cameraOfShot({ position: [0, 5, 5], target: [0, 0, 0], fov: 40 }).target).toEqual([0, 0, 0]);
  });
});
