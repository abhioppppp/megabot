export const REDUCED_MOTION_QUERY = '(prefers-reduced-motion: reduce)'

export const MOTION_EASE = [0.2, 0.7, 0.2, 1] as const

export const MOTION_SECONDS = {
  fast: 0.15,
  base: 0.25,
  slow: 0.5,
} as const

export type MotionSpeed = keyof typeof MOTION_SECONDS

export function motionTransition(speed: MotionSpeed = 'base') {
  return { duration: MOTION_SECONDS[speed], ease: MOTION_EASE }
}
