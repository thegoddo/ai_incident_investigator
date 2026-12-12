import type { Metadata } from "next";
import { Archivo_Black, Space_Grotesk, Space_Mono } from "next/font/google";
import Link from "next/link";
import type { ReactNode } from "react";
import { KeepFresh } from "@/components/keep-fresh";
import { buttonVariants } from "@/components/ui/button";
import { ModelKey } from "@/components/model-key";
import { SiteNav } from "@/components/site-nav";
import { THEME_SCRIPT, ThemeSwitch } from "@/components/theme-switch";
import "./globals.css";

// RetroUI's faces: Archivo Black for headings, Space Grotesk for text, Space Mono for log lines.
const head = Archivo_Black({ subsets: ["latin"], weight: "400", variable: "--font-head" });
const sans = Space_Grotesk({ subsets: ["latin"], variable: "--font-sans" });
const mono = Space_Mono({ subsets: ["latin"], weight: ["400", "700"], variable: "--font-mono" });

export const metadata: Metadata = {
  title: "Incident Investigator",
  description: "What broke, where it started, and what to do next.",
};

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html
      lang="en"
      data-theme="dark"
      className={`${head.variable} ${sans.variable} ${mono.variable}`}
      suppressHydrationWarning
    >
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
      </head>
      <body>
        <header className="masthead">
          <Link href="/" className="plate">
            Incident Investigator
          </Link>
          <SiteNav />
          <div className="masthead-end">
            <ModelKey />
            <Link href="/investigations#upload" className={buttonVariants({ size: "sm" })}>
              Upload logs
            </Link>
            <ThemeSwitch />
          </div>
        </header>
        {children}
        <KeepFresh />
      </body>
    </html>
  );
}
