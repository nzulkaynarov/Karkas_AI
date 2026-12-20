import { describe, expect, it } from "vitest";

import { lookAtQuaternion, photoCamera } from "./photo";

const round = (q: number[]) => q.map((v) => Math.round(v * 1e6) / 1e6 + 0);

describe("photoCamera", () => {
  it("keeps the rotation of a walk shot", () => {
    const cam = photoCamera({ position: [1, 1.6, -2], quaternion: [0, 0.5, 0, 0.866], fov: 60, target: null });
    expect(cam).toEqual({
      position: [1, 1.6, -2],
      quaternion: [0, 0.5, 0, 0.866],
      fov: 60,
      resolution: { w: 1920, h: 1080 },
    });
  });

  it("turns an orbit shot's target into the camera rotation", () => {
    // Looking down -Z (the three.js default) is no rotation.
    expect(round(lookAtQuaternion([0, 0, 0], [0, 0, -5]))).toEqual([0, 0, 0, 1]);
    // Looking along +X: a quarter turn to the right, about Y.
    expect(round(lookAtQuaternion([0, 0, 0], [3, 0, 0]))).toEqual([0, -0.707107, 0, 0.707107]);
    // From above, looking down at the plan: a quarter turn about X.
    expect(round(lookAtQuaternion([0, 10, 0.001], [0, 0, 0])).map((v) => Math.round(v * 1000) / 1000)).toEqual([
      -0.707, 0, 0, 0.707,
    ]);
    expect(photoCamera({ position: [0, 0, 0], target: [3, 0, 0], resolution: { w: 1080, h: 1920 } })).toMatchObject({
      fov: 50,
      resolution: { w: 1080, h: 1920 },
    });
  });
});
