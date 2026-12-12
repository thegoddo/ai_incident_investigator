"use client";

import { type ReactNode, useLayoutEffect, useRef, useState } from "react";

/**
 * Measures its own width and hands it to a chart. Recharts' ResponsiveContainer could keep the
 * size it measured before the stylesheet loaded, leaving a tiny chart; this follows every resize.
 */
export function Sized({ height, children }: { height: number; children: (width: number) => ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);

  useLayoutEffect(() => {
    const element = box.current;
    if (!element) return;
    const measure = () => setWidth(Math.floor(element.getBoundingClientRect().width));
    measure();
    const resized = new ResizeObserver(measure);
    resized.observe(element);
    return () => resized.disconnect();
  }, []);

  return (
    <div ref={box} style={{ height, minWidth: 0 }}>
      {width > 0 && children(width)}
    </div>
  );
}
