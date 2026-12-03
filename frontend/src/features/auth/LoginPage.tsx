import { AuthLayout } from '@/features/auth/AuthLayout'
import { GoogleButton } from '@/features/auth/GoogleButton'
import { useAuthSubmit } from '@/features/auth/useAuthSubmit'

function SignInError({ message }: { message: string | null }) {
  if (message === null) {
    return null
  }
  return (
    <p role="alert" className="rounded-md bg-destructive/10 px-3 py-2 text-sm text-destructive">
      {message}
    </p>
  )
}

function SigningInNotice({ visible }: { visible: boolean }) {
  if (!visible) {
    return null
  }
  return <p className="text-center text-sm text-muted-foreground">Signing in…</p>
}

export function LoginPage() {
  const { submit, errorMessage, setErrorMessage, isSubmitting } = useAuthSubmit()

  return (
    <AuthLayout
      title="Sign in"
      description="Use your Google account to continue."
      footer={<span>New here? Signing in creates your account.</span>}
    >
      <GoogleButton onSubmit={submit} onError={setErrorMessage} />
      <SigningInNotice visible={isSubmitting} />
      <SignInError message={errorMessage} />
    </AuthLayout>
  )
}
