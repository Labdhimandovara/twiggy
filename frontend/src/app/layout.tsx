import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Twiggy Genie — Good food. Just a wish away.",
  description:
    "Conversational food ordering and personalized discovery with deterministic dietary, allergen, budget, and confirmation guardrails.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-surface-bg font-sans text-ink-primary antialiased overflow-x-hidden">
        {children}
      </body>
    </html>
  );
}
