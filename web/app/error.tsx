"use client";

import { Button } from "@/components/ui/button";
import { useRouter } from "next/navigation";
import { startTransition } from "react";

export default function ErrorPage({ reset }: { reset: () => void }) {
  const router = useRouter();
  const retry = () =>
    startTransition(() => {
      router.refresh();
      reset();
    });

  return (
    <main className="notice">
      <h1>The incident API is not answering.</h1>
      <p>Check that it is running, then try again:</p>
      <pre>docker compose up -d</pre>
      <Button type="button" className="mt-6" onClick={retry}>
        Try again
      </Button>
    </main>
  );
}
