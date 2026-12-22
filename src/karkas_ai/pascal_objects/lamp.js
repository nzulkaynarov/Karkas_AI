export const params = { diameter: size(0.09, 0.05, 0.8, 'Диаметр'), height: size(0.004, 0.002, 0.2, 'Высота корпуса'), glow: { default: 1, min: 0, max: 1, step: 1, label: 'Светит (1 — да)' } }
export const mount = 'ceiling'
export default function build({ params: { diameter: d, height: h, glow } }) {
  const g = new THREE.Group(), p = part(g, 'lamp'); p.userData.type = 'light'
  const body = cyl(p, 'white', d / 2, h, 0, -h, 0)
  if (!glow) return g
  const lens = new THREE.Mesh(new THREE.CylinderGeometry(d / 2 - 0.008, d / 2 - 0.008, 0.003, 32), new THREE.MeshStandardMaterial({ name: 'slot_diffuser', color: '#ffffff', emissive: '#fff2dc', emissiveIntensity: 1.2 }))
  lens.position.y = body.position.y - h / 2 - 0.0015; p.add(lens); return g
}
