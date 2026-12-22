export const params = { width: size(0.6, 0.5, 0.9, 'Ширина'), depth: size(0.6, 0.5, 0.65, 'Глубина'), height: size(0.9, 0.85, 0.95, 'Высота') }
export const mount = 'floor'
export default function build({ params: { width: w, depth: d, height: h } }) {
  const g = new THREE.Group(), b = part(g, 'oven'), t = part(g, 'hob')
  box(b, 'white', w, h - 0.02, d - 0.03, 0, 0, -0.015); box(b, 'dark', w * 0.84, h * 0.42, 0.01, 0, h * 0.24, d / 2 - 0.028); box(b, 'metal', w * 0.8, 0.02, 0.025, 0, h * 0.7, d / 2 - 0.013)
  box(t, 'dark', w, 0.02, d, 0, h - 0.02, 0)
  for (const x of [-1, 1]) for (const z of [-1, 1]) cyl(t, 'metal', 0.075, 0.006, x * w * 0.23, h, z * d * 0.22)
  return g
}
