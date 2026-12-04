import { IncidentView } from "@/components/incident-view";
import { getIncidents } from "@/lib/api";

export default async function IncidentPage({ params }: { params: Promise<{ id: string }> }) {
  return <IncidentView id={(await params).id} incidents={await getIncidents()} />;
}
