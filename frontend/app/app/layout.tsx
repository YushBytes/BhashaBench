import { AppHeader } from "@/components/shell/app-header";

export const metadata = { title: { default: "My bots", template: "%s · BhashaBench" } };

/**
 * The signed-in pages. `proxy.ts` sends a visit without a session cookie to
 * sign in; the API decides on every request, and a page that receives a 401
 * redirects through `signInAgainIfExpired`.
 */
export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <>
      <AppHeader />
      <main id="main" className="mx-auto w-full max-w-4xl px-5 pb-24 pt-10">
        {children}
      </main>
    </>
  );
}
