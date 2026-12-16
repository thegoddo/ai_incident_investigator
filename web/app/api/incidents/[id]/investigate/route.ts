import { API_URL } from "@/lib/api";
import { keyHeaders } from "@/lib/pass-key";

/** Asks the API to investigate an incident again, for example after a key was added. */
export async function POST(request: Request, { params }: RouteContext<"/api/incidents/[id]/investigate">) {
  const { id } = await params;
  try {
    const answer = await fetch(
      `${API_URL}/v1/incidents/${encodeURIComponent(id)}/investigate`,
      { method: "POST", headers: keyHeaders(request) },
    );
    const body = answer.status === 202 ? {} : await answer.json();
    return Response.json(body, { status: answer.status });
  } catch {
    return Response.json({ detail: "The incident API is not answering." }, { status: 502 });
  }
}
