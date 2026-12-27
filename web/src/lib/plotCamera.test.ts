import { describe, expect, it } from "vitest";

import { cameraFor } from "@/lib/plotCamera";

const box = (name: string, ...b: number[]) => ({ name, box: b });
const turnOf = (orbit: string) => Number(orbit.split("deg")[0]);

describe("the camera of «3D»", () => {
  const podium = box("Подиум", 0, 0, 0, 8000, 3000, 500);

  it("looks at the middle of the building, east, up and south in metres", () => {
    const camera = cameraFor(podium, [], 1.6);
    expect(camera.target).toBe("4.00m 0.25m -1.50m");
    expect(Math.abs(turnOf(camera.orbit) - 25)).toBeLessThanOrEqual(15); // from the south, as the whole plot
  });

  it("goes round a tall neighbour that stands in the way", () => {
    const house = [-2000, -12000, 0, 10000, -1000, 6000]; // right to the south
    const plot = [-9000, -20000, 100, 20000, 2950, 4000]; // it stands on this: hides nothing
    const camera = cameraFor(podium, [house, plot], 1.6);
    expect(Math.abs(turnOf(camera.orbit))).toBeGreaterThan(60);
  });

  it("steps back on a narrow screen", () => {
    const far = (aspect: number) => Number(cameraFor(podium, [], aspect).orbit.split(" ")[2].replace("m", ""));
    expect(far(0.6)).toBeGreaterThan(far(1.6) * 1.3);
  });
});
