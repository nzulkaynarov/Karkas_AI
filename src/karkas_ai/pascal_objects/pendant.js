export const params = { diameter: size(0.4, 0.15, 0.9, 'Диаметр плафона'), drop: size(1.05, 0.2, 2, 'Низ плафона от потолка') }
export const mount = 'ceiling'
export default function build({ params: { diameter: d, drop } }) {
  const g = new THREE.Group(), p = part(g, 'lamp'), s = 0.22; p.userData.type = 'light'
  cyl(p, 'white', 0.05, 0.02, 0, -0.02, 0); cyl(p, 'dark', 0.003, drop - s - 0.02, 0, -(drop - s), 0)
  cyl(part(g, 'shade'), 'dark', d / 2, s, 0, -drop, 0, 0.05)
  const lens = new THREE.Mesh(new THREE.CylinderGeometry(d / 2 - 0.02, d / 2 - 0.02, 0.003, 32), new THREE.MeshStandardMaterial({ name: 'slot_diffuser', color: '#ffffff', emissive: '#fff2dc', emissiveIntensity: 1.2 }))
  lens.position.y = -drop - 0.0015; p.add(lens); return g
}
