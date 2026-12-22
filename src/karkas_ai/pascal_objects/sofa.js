export const params = { width: size(2.3, 0.75, 3.2, 'Ширина'), depth: size(0.95, 0.75, 1.1, 'Глубина'), height: size(0.82, 0.7, 1, 'Высота') }
export const mount = 'floor'
export default function build({ params: { width: w, depth: d, height: h } }) {
  const g = new THREE.Group(), b = part(g, 'base'), c = part(g, 'cushions'), a = Math.min(0.2, w * 0.17), n = Math.max(1, Math.round((w - 2 * a) / 0.75)), m = (w - 2 * a) / n
  box(b, 'fabric', w, 0.26, d, 0, 0.06, 0, 0.03); box(b, 'fabric', w, h - 0.06, 0.2, 0, 0.06, -d / 2 + 0.1, 0.04)
  for (const s of [-1, 1]) box(b, 'fabric', a, 0.52, d, s * (w - a) / 2, 0.06, 0, 0.04)
  for (let i = 0; i < n; i++) { const x = -w / 2 + a + m * (i + 0.5); box(c, 'linen', m - 0.01, 0.15, d - 0.24, x, 0.31, 0.1, 0.04); box(c, 'linen', m - 0.02, 0.38, 0.16, x, 0.44, -d / 2 + 0.27, 0.05) }
  return g
}
