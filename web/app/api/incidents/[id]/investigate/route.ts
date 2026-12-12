import { API_URL } from "@/lib/api";

/** Asks the API to investigate an incident again, for example after a key was added. */
export async function POST(_: Request, { params }: RouteContext<"/api/incidents/[id]/investigate">) {
  const { id } = await params;
  try {
    const answer = await fetch(
      `${API_URL}/v1/incidents/${encodeURIComponent(id)}/investigate`,
      { method: "POST" },
    );
    const body = answer.status === 202 ? {} : await answer.json();
    return Response.json(body, { status: answer.status });
  } catch {
    return Response.json({ detail: "The incident API is not answering." }, { status: 502 });
  }
}
