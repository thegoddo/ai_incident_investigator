import { Evidence } from "@/components/evidence";
import { getEvidence } from "@/lib/api";

export default async function EvidencePage({ params }: PageProps<"/incidents/[id]/evidence">) {
  const { id } = await params;
  const evidence = await getEvidence(id);
  return (
    <main>
      <header className="view-head">
        <h1>The log lines behind it.</h1>
        <p>Every line here was cited by the investigation and checked against the stored logs.</p>
      </header>
      {evidence.length > 0 ? (
        <Evidence key={id} evidence={evidence} />
      ) : (
        <p className="empty">
          No log lines are cited yet. They appear here when the investigation finishes.
        </p>
      )}
    </main>
  );
}
