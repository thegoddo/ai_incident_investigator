"use client";

import { useGSAP } from "@gsap/react";
import gsap from "gsap";
import Link from "next/link";
import { useSelectedLayoutSegment } from "next/navigation";
import { type MouseEvent, useRef, useState } from "react";
import { dimView, still } from "@/lib/motion";

gsap.registerPlugin(useGSAP);

export type View = { segment: string | null; label: string; fact: string };

/** The incident's views. Each one shows its answer before it is opened. */
export function CaseNav({ id, views }: { id: string; views: View[] }) {
  const current = useSelectedLayoutSegment();
  // The tab moves as soon as a view is chosen, before the server has answered.
  const [chosen, setChosen] = useState<{ from: string | null; to: string | null }>();
  const active = chosen && chosen.from === current ? chosen.to : current;
  const list = useRef<HTMLUListElement>(null);
  const tab = useRef<HTMLLIElement>(null);
  const placed = useRef(false);

  useGSAP(
    () => {
      const target = list.current?.querySelector<HTMLElement>(`[data-segment="${active ?? ""}"]`);
      if (!target || !tab.current) return;
      const place = (animate: boolean) => {
        const box = {
          x: target.offsetLeft,
          y: target.offsetTop,
          width: target.offsetWidth,
          height: target.offsetHeight,
        };
        if (animate && placed.current && !still()) {
          gsap.to(tab.current, { ...box, duration: 0.42, ease: "power3.out", overwrite: true });
        } else {
          gsap.set(tab.current, { ...box, autoAlpha: 1 });
        }
        placed.current = true;
        list.current?.setAttribute("data-placed", "");
      };
      place(true);
      // The sidebar reflows into a row of tabs on small screens.
      const resized = new ResizeObserver(() => place(false));
      resized.observe(list.current as HTMLElement);
      return () => resized.disconnect();
    },
    { dependencies: [active], scope: list },
  );

  const choose = (segment: string | null) => (event: MouseEvent) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || segment === current) return;
    setChosen({ from: current, to: segment });
    dimView();
  };

  return (
    <nav className="views" aria-label="This incident">
      <ul ref={list}>
        <li ref={tab} className="tab" role="presentation" />
        {views.map(({ segment, label, fact }) => (
          <li key={label}>
            <Link
              href={`/incidents/${id}${segment ? `/${segment}` : ""}`}
              aria-current={segment === current ? "page" : undefined}
              data-segment={segment ?? ""}
              onClick={choose(segment)}
            >
              {label}
              <small>{fact}</small>
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}
