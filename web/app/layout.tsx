import type { Metadata } from "next";
import { B612, Big_Shoulders, Overpass_Mono } from "next/font/google";
import Link from "next/link";
import type { ReactNode } from "react";
import { KeepFresh } from "@/components/keep-fresh";
import { ModelKey } from "@/components/model-key";
import { SiteNav } from "@/components/site-nav";
import { THEME_SCRIPT, ThemeSwitch } from "@/components/theme-switch";
import "./globals.css";

const shoulders = Big_Shoulders({ subsets: ["latin"], variable: "--font-shoulders" });
const b612 = B612({ subsets: ["latin"], weight: ["400", "700"], variable: "--font-b612" });
const overpassMono = Overpass_Mono({ subsets: ["latin"], variable: "--font-overpass-mono" });

export const metadata: Metadata = {
  title: "Incident Investigator",
  description: "What broke, where it started, and what to do next.",
};

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html
      lang="en"
      data-theme="dark"
      className={`${shoulders.variable} ${b612.variable} ${overpassMono.variable}`}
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
            <Link href="/investigations#upload" className="button">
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
