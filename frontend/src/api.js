export async function chat(prompt) {
  const res = await fetch(`${import.meta.env.VITE_API_URL}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message: prompt }), // backend expects "message"
  });
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  // Return the whole response so we can access answer + sql + tables
  return res.json();  // e.g. { answer, sql_executed, raw, tables, expected_tables }
}
