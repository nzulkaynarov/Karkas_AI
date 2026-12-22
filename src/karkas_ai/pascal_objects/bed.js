export const params = { width: size(1.8, 0.8, 2, 'Ширина'), depth: size(2.05, 1.7, 2.2, 'Длина'), height: size(1, 0.6, 1.3, 'Высота изголовья') }
export const mount = 'floor'
export default function build({ params: { width: w, depth: d, height: h } }) {
  const g = new THREE.Group(), f = part(g, 'frame'), m = part(g, 'mattress'), p = part(g, 'pillows')
  box(f, 'wood', w, 0.3, d, 0, 0, 0); box(f, 'wood', w, h, 0.05, 0, 0, -d / 2 + 0.025)
  box(m, 'linen', w - 0.04, 0.2, d - 0.08, 0, 0.3, 0.03, 0.04); box(m, 'accent', w - 0.02, 0.05, d * 0.6, 0, 0.47, d * 0.18, 0.02)
  const n = w > 1.3 ? 2 : 1, k = Math.min(0.7, w / n - 0.12)
  for (let i = 0; i < n; i++) box(p, 'white', k, 0.12, 0.42, (i - (n - 1) / 2) * (w / n), 0.48, -d / 2 + 0.32, 0.05)
  return g
}
