import type { Metadata, Viewport } from "next";
import { IBM_Plex_Sans_Thai } from "next/font/google";
import type { ReactNode } from "react";

import { AppShell } from "@/components/AppShell";
import "./globals.css";

// Downloaded at build time and served from this app: no request to Google at runtime.
const font = IBM_Plex_Sans_Thai({ subsets: ["thai", "latin"], weight: ["400", "500", "600", "700"], display: "swap" });

export const metadata: Metadata = {
  title: { default: "RSAT Clinic", template: "%s · RSAT Clinic" },
  robots: { index: false, follow: false },
};

export const viewport: Viewport = { themeColor: "#1d4e89", width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="th" className={font.className}>
      <body>
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
