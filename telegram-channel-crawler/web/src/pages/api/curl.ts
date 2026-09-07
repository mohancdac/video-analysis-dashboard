/**
 * A request a reader can paste into a terminal and run.
 *
 * The point is not convenience: an example built from the same schema the table is drawn from
 * cannot describe a field the endpoint has stopped taking. A hand-written one can, and does.
 */
import type { OpenApiOperation, OpenApiSchema } from "@/lib/api";
import { bodyMedia, bodyOf, paramsOf } from "./schema";

/** A placeholder that says what belongs there, rather than a value that looks real. */
function placeholder(type: string): string {
  if (type.startsWith("integer")) return "1";
  if (type.startsWith("number")) return "1.0";
  if (type.startsWith("boolean")) return "false";
  if (type.includes("|")) return (type.split(" | ")[0] ?? "VALUE").replace(/"/g, "");
  return "VALUE";
}

export function curlFor(
  method: string,
  path: string,
  op: OpenApiOperation,
  doc: OpenApiSchema,
  origin: string,
): string {
  const params = paramsOf(op, doc);
  let url = path;
  for (const p of params.filter((f) => f.where === "path")) {
    url = url.replace(`{${p.name}}`, placeholder(p.type));
  }
  const query = params
    .filter((f) => f.where === "query" && f.required)
    .map((f) => `${f.name}=${placeholder(f.type)}`);
  if (query.length) url += `?${query.join("&")}`;

  const lines = [`curl -H 'Authorization: Bearer $TGC_TOKEN' \\`];
  if (method !== "GET") lines.push(`  -X ${method} \\`);

  const media = bodyMedia(op);
  if (media === "multipart/form-data") {
    lines.push(`  -F 'file=@/path/to/file' \\`);
  } else if (media) {
    const fields = bodyOf(op, doc).filter((f) => f.required);
    if (fields.length) {
      const sample = fields
        .map((f) => `"${f.name}": ${f.type.startsWith("string") ? '"VALUE"' : placeholder(f.type)}`)
        .join(", ");
      lines.push(`  -H 'Content-Type: application/json' \\`);
      lines.push(`  -d '{${sample}}' \\`);
    }
  }
  lines.push(`  '${origin}${url}'`);
  return lines.join("\n");
}
