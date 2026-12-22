export const params = { width: size(0.6, 0.4, 1.4, 'Ширина'), depth: size(0.46, 0.35, 0.6, 'Глубина'), height: size(0.85, 0.75, 0.95, 'Высота') }
export const mount = 'floor'
export default function build({ params: { width: w, depth: d, height: h } }) {
  const g = new THREE.Group(), c = part(g, 'cabinet'), b = part(g, 'basin')
  box(c, 'wood', w - 0.02, h - 0.27, d - 0.03, 0, 0.12, -0.015)
  box(b, 'white', w, 0.15, d, 0, h - 0.15, 0, 0.015)
  box(b, 'stone', w * 0.7, 0.006, d * 0.55, 0, h - 0.004, 0.03)
  cyl(b, 'metal', 0.015, 0.14, 0, h, -d / 2 + 0.06); box(b, 'metal', 0.025, 0.02, 0.13, 0, h + 0.12, -d / 2 + 0.12)
  return g
}
