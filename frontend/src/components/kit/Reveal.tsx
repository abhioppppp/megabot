import { m, type HTMLMotionProps } from 'motion/react'

import { motionTransition, type MotionSpeed } from '@/lib/motion'

interface RevealProps extends HTMLMotionProps<'div'> {
  speed?: MotionSpeed
  rise?: boolean
}

export function Reveal({ speed = 'base', rise = true, ...props }: RevealProps) {
  return (
    <m.div
      initial={{ opacity: 0, y: rise ? 8 : 0 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: rise ? 4 : 0 }}
      transition={motionTransition(speed)}
      {...props}
    />
  )
}
