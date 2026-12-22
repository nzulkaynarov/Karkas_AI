export const params = { width: size(0.9, 0.7, 1.6, 'Ширина'), depth: size(0.9, 0.7, 1.2, 'Глубина'), height: size(2.05, 1.9, 2.2, 'Высота') }
export const mount = 'floor'
export default function build({ params: { width: w, depth: d, height: h } }) {
  const g = new THREE.Group(), t = part(g, 'tray'), s = part(g, 'screen'), m = part(g, 'mixer')
  box(t, 'white', w, 0.05, d, 0, 0, 0, 0.01); cyl(t, 'metal', 0.05, 0.004, 0, 0.05, 0)
  box(s, 'glass', w, h - 0.05, 0.008, 0, 0.05, d / 2 - 0.004); box(s, 'glass', 0.008, h - 0.05, d, w / 2 - 0.004, 0.05, 0)
  cyl(s, 'metal', 0.012, h - 0.05, w / 2 - 0.012, 0.05, d / 2 - 0.012)
  cyl(m, 'metal', 0.01, 1.05, -w / 2 + 0.2, 1.0, -d / 2 + 0.03); box(m, 'metal', 0.02, 0.02, 0.3, -w / 2 + 0.2, 2.02, -d / 2 + 0.17); cyl(m, 'metal', 0.1, 0.015, -w / 2 + 0.2, 1.99, -d / 2 + 0.3)
  box(m, 'metal', 0.22, 0.05, 0.05, -w / 2 + 0.2, 1.0, -d / 2 + 0.035)
  return g
}
