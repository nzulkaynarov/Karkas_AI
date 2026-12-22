export const params = { width: size(0.081, 0.06, 0.16, 'Ширина') }
export const mount = 'wall-side'
export default function build({ params: { width: w } }) {
  const g = new THREE.Group(); box(part(g, 'plate'), 'accent', w, w, 0.01, 0, 0, 0.005, 0.003)
  const c = cyl(part(g, 'cable'), 'dark', 0.006, 0.05, 0, 0, 0); c.rotation.x = Math.PI / 2; c.position.set(0, w / 2, 0.03); return g
}
