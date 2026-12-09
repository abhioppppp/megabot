import { LazyMotion, MotionConfig } from 'motion/react'
import type { ReactNode } from 'react'

import { motionTransition } from '@/lib/motion'

function loadMotionFeatures() {
  return import('@/lib/motionFeatures').then((module) => module.default)
}

export function MotionProvider({ children }: { children: ReactNode }) {
  return (
    <LazyMotion features={loadMotionFeatures} strict>
      <MotionConfig reducedMotion="user" transition={motionTransition('base')}>
        {children}
      </MotionConfig>
    </LazyMotion>
  )
}
