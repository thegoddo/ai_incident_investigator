"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const PLACES = [
  { href: "/", label: "Overview" },
  { href: "/investigations", label: "Investigations" },
] as const;

export function SiteNav() {
  const path = usePathname();
  const here = (href: string) =>
    href === "/" ? path === "/" : path.startsWith(href) || (href === "/investigations" && path.startsWith("/incidents"));
  return (
    <nav className="site-nav" aria-label="Main">
      {PLACES.map(({ href, label }) => (
        <Link key={href} href={href} aria-current={here(href) ? "page" : undefined}>
          {label}
        </Link>
      ))}
    </nav>
  );
}
