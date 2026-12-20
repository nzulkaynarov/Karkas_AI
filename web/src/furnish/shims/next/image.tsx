// Vite stand-in for next/image: a plain <img>, never optimized.
import type { ImgHTMLAttributes } from 'react'
export type ImageProps = ImgHTMLAttributes<HTMLImageElement> & {
  src: string; fill?: boolean; unoptimized?: boolean; priority?: boolean; quality?: number
}
export default function Image({ fill, unoptimized: _u, priority: _p, quality: _q, style, ...rest }: ImageProps) {
  const fillStyle = fill ? { position: 'absolute' as const, inset: 0, width: '100%', height: '100%', objectFit: 'cover' as const } : {}
  return <img {...rest} style={{ ...fillStyle, ...style }} />
}
