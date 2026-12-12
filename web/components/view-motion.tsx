"use client";

import { useGSAP } from "@gsap/react";
import gsap from "gsap";
import { usePathname } from "next/navigation";
import { type ReactNode, useRef } from "react";
import { still } from "@/lib/motion";

gsap.registerPlugin(useGSAP);

/** Eases each newly opened view in. Data refreshes keep the same path, so they do not move. */
export function ViewMotion({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const view = useRef<HTMLDivElement>(null);

  useGSAP(
    () => {
      if (still()) {
        gsap.set(view.current, { opacity: 1 });
        return;
      }
      // A view chosen from the sidebar is already dimmed: carry on from there, without a flash.
      const dimmed = Number(gsap.getProperty(view.current, "opacity"));
      gsap.fromTo(
        view.current,
        { opacity: dimmed < 1 ? dimmed : 0, y: 14 },
        { opacity: 1, y: 0, duration: 0.45, ease: "power2.out", clearProps: "transform", overwrite: true },
      );
    },
    { dependencies: [pathname] },
  );

  return (
    <div id="view" ref={view}>
      {children}
    </div>
  );
}
