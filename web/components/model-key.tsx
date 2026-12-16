"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import type { ModelChoice } from "@/lib/api";
import { PROVIDER_NAME } from "@/lib/format";
import { keepOwnKey, useOwnKey } from "@/lib/own-key";

/** Other parts of the page open the key dialog by sending this event. */
export const OPEN_MODEL_KEY = "open-model-key";

type Provider = keyof typeof PROVIDER_NAME;
const NONE: ModelChoice = { provider: null, model: null, source: null, key_ends: null, can_change: true, own_key: false };

/** The masthead button that shows which model key is in use, and the dialog that changes it. */
export function ModelKey() {
  const router = useRouter();
  const [isOpen, setOpen] = useState(false);
  const [served, setChoice] = useState<ModelChoice>(NONE);
  const own = useOwnKey();
  // In the public demo the key is the visitor's and stays in this tab; otherwise the app keeps it.
  const choice: ModelChoice =
    served.own_key && own
      ? { ...served, ...own, source: "app", key_ends: own.api_key.slice(-4) }
      : served;
  const [asked, setAsked] = useState(false);
  const [provider, setProvider] = useState<Provider>("anthropic");
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState<"checking" | "removing" | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const answer = await fetch("/api/model", { cache: "no-store" });
      if (answer.ok) setChoice(await answer.json());
    } catch {}
    setAsked(true);
  }, []);

  const open = useCallback(() => {
    setProblem(null);
    setKey("");
    void load();
    setOpen(true);
  }, [load]);

  useEffect(() => {
    void load();
    window.addEventListener(OPEN_MODEL_KEY, open);
    return () => window.removeEventListener(OPEN_MODEL_KEY, open);
  }, [load, open]);

  async function change(method: "PUT" | "DELETE", body?: string) {
    setProblem(null);
    if (served.own_key && method === "DELETE") {
      keepOwnKey(null);
      return;
    }
    setBusy(method === "PUT" ? "checking" : "removing");
    try {
      const answer = await fetch("/api/model", {
        method: served.own_key ? "POST" : method,
        body,
      });
      const result = await answer.json();
      if (!answer.ok) {
        setProblem(typeof result.detail === "string" ? result.detail : "The key was not saved.");
        return;
      }
      if (served.own_key) {
        keepOwnKey({ provider: result.provider, model: result.model, api_key: key.trim() });
      } else {
        setChoice(result);
      }
      setKey("");
      router.refresh();
      if (method === "PUT") setOpen(false);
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

  if (!choice.can_change && !choice.own_key) return null;

  const name = choice.provider ? PROVIDER_NAME[choice.provider] : null;

  return (
    <>
      {/* Hidden until the API has said whether keys can be changed here at all. */}
      <Button
        variant="outline"
        size="sm"
        onClick={open}
        className={`${name ? "font-mono" : ""} ${asked ? "" : "invisible"}`}
      >
        {name && choice.key_ends ? `${name} key …${choice.key_ends}` : "Add API key"}
      </Button>
      <Dialog open={isOpen} onOpenChange={setOpen}>
        <DialogContent className="sm:max-w-lg">
          <form onSubmit={save} className="grid gap-4">
            <DialogHeader>
              <DialogTitle>Model API key</DialogTitle>
              <DialogDescription>
                With a key, each investigation ends with a fix suggested by the model. Without one,
                you get the verdict from log statistics only.
              </DialogDescription>
            </DialogHeader>
            <p className="text-sm text-muted-foreground" role="status">
              {name && choice.key_ends
                ? `In use: ${name} (${choice.model}), key ending ${choice.key_ends}, ${choice.source === "app" ? "added here" : "from .env"}.`
                : "No key yet."}
            </p>

            <fieldset className="grid gap-2">
              <legend className="mb-2 font-head">Provider</legend>
              <RadioGroup
                value={provider}
                onValueChange={(value) => setProvider(value as Provider)}
                className="flex gap-6"
              >
                {(Object.keys(PROVIDER_NAME) as Provider[]).map((option) => (
                  <div key={option} className="flex items-center gap-2">
                    <RadioGroupItem value={option} id={`provider-${option}`} />
                    <Label htmlFor={`provider-${option}`}>{PROVIDER_NAME[option]}</Label>
                  </div>
                ))}
              </RadioGroup>
            </fieldset>

            <div className="grid gap-2">
              <Label htmlFor="model-key">
                {provider === "anthropic" ? "Anthropic" : "Google AI Studio"} API key
              </Label>
              <Input
                id="model-key"
                type="password"
                value={key}
                onChange={(event) => setKey(event.target.value)}
                autoComplete="off"
                spellCheck={false}
                required
                minLength={8}
                className="font-mono"
              />
            </div>

            {problem && (
              <Alert status="error" role="alert">
                <AlertDescription>{problem}</AlertDescription>
              </Alert>
            )}

            <p className="text-sm text-muted-foreground">
              The key is checked with a free request that lists the provider&apos;s models, then{" "}
              {choice.own_key ? (
                <>
                  kept in this browser tab until you close it. It is sent only with your own uploads
                  and questions, through this site to the provider, and is never saved on our side.
                  Your provider bills you for them. The reports are public, like every upload.
                </>
              ) : (
                <>
                  kept in this app&apos;s database and used for every investigation. Only its last
                  four characters are ever shown. A key added here takes the place of one in{" "}
                  <code className="font-mono">.env</code>.
                </>
              )}
            </p>

            <DialogFooter>
              {choice.source === "app" && (
                <Button
                  type="button"
                  variant="outline"
                  disabled={busy !== null}
                  onClick={() => void change("DELETE")}
                >
                  {busy === "removing" ? "Removing…" : "Remove key"}
                </Button>
              )}
              <Button type="submit" disabled={busy !== null}>
                {busy === "checking" ? "Checking key…" : name ? "Replace key" : "Save key"}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}
