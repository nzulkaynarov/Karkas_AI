export const params = { width: size(0.12, 0.06, 0.4, 'Ширина'), height: size(0.2, 0.08, 0.5, 'Высота') }
export const mount = 'wall-side'
export default function build({ params: { width: w, height: h } }) {
  const g = new THREE.Group(), p = part(g, 'lamp'); p.userData.type = 'light'
  box(p, 'dark', w * 0.6, h * 0.5, 0.02, 0, h * 0.25, 0.01, 0.003)
  const shade = new THREE.Mesh(new THREE.BoxGeometry(w, h, 0.07), new THREE.MeshStandardMaterial({ name: 'slot_diffuser', color: '#ffffff', emissive: '#fff2dc', emissiveIntensity: 1.0 }))
  shade.position.set(0, h / 2, 0.055); p.add(shade); return g
}
