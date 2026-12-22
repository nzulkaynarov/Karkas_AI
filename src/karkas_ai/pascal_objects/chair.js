export const params = { width: size(0.45, 0.4, 0.6, 'Ширина'), depth: size(0.5, 0.42, 0.6, 'Глубина'), height: size(0.85, 0.75, 1, 'Высота') }
export const mount = 'floor'
export default function build({ params: { width: w, depth: d, height: h } }) {
  const g = new THREE.Group(), s = part(g, 'seat'), l = part(g, 'legs')
  box(s, 'fabric', w, 0.05, d - 0.03, 0, 0.42, 0.015, 0.015); box(s, 'wood', w - 0.04, 0.25, 0.025, 0, h - 0.25, -d / 2 + 0.02)
  for (const x of [-1, 1]) { box(l, 'wood', 0.035, 0.42, 0.035, x * (w / 2 - 0.03), 0, d / 2 - 0.03); box(l, 'wood', 0.035, h, 0.035, x * (w / 2 - 0.03), 0, -d / 2 + 0.0175) }
  return g
}
