import type { ReactNode } from 'react'

import { BrandMark } from '@/components/layout/BrandMark'
import { Surface } from '@/components/kit/Surface'

interface AuthLayoutProps {
  title: string
  description: string
  children: ReactNode
  footer: ReactNode
}

export function AuthLayout({ title, description, children, footer }: AuthLayoutProps) {
  return (
    <div className="flex min-h-screen flex-col">
      <header className="px-6 py-5">
        <BrandMark />
      </header>
      <main className="flex flex-1 items-center justify-center p-4 pb-20">
        <Surface tone="strong" padding="lg" className="grid w-full max-w-sm gap-5 rounded-2xl">
          <div className="grid gap-1.5">
            <h1 className="text-xl font-semibold">{title}</h1>
            <p className="text-sm text-muted-foreground">{description}</p>
          </div>
          <div className="grid gap-4">{children}</div>
          <div className="flex justify-center text-sm text-muted-foreground">{footer}</div>
        </Surface>
      </main>
    </div>
  )
}
