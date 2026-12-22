export const params = { width: size(1.6, 0.5, 2.6, 'Длина'), depth: size(0.9, 0.4, 1.2, 'Ширина'), height: size(0.75, 0.35, 0.78, 'Высота') }
export const mount = 'floor'
export default function build({ params: { width: w, depth: d, height: h } }) {
  const g = new THREE.Group(), t = part(g, 'top'), l = part(g, 'legs')
  box(t, 'wood', w, 0.035, d, 0, h - 0.035, 0, 0.008)
  for (const x of [-1, 1]) for (const z of [-1, 1]) box(l, 'dark', 0.05, h - 0.035, 0.05, x * (w / 2 - 0.07), 0, z * (d / 2 - 0.07))
  return g
}
