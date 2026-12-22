export const params = { width: size(0.38, 0.25, 0.8, 'Ширина'), height: size(0.6, 0.3, 1.2, 'Высота'), depth: size(0.12, 0.08, 0.2, 'Глубина') }
export const mount = 'wall-side'
export default function build({ params: { width: w, height: h, depth: d } }) {
  const g = new THREE.Group(); box(part(g, 'box'), 'stone', w, h, d, 0, 0, d / 2, 0.004); box(part(g, 'door'), 'white', w - 0.03, h - 0.03, 0.008, 0, 0.015, d + 0.004); box(g, 'dark', 0.015, 0.05, 0.01, w / 2 - 0.05, h / 2, d + 0.01); return g
}
