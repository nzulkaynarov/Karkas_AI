import { SUBTRACTION, Brush, Evaluator } from 'three-bvh-csg'
export const params = { width: size(1.7, 1.4, 1.9, 'Длина'), depth: size(0.7, 0.65, 0.9, 'Ширина'), height: size(0.58, 0.5, 0.65, 'Высота') }
export const mount = 'floor'
export default function build({ params: { width: w, depth: d, height: h } }) {
  const g = new THREE.Group(), b = part(g, 'bath')
  const a = new Brush(new THREE.BoxGeometry(w, h, d)); a.updateMatrixWorld()
  const c = new Brush(new RoundedBoxGeometry(w - 0.14, h, d - 0.14, 4, 0.12)); c.position.y = 0.13; c.updateMatrixWorld()
  const ev = new Evaluator(); ev.useGroups = false
  const m = new THREE.Mesh(ev.evaluate(a, c, SUBTRACTION).geometry, mat('white')); m.position.y = h / 2; b.add(m)
  cyl(b, 'metal', 0.02, 0.12, -w / 2 + 0.05, h, 0); box(b, 'metal', 0.16, 0.02, 0.03, -w / 2 + 0.12, h + 0.1, 0)
  return g
}
