"use client";

import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ownKeyHeaders } from "@/lib/own-key";
import { useRouter } from "next/navigation";
import { type DragEvent, useRef, useState } from "react";

export function Upload() {
  const router = useRouter();
  const picker = useRef<HTMLInputElement>(null);
  const [text, setText] = useState("");
  const [reading, setReading] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);

  async function analyse(logs: File | string) {
    const name = typeof logs === "string" ? "the pasted logs" : logs.name;
    setReading(name);
    setMessage(null);
    const query = typeof logs === "string" ? "" : `?name=${encodeURIComponent(logs.name)}`;
    try {
      const answer = await fetch(`/api/uploads${query}`, {
        method: "POST",
        body: logs,
        headers: ownKeyHeaders(),
      });
      if (answer.status === 413) {
        // The host may refuse a large file before it reaches the API, and not in JSON.
        const { detail } = await answer.json().catch(() => ({}));
        setMessage(typeof detail === "string" ? detail : "This file is too large to upload here.");
        setReading(null);
        return;
      }
      const result = await answer.json();
      if (!answer.ok) {
        const { detail } = result;
        setMessage(typeof detail === "string" ? detail : "These logs could not be read.");
      } else if (result.incident_id) {
        router.push(`/incidents/${result.incident_id}`);
        return; // Keep the buttons disabled until the report opens.
      } else {
        setMessage(
          `Nothing looks wrong in ${name}. ${result.logs.toLocaleString("en-GB")} log lines were checked.`,
        );
      }
    } catch {
      setMessage("The logs could not be sent. Check that the app is running, then try again.");
    }
    setReading(null);
  }

  function drop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    const file = event.dataTransfer.files[0];
    if (file && !reading) analyse(file);
  }

  async function trySample() {
    const sample = await fetch("/sample.log");
    analyse(new File([await sample.blob()], "sample.log"));
  }

  return (
    <div
      className="upload"
      data-dragging={dragging || undefined}
      onDragOver={(event) => {
        event.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={drop}
    >
      <Label htmlFor="logs" className="font-head">
        Drop a log file here, or paste log lines
      </Label>
      <Textarea
        className="mt-3 min-h-40 font-mono"
        id="logs"
        rows={8}
        spellCheck={false}
        value={text}
        onChange={(event) => setText(event.target.value)}
        placeholder="2026-12-04 10:00:00 ERROR [payments] card provider returned HTTP 503"
      />
      <div className="actions">
        {text.trim() ? (
          <Button
            type="button"
            disabled={reading !== null}
            onClick={() => analyse(text)}
          >
            Find the cause
          </Button>
        ) : (
          <Button
            type="button"
            disabled={reading !== null}
            onClick={() => picker.current?.click()}
          >
            Choose a log file
          </Button>
        )}
        <Button type="button" variant="outline" disabled={reading !== null} onClick={trySample}>
          Try a sample file
        </Button>
        <input
          ref={picker}
          type="file"
          hidden
          aria-label="Log file"
          onChange={(event) => {
            const file = event.target.files?.[0];
            event.target.value = "";
            if (file) analyse(file);
          }}
        />
      </div>
      <p role="status">{reading ? `Reading ${reading}…` : message}</p>
    </div>
  );
}
