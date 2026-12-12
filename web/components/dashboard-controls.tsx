"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { RANGES, type Range } from "@/lib/api";

const RANGE_LABEL: Record<Range, string> = {
  "1h": "1 hour",
  "6h": "6 hours",
  "24h": "24 hours",
  "7d": "7 days",
};

type Upload = { id: string; name: string; when: string };

/** What the dashboard covers: live traffic over a range, or one uploaded file. */
export function DashboardControls({
  range,
  upload,
  uploads,
}: {
  range: Range;
  upload?: string;
  uploads: Upload[];
}) {
  const router = useRouter();
  return (
    <div className="controls">
      <label>
        Logs from
        <select
          value={upload ?? ""}
          onChange={(e) => router.push(e.target.value ? `/?upload=${e.target.value}` : `/?range=${range}`)}
        >
          <option value="">Live traffic</option>
          {uploads.map(({ id, name, when }) => (
            <option key={id} value={id}>
              {name}, {when}
            </option>
          ))}
        </select>
      </label>
      {!upload && (
        <div className="segmented" role="group" aria-label="Time range">
          {RANGES.map((key) => (
            <Link key={key} href={`/?range=${key}`} aria-current={key === range ? "true" : undefined}>
              Last {RANGE_LABEL[key]}
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
