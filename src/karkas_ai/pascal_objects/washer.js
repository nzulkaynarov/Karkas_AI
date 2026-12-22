export const params = { width: size(0.6, 0.45, 0.7, 'Ширина'), depth: size(0.6, 0.4, 0.7, 'Глубина'), height: size(0.85, 0.8, 0.9, 'Высота') }
export const mount = 'floor'
export default function build({ params: { width: w, depth: d, height: h } }) {
  const g = new THREE.Group(), b = part(g, 'body'), o = part(g, 'door')
  box(b, 'white', w, h, d - 0.03, 0, 0, -0.015, 0.01); box(b, 'dark', w * 0.3, 0.05, 0.004, w * 0.25, h - 0.1, d / 2 - 0.029)
  const r = cyl(o, 'metal', w * 0.3, 0.03, 0, 0, 0); r.rotation.x = Math.PI / 2; r.position.set(0, h * 0.45, d / 2 - 0.015)
  const i = cyl(o, 'dark', w * 0.23, 0.032, 0, 0, 0); i.rotation.x = Math.PI / 2; i.position.set(0, h * 0.45, d / 2 - 0.016)
  return g
}
