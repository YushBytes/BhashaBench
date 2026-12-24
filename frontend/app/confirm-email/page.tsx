import { AuthShell } from "@/components/auth/auth-shell";
import { ConfirmEmail } from "@/components/auth/confirm-email";

export const metadata = { title: "Confirm your email" };

export default function ConfirmEmailPage() {
  return (
    <AuthShell title="Confirm your email" lead="Then you can test your bot.">
      <ConfirmEmail />
    </AuthShell>
  );
}
