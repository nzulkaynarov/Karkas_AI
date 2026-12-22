export const params = { width: size(1, 0.35, 2.2, 'Ширина'), depth: size(0.45, 0.25, 0.6, 'Глубина'), height: size(0.8, 0.35, 1.3, 'Высота'), rows: { default: 3, min: 1, max: 6, step: 1, label: 'Ящиков по высоте' }, cols: { default: 2, min: 1, max: 4, step: 1, label: 'Ящиков по ширине' } }
export const mount = 'floor'
export default function build({ params: { width: w, depth: d, height: h, rows, cols } }) {
  const g = new THREE.Group(), b = part(g, 'body'), r = part(g, 'drawers'), hh = (h - 0.12) / rows, ww = w / cols
  box(b, 'wood', w, h - 0.06, d - 0.03, 0, 0.06, -0.015)
  for (let i = 0; i < rows; i++) for (let j = 0; j < cols; j++) { const x = -w / 2 + ww * (j + 0.5), y = 0.08 + hh * i; box(r, 'wood', ww - 0.012, hh - 0.01, 0.02, x, y, d / 2 - 0.022); box(r, 'metal', Math.min(0.14, ww * 0.4), 0.012, 0.02, x, y + hh * 0.6, d / 2 - 0.01) }
  return g
}
