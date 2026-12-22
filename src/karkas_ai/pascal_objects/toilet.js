export const params = { width: size(0.37, 0.33, 0.45, 'Ширина'), depth: size(0.68, 0.5, 0.75, 'Глубина'), height: size(0.78, 0.7, 0.9, 'Высота') }
export const mount = 'floor'
export default function build({ params: { width: w, depth: d, height: h } }) {
  const g = new THREE.Group(), bowl = part(g, 'bowl'), tank = part(g, 'tank')
  box(tank, 'white', w, h - 0.4, 0.17, 0, 0.4, -d / 2 + 0.085, 0.02)
  box(bowl, 'white', w * 0.62, 0.36, d - 0.1, 0, 0, -0.05, 0.04)
  const seat = cyl(bowl, 'white', w / 2, 0.05, 0, 0.37, d / 2 - (d - 0.17) / 2); seat.scale.z = (d - 0.17) / w
  return g
}
