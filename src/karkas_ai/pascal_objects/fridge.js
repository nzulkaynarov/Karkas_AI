export const params = { width: size(0.6, 0.5, 0.95, 'Ширина'), depth: size(0.65, 0.55, 0.8, 'Глубина'), height: size(1.9, 1.4, 2.1, 'Высота') }
export const mount = 'floor'
export default function build({ params: { width: w, depth: d, height: h } }) {
  const g = new THREE.Group(), u = part(g, 'fridge'), f = part(g, 'freezer'), s = h * 0.36
  box(g, 'white', w, h, d - 0.07, 0, 0, -0.035)
  box(f, 'white', w, s - 0.005, 0.05, 0, 0.02, d / 2 - 0.045, 0.008); box(u, 'white', w, h - s - 0.02, 0.05, 0, s + 0.02, d / 2 - 0.045, 0.008)
  box(f, 'metal', 0.02, 0.35, 0.02, -w / 2 + 0.05, s - 0.4, d / 2 - 0.01); box(u, 'metal', 0.02, 0.45, 0.02, -w / 2 + 0.05, s + 0.08, d / 2 - 0.01)
  return g
}
