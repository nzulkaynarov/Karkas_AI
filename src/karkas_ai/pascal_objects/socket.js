export const params = { gangs: { default: 1, min: 1, max: 5, step: 1, label: 'Мест' }, wet: { default: 0, min: 0, max: 1, step: 1, label: 'Влагозащищённая (1 — да)' } }
export const mount = 'wall-side'
export default function build({ params: { gangs, wet } }) {
  const g = new THREE.Group(), n = Math.round(gangs), w = 0.071 * n + 0.01, d = wet ? 0.045 : 0.012
  box(part(g, 'frame'), 'white', w, 0.081, d, 0, 0, d / 2, 0.004)
  const s = part(g, 'sockets')
  for (let i = 0; i < n; i++) { const c = cyl(s, wet ? 'metal' : 'stone', 0.022, 0.004, 0, 0, 0); c.rotation.x = Math.PI / 2; c.position.set((i - (n - 1) / 2) * 0.071, 0.0405, d + 0.001) }
  return g
}
