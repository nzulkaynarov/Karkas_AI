export const params = { length: size(2, 0.5, 8, 'Длина') }
export const mount = 'ceiling'
export default function build({ params: { length: L } }) {
  const g = new THREE.Group(), p = part(g, 'lamp'), n = Math.max(1, Math.round(L / 0.5)); p.userData.type = 'light'
  box(p, 'dark', L, 0.03, 0.03, 0, -0.03, 0)
  const glow = new THREE.MeshStandardMaterial({ name: 'slot_diffuser', color: '#ffffff', emissive: '#fff2dc', emissiveIntensity: 1.2 })
  for (let i = 0; i < n; i++) {
    const x = (i + 0.5) * L / n - L / 2, lens = new THREE.Mesh(new THREE.CylinderGeometry(0.018, 0.018, 0.003, 24), glow)
    cyl(p, 'dark', 0.022, 0.07, x, -0.1, 0); lens.position.set(x, -0.1015, 0); p.add(lens)
  }
  return g
}
