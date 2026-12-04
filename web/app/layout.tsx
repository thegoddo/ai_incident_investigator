import type { Metadata } from "next";
import { Anek_Latin } from "next/font/google";
import Link from "next/link";
import type { ReactNode } from "react";
import { KeepFresh } from "@/components/keep-fresh";
import "./globals.css";

const anek = Anek_Latin({ subsets: ["latin"], axes: ["wdth"], variable: "--font-anek" });

export const metadata: Metadata = {
  title: "Incident Investigator",
  description: "What broke, where it started, and what to do next.",
};

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={anek.variable}>
      <body>
        <header className="masthead">
          <Link href="/">Incident Investigator</Link>
          <Link href="/">Upload logs</Link>
        </header>
        {children}
        <KeepFresh />
      </body>
    </html>
  );
}
