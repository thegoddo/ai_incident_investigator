// Everything is shown in UTC, so people in different places talk about the same minute.
const format = (options: Intl.DateTimeFormatOptions) =>
  new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", ...options });

const minute = format({ hour: "2-digit", minute: "2-digit" });
const second = format({ hour: "2-digit", minute: "2-digit", second: "2-digit" });
const day = format({ day: "numeric", month: "long" });
const short = format({ day: "numeric", month: "short" });

type Time = string | number | Date;
export const clock = (at: Time) => minute.format(new Date(at));
export const preciseClock = (at: Time) => second.format(new Date(at));
export const shortDate = (at: Time) => short.format(new Date(at));
export const date = (at: Time) => day.format(new Date(at));

export const list = (items: string[]) =>
  new Intl.ListFormat("en-GB", { type: "conjunction" }).format(items);

/** Variable parts of a log message are stored as <*>. */
export const readable = (text: string) => text.replaceAll("<*>", "…");
