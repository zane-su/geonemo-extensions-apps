// This extension is loaded only in FastFlowLM's GeoNeMo profile. Qwen XML uses
// an ordered grammar: emitting a later required key can close earlier options.
// Keep every schema, validation rule and tool intact. Never fill in user data.
export function requiredFirst(tool) {
  const fn = tool?.function;
  const schema = fn?.parameters;
  if (tool?.type !== "function" || !schema?.properties || !Array.isArray(schema.required)) {
    return tool;
  }
  const required = new Set(schema.required);
  const keys = Object.entries(schema.properties);
  const properties = Object.fromEntries([
    ...keys.filter(([key]) => required.has(key)),
    ...keys.filter(([key]) => !required.has(key)),
  ]);
  return { ...tool, function: { ...fn, parameters: { ...schema, properties } } };
}

// Optional modes with an explicit default often precede region/version filters
// in Qwen's preferred output. Expose those choices before free-form arguments.
export function choicesFirst(tool) {
  const ordered = requiredFirst(tool);
  if (tool === ordered) return tool;
  const schema = ordered.function.parameters;
  const required = new Set(schema.required);
  const rank = ([key, value]) => required.has(key) ? 0 :
      Array.isArray(value?.enum) && Object.hasOwn(value, "default") ? 1 : 2;
  const fields = Object.entries(schema.properties);
  schema.properties = Object.fromEntries(fields.sort((a, b) => rank(a) - rank(b)));
  return ordered;
}

export default function (pi) {
  pi.on("before_provider_request", ({ payload }) => {
    if (!Array.isArray(payload?.tools) || !payload.tools.length) return;
    // Ask for a single action per model step so the next choice sees its result.
    return { ...payload, tools: payload.tools.map(choicesFirst), parallel_tool_calls: false };
  });
}
