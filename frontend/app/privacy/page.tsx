import { Logo } from "@/components/brand/logo";
import { linkClass } from "@/components/ui/primitives";

export const metadata = { title: "What we store" };

const PARTS: [title: string, lines: string[]][] = [
  [
    "What we store",
    [
      "Your name, your email address, a scrambled form of your password that cannot be turned back, and when you last signed in.",
      "Your bot's link, its message format and any questions you add. Its keys are encrypted.",
      "Every test: what our caller said, what your bot replied, and the result.",
      "Our server's logs keep internet addresses for a while, to find faults and stop abuse.",
    ],
  ],
  [
    "What we do not do",
    [
      "We show no ads, use no trackers and sell nothing. The one cookie keeps you signed in.",
      "If you give us your booking list, we read it during a test and keep only whether the booking was right. We never store the list.",
      "We do not send your conversations to another company. AI opinions, where they are on, come from a model on our own machines.",
    ],
  ],
  [
    "What your bot receives",
    [
      "The caller is made up. Your bot gets a made-up name, phone number and request, never your own details.",
      "Your bot may treat a test as a real booking and text the made-up number. Connect a test copy of your bot if you can, or turn its messages off first.",
    ],
  ],
  [
    "Deleting it",
    [
      "Settings has a button that deletes your account, your bots and all your tests at once. It cannot be undone.",
      "If you share a workspace with other people, it stays for them.",
      "Backups made before that day keep a copy until they are replaced.",
    ],
  ],
];

export default function PrivacyPage() {
  return (
    <div className="mx-auto w-full max-w-2xl px-5 py-6">
      <Logo />
      <main id="main" className="pb-20 pt-14">
        <h1 className="text-[32px] font-semibold leading-tight tracking-[-0.02em]">What we store about you</h1>
        {PARTS.map(([title, lines]) => (
          <section key={title} className="mt-10">
            <h2 className="text-[20px] font-semibold tracking-[-0.01em]">{title}</h2>
            <ul className="mt-3 list-disc space-y-2 pl-5 text-[16px] leading-relaxed text-text-2">
              {lines.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          </section>
        ))}
        <p className="mt-10 text-[16px] leading-relaxed text-text-2">
          A question?{" "}
          <a href="https://github.com/YushBytes/BhashaBench/issues" target="_blank" rel="noreferrer" className={linkClass}>
            Ask on GitHub
          </a>
          . That page is public, so leave out anything private.
        </p>
      </main>
    </div>
  );
}
