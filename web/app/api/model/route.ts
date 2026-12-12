import { API_URL } from "@/lib/api";

/** Passes key requests on to the API, which the browser cannot reach itself. */
async function pass(method: string, body?: string) {
  try {
    const answer = await fetch(`${API_URL}/v1/model`, {
      method,
      body,
      headers: body ? { "content-type": "application/json" } : undefined,
      cache: "no-store",
    });
    return Response.json(await answer.json(), { status: answer.status });
  } catch {
    return Response.json({ detail: "The incident API is not answering." }, { status: 502 });
  }
}

export const GET = () => pass("GET");
export const DELETE = () => pass("DELETE");
export const PUT = async (request: Request) => pass("PUT", await request.text());
