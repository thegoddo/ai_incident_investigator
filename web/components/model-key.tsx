"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import type { ModelChoice } from "@/lib/api";
import { PROVIDER_NAME } from "@/lib/format";

/** Other parts of the page open the key dialog by sending this event. */
export const OPEN_MODEL_KEY = "open-model-key";

type Provider = keyof typeof PROVIDER_NAME;
const NONE: ModelChoice = { provider: null, model: null, source: null, key_ends: null };

/** The masthead button that shows which model key is in use, and the dialog that changes it. */
export function ModelKey() {
  const router = useRouter();
  const dialog = useRef<HTMLDialogElement>(null);
  const [choice, setChoice] = useState<ModelChoice>(NONE);
  const [provider, setProvider] = useState<Provider>("anthropic");
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState<"checking" | "removing" | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const answer = await fetch("/api/model", { cache: "no-store" });
      if (answer.ok) setChoice(await answer.json());
    } catch {}
  }, []);

  const open = useCallback(() => {
    setProblem(null);
    setKey("");
    void load();
    dialog.current?.showModal();
  }, [load]);

  useEffect(() => {
    void load();
    window.addEventListener(OPEN_MODEL_KEY, open);
    return () => window.removeEventListener(OPEN_MODEL_KEY, open);
  }, [load, open]);

  async function change(method: "PUT" | "DELETE", body?: string) {
    setProblem(null);
    setBusy(method === "PUT" ? "checking" : "removing");
    try {
      const answer = await fetch("/api/model", { method, body });
      const result = await answer.json();
      if (!answer.ok) {
        setProblem(typeof result.detail === "string" ? result.detail : "The key was not saved.");
        return;
      }
      setChoice(result);
      setKey("");
      router.refresh();
      if (method === "PUT") dialog.current?.close();
    } catch {
      setProblem("The app could not be reached. Is the dev server still running?");
    } finally {
      setBusy(null);
    }
  }

  function save(event: FormEvent) {
    event.preventDefault();
    void change("PUT", JSON.stringify({ provider, api_key: key }));
  }

  const name = choice.provider ? PROVIDER_NAME[choice.provider] : null;

  return (
    <>
      <button type="button" className="key-button" onClick={open} data-set={name ? "" : undefined}>
        {name ? `${name} key …${choice.key_ends}` : "Add API key"}
      </button>
      <dialog ref={dialog} className="key-dialog" aria-labelledby="key-title">
        <h2 id="key-title">Model API key</h2>
        <p>
          With a key, each investigation ends with a fix suggested by the model. Without one, you
          get the verdict from log statistics only.
        </p>
        <p className="key-now" role="status">
          {name
            ? `In use: ${name} (${choice.model}), key ending ${choice.key_ends}, ${choice.source === "app" ? "added here" : "from .env"}.`
            : "No key yet."}
        </p>

        <form onSubmit={save}>
          <fieldset>
            <legend>Provider</legend>
            {(Object.keys(PROVIDER_NAME) as Provider[]).map((option) => (
              <label key={option}>
                <input
                  type="radio"
                  name="provider"
                  value={option}
                  checked={provider === option}
                  onChange={() => setProvider(option)}
                />{" "}
                {PROVIDER_NAME[option]}
              </label>
            ))}
          </fieldset>
          <label className="key-field">
            {provider === "anthropic" ? "Anthropic" : "Google AI Studio"} API key
            <input
              type="password"
              value={key}
              onChange={(event) => setKey(event.target.value)}
              autoComplete="off"
              spellCheck={false}
              required
              minLength={8}
            />
          </label>
          {problem && (
            <p className="key-problem" role="alert">
              {problem}
            </p>
          )}
          <div className="key-actions">
            <button type="submit" className="button" disabled={busy !== null}>
              {busy === "checking" ? "Checking key…" : name ? "Replace key" : "Save key"}
            </button>
            {choice.source === "app" && (
              <button
                type="button"
                className="key-button"
                disabled={busy !== null}
                onClick={() => void change("DELETE")}
              >
                {busy === "removing" ? "Removing…" : "Remove key"}
              </button>
            )}
            <button type="button" className="key-button" onClick={() => dialog.current?.close()}>
              Close
            </button>
          </div>
        </form>

        <p className="aside">
          The key is checked with a free request that lists the provider&apos;s models, then kept
          in this app&apos;s database and used for every investigation. Only its last four
          characters are ever shown. A key added here takes the place of one in <code>.env</code>.
        </p>
      </dialog>
    </>
  );
}
