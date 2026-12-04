import { API_URL } from "@/lib/api";

/** Passes the file on to the API, which the browser cannot reach itself. */
export async function POST(request: Request) {
  const { search } = new URL(request.url);
  try {
    const answer = await fetch(`${API_URL}/v1/uploads${search}`, {
      method: "POST",
      body: await request.arrayBuffer(),
    });
    return Response.json(await answer.json(), { status: answer.status });
  } catch {
    return Response.json({ detail: "The incident API is not answering." }, { status: 502 });
  }
}
