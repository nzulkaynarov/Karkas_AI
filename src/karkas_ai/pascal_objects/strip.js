export const params = { length: size(2, 0.2, 12, 'Длина') }
export const mount = 'ceiling'
export default function build({ params: { length: L } }) {
  const g = new THREE.Group(), p = part(g, 'lamp'); p.userData.type = 'light'
  box(p, 'white', L, 0.012, 0.02, 0, -0.012, 0)
  const glow = new THREE.Mesh(new THREE.BoxGeometry(L, 0.004, 0.012), new THREE.MeshStandardMaterial({ name: 'slot_diffuser', color: '#ffffff', emissive: '#fff2dc', emissiveIntensity: 1.0 }))
  glow.position.y = -0.014; p.add(glow); return g
}
