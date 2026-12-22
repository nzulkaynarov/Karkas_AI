export const params = { keys: { default: 1, min: 1, max: 3, step: 1, label: 'Клавиш' } }
export const mount = 'wall-side'
export default function build({ params: { keys } }) {
  const g = new THREE.Group(), n = Math.round(keys), m = 0.062 / n
  box(part(g, 'frame'), 'stone', 0.081, 0.081, 0.009, 0, 0, 0.0045, 0.003)
  const k = part(g, 'keys')
  for (let i = 0; i < n; i++) box(k, 'white', m - 0.002, 0.062, 0.006, (i - (n - 1) / 2) * m, 0.0095, 0.011)
  return g
}
