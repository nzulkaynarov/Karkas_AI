export const params = { width: size(2.5, 1.2, 5, 'Длина'), depth: size(0.6, 0.55, 0.7, 'Глубина'), height: size(0.9, 0.85, 0.95, 'Высота столешницы'), sink: { default: 0.6, min: 0, max: 0.85, step: 0.01, label: 'Место мойки, доля длины; 0 — без мойки' }, upper: { default: 1, min: 0, max: 1, step: 1, label: 'Верхние шкафы' } }
export const mount = 'floor'
export default function build({ params: { width: w, depth: d, height: h, sink, upper } }) {
  const g = new THREE.Group(), l = part(g, 'base'), u = part(g, 'upper'), t = part(g, 'top'), s = part(g, 'sink')
  const n = Math.max(2, Math.round(w / 0.6)), m = w / n, x0 = -w / 2, sx = x0 + w * sink
  box(l, 'dark', w, 0.1, d - 0.08, 0, 0, -0.04); box(t, 'stone', w, 0.04, d, 0, h - 0.04, 0)
  for (let i = 0; i < n; i++) { const x = x0 + m * (i + 0.5); box(l, 'white', m - 0.004, h - 0.14, d - 0.03, x, 0.1, -0.015); box(l, 'metal', m * 0.5, 0.012, 0.02, x, h - 0.12, d / 2 - 0.012); if (upper) box(u, 'white', m - 0.004, 0.7, 0.33, x, 1.45, -d / 2 + 0.165) }
  if (sink <= 0) return g
  box(s, 'metal', 0.5, 0.004, 0.4, sx, h, 0.02); box(s, 'dark', 0.42, 0.003, 0.32, sx, h + 0.003, 0.02); cyl(s, 'metal', 0.014, 0.28, sx, h, -d / 2 + 0.07); box(s, 'metal', 0.022, 0.022, 0.18, sx, h + 0.26, -d / 2 + 0.15)
  return g
}
