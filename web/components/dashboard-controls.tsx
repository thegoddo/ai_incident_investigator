"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { buttonVariants } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { RANGES, type Range } from "@/lib/api";

const RANGE_LABEL: Record<Range, string> = {
  "1h": "1 hour",
  "6h": "6 hours",
  "24h": "24 hours",
  "7d": "7 days",
};

type Upload = { id: string; name: string; when: string };

/** What the dashboard covers: live traffic over a range (if there is any), or one uploaded file. */
export function DashboardControls({
  live,
  range,
  upload,
  uploads,
}: {
  live: boolean;
  range: Range;
  upload?: string;
  uploads: Upload[];
}) {
  const router = useRouter();
  return (
    <div className="controls">
      <div className="grid gap-1">
        <Label htmlFor="logs-from">Logs from</Label>
        <NativeSelect
          id="logs-from"
          value={upload ?? ""}
          onChange={(e) => router.push(e.target.value ? `/?upload=${e.target.value}` : `/?range=${range}`)}
        >
          {live && <NativeSelectOption value="">Live traffic</NativeSelectOption>}
          {upload && !uploads.some(({ id }) => id === upload) && (
            <NativeSelectOption value={upload}>An older upload</NativeSelectOption>
          )}
          {uploads.map(({ id, name, when }) => (
            <NativeSelectOption key={id} value={id}>
              {name}, {when}
            </NativeSelectOption>
          ))}
        </NativeSelect>
      </div>
      {!upload && (
        <nav className="flex flex-wrap gap-2" aria-label="Time range">
          {RANGES.map((key) => (
            <Link
              key={key}
              href={`/?range=${key}`}
              aria-current={key === range ? "true" : undefined}
              className={buttonVariants({ size: "sm", variant: key === range ? "default" : "outline" })}
            >
              Last {RANGE_LABEL[key]}
            </Link>
          ))}
        </nav>
      )}
    </div>
  );
}
