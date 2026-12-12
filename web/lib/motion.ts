import gsap from "gsap";

/** Motion is off for people who ask their system for less of it. */
export const still = () =>
  typeof window === "undefined" || window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** The open view, dimmed while the next one loads. */
export const VIEW = "#view";

export function dimView() {
  if (!still()) gsap.to(VIEW, { opacity: 0.45, duration: 0.18, ease: "power1.out" });
}
