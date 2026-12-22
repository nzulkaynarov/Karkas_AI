export const params = { width: size(2, 0.8, 4, 'Ширина'), depth: size(0.6, 0.35, 0.7, 'Глубина'), height: size(2.4, 1.8, 2.7, 'Высота') }
export const mount = 'floor'
export default function build({ params: { width: w, depth: d, height: h } }) {
  const g = new THREE.Group(), b = part(g, 'body'), o = part(g, 'doors'), n = Math.max(2, Math.round(w / 0.5)), m = w / n
  box(b, 'white', w, h, d - 0.04, 0, 0, -0.02)
  for (let i = 0; i < n; i++) { const x = -w / 2 + m * (i + 0.5); box(o, 'white', m - 0.005, h - 0.1, 0.02, x, 0.08, d / 2 - 0.03); box(o, 'metal', 0.012, 0.3, 0.02, x + (i % 2 ? -1 : 1) * (m / 2 - 0.05), h * 0.42, d / 2 - 0.01) }
  return g
}
