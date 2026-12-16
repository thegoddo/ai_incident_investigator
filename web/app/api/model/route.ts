import { API_URL } from "@/lib/api";

/** Passes key requests on to the API, which the browser cannot reach itself. */
async function pass(method: string, body?: string, path = "/v1/model") {
  try {
    const answer = await fetch(API_URL + path, {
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
/** Checks a visitor's own key without keeping it. */
export const POST = async (request: Request) =>
  pass("POST", await request.text(), "/v1/model/check");
export const PUT = async (request: Request) => pass("PUT", await request.text());
