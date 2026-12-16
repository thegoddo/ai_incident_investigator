/** The headers that carry a visitor's own model key, to pass on to the API. */
export function keyHeaders(request: Request): Record<string, string> {
  const headers: Record<string, string> = {};
  for (const name of ["x-model-provider", "x-model-key"]) {
    const value = request.headers.get(name);
    if (value) headers[name] = value;
  }
  return headers;
}
