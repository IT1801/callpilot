import { ThemeToggle } from "@/features/theme/theme-toggle";
import { SignInForm } from "@/features/auth/sign-in-form";

export const metadata = { title: "Sign in · CallPilot" };

export default function SignInPage() {
  return (
    <main className="mx-auto flex min-h-screen w-full max-w-3xl items-center px-4 py-12">
      <ThemeToggle className="absolute top-3 right-3" />
      <div className="w-full max-w-sm rounded-lg border border-border bg-surface p-6">
        <h1 className="font-heading text-xl font-semibold">Sign in to CallPilot</h1>
        <p className="mt-1 mb-6 text-sm text-muted-foreground">
          Nova Bank supervisor dashboard.
        </p>
        <SignInForm />
      </div>
    </main>
  );
}
