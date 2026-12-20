import type { Metadata } from "next";
import "./globals.css";
import { I18nProvider } from "@/shared/lib/i18n";

export const metadata: Metadata = {
  title: "Phy-X Shielding Toolkit",
  description: "Server-backed radiation shielding scheme calculator, lead-equivalent predictor and cost analyzer.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body className="min-h-screen antialiased">
        <I18nProvider>{children}</I18nProvider>
      </body>
    </html>
  );
}
