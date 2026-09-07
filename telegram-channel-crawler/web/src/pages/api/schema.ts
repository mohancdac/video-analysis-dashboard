/**
 * Reading OpenAPI's shapes into something a table can render.
 *
 * Deliberately shallow. This describes a field well enough for an integrator to build a
 * request — name, type, whether it is required, what bounds it carries — and stops there. A
 * full JSON Schema renderer would be a second implementation of a spec somebody else owns,
 * and the reader who needs that depth can pull `/api/openapi.json` and feed it to a generator.
 */
import type { OpenApiOperation, OpenApiSchema } from "@/lib/api";

export interface Field {
  name: string;
  type: string;
  required: boolean;
  where: string;
  note: string;
}

type Schema = Record<string, unknown>;

function deref(schema: Schema | undefined, defs: Record<string, unknown>): Schema {
  let current = schema ?? {};
  // Depth-bounded rather than trusting the document to be acyclic: a self-referencing schema
  // would otherwise hang the screen rather than render a field badly.
  for (let hop = 0; hop < 8 && typeof current.$ref === "string"; hop += 1) {
    const name = current.$ref.split("/").pop() as string;
    current = (defs[name] as Schema) ?? {};
  }
  return current;
}

/** A one-word type for a field, following the union pydantic emits for an optional. */
export function typeOf(schema: Schema | undefined, defs: Record<string, unknown>): string {
  const s = deref(schema, defs);
  const union = s.anyOf ?? s.oneOf;
  if (Array.isArray(union)) {
    const real = union
      .map((alt) => deref(alt as Schema, defs))
      .filter((alt) => alt.type !== "null");
    // "or null" is not decoration: an explicit null is how this API says "release the pin"
    // and "read everything", so a caller has to know the field accepts one.
    const nullable = union.length > real.length ? " or null" : "";
    return (real.map((alt) => typeOf(alt, defs)).join(" or ") || "any") + nullable;
  }
  if (s.type === "array") return `${typeOf(s.items as Schema, defs)}[]`;
  if (Array.isArray(s.enum)) return s.enum.map((v) => JSON.stringify(v)).join(" | ");
  return (s.type as string) ?? "any";
}

/** The bounds the API will actually enforce, so a caller learns them here and not from a 422. */
export function boundsOf(schema: Schema | undefined, defs: Record<string, unknown>): string {
  const s = deref(schema, defs);
  const parts: string[] = [];
  const pairs: [string, string][] = [
    ["minimum", "min"], ["maximum", "max"],
    ["minLength", "min length"], ["maxLength", "max length"],
    ["minItems", "min items"], ["maxItems", "max items"],
  ];
  for (const [key, label] of pairs) {
    if (s[key] !== undefined) parts.push(`${label} ${s[key]}`);
  }
  if (s.default !== undefined) parts.push(`default ${JSON.stringify(s.default)}`);
  return parts.join(", ");
}

/** Every parameter an operation takes, path and query alike, in the order the schema lists. */
export function paramsOf(op: OpenApiOperation, doc: OpenApiSchema): Field[] {
  const defs = doc.components?.schemas ?? {};
  return (op.parameters ?? []).map((p) => ({
    name: p.name,
    type: typeOf(p.schema, defs),
    required: Boolean(p.required),
    where: p.in,
    note: [p.description, boundsOf(p.schema, defs)].filter(Boolean).join(" · "),
  }));
}

/** The JSON body's own fields, or an empty list for an operation that takes no body. */
export function bodyOf(op: OpenApiOperation, doc: OpenApiSchema): Field[] {
  const defs = doc.components?.schemas ?? {};
  const content = op.requestBody?.content ?? {};
  const media = content["application/json"] ?? content["multipart/form-data"];
  if (!media) return [];
  const schema = deref(media.schema, defs);
  const props = (schema.properties as Record<string, Schema>) ?? {};
  const required = (schema.required as string[]) ?? [];
  return Object.entries(props).map(([name, value]) => ({
    name,
    type: typeOf(value, defs),
    required: required.includes(name),
    where: content["application/json"] ? "body" : "form",
    note: [(deref(value, defs).description as string) ?? "", boundsOf(value, defs)]
      .filter(Boolean)
      .join(" · "),
  }));
}

/** What content type an operation's body is sent as, or null when it takes none. */
export function bodyMedia(op: OpenApiOperation): string | null {
  const keys = Object.keys(op.requestBody?.content ?? {});
  return keys[0] ?? null;
}
