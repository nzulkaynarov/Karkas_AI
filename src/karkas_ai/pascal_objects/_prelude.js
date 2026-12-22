import * as THREE from 'three'
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js'
const COLORS = { white: 0xf4f4f2, wood: 0xa9794f, dark: 0x3a3a3c, metal: 0xb9bcc0, fabric: 0x9a958c, linen: 0xe9e6df, stone: 0x8d8a85, accent: 0x4d6f8f }
const mats = {}
const mat = (n) => (mats[n] ??= Object.assign(new THREE.MeshStandardMaterial(n === 'glass' ? { color: 0xcfe3ea, transparent: true, opacity: 0.3, roughness: 0.05 } : { color: COLORS[n], roughness: n === 'metal' ? 0.3 : 0.7, metalness: n === 'metal' ? 0.8 : 0 }), { name: n === 'glass' ? 'glass' : 'slot_' + n }))
// Box by its centre in plan and its bottom: w (x), h (y), d (z).
const box = (g, n, w, h, d, x, y, z, r = 0) => { const m = new THREE.Mesh(r ? new RoundedBoxGeometry(w, h, d, 3, r) : new THREE.BoxGeometry(w, h, d), mat(n)); m.position.set(x, y + h / 2, z); g.add(m); return m }
const cyl = (g, n, r, h, x, y, z, r2 = r) => { const m = new THREE.Mesh(new THREE.CylinderGeometry(r2, r, h, 32), mat(n)); m.position.set(x, y + h / 2, z); g.add(m); return m }
const part = (g, id) => { const p = new THREE.Group(); p.name = 'part:' + id; g.add(p); return p }
const size = (v, min, max, label) => ({ default: v, min, max, step: 0.01, unit: 'm', label })
