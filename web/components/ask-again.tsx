"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { OPEN_MODEL_KEY } from "@/components/model-key";
import { Button } from "@/components/ui/button";

/** Without a key, opens the key dialog; with one, asks the model to investigate again. */
export function AskAgain({ id, model }: { id: string; model: string | null }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  if (!model) {
    return (
      <Button
        type="button"
        onClick={() => window.dispatchEvent(new Event(OPEN_MODEL_KEY))}
      >
        Add an API key
      </Button>
    );
  }

  async function ask() {
    setBusy(true);
    setProblem(null);
    try {
      const answer = await fetch(`/api/incidents/${encodeURIComponent(id)}/investigate`, {
        method: "POST",
      });
      if (!answer.ok) {
        const result = await answer.json().catch(() => ({}));
        setProblem(typeof result.detail === "string" ? result.detail : "The request failed.");
        return;
      }
      router.refresh();
    } catch {
      setProblem("The app could not be reached. Is the dev server still running?");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <Button type="button" disabled={busy} onClick={() => void ask()}>
        {busy ? "Asking…" : `Ask ${model} for a fix`}
      </Button>
      {problem && (
        <p className="mt-3 font-bold text-destructive" role="alert">
          {problem}
        </p>
      )}
    </>
  );
}
