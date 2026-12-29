const corsHeaders = (origin) => ({
  "Access-Control-Allow-Origin": origin,
  "Access-Control-Allow-Methods": "POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type",
  "Vary": "Origin"
});

export default {
  async fetch(request, env) {
    const allowedOrigin = env.ALLOWED_ORIGIN || "https://jsjoy007.github.io";
    const origin = request.headers.get("Origin") || "";
    if (origin && origin !== allowedOrigin) {
      return new Response("Origin not allowed", { status: 403 });
    }
    const headers = corsHeaders(allowedOrigin);
    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers });
    }
    if (new URL(request.url).pathname !== "/generate") {
      return Response.json({ error: "Not found" }, { status: 404, headers });
    }
    if (request.method !== "POST") {
      return Response.json({ error: "Use POST" }, { status: 405, headers });
    }
    if (!env.GEMINI_API_KEY) {
      return Response.json({ error: "Server Gemini key is not configured." }, { status: 503, headers });
    }
    try {
      const body = await request.json();
      const name = String(body.name || "").trim().slice(0, 80);
      const mission = String(body.mission || "").trim().slice(0, 4000);
      const category = String(body.category || "Research").slice(0, 60);
      if (!name || !mission) {
        return Response.json({ error: "Agent name and mission are required." }, { status: 400, headers });
      }
      const prompt = [
        "You are JOY AI UNIVERSE Agent Builder.",
        "Create a practical, safe agent starter package from the user's request. Include: Purpose, Capabilities, Architecture, Workflow, Required APIs (mark unknown/free status as unverified), Data and security, Starter implementation, Automated tests, Setup and run instructions, Limitations, Human approval points.",
        "In Starter implementation, provide a minimal runnable Node.js JavaScript example in a fenced code block, plus a separate test example. Use placeholders for credentials and environment variables; never include real secrets.",
        "Keep code limited to the requested legitimate purpose. Do not generate malware, credential theft, unauthorized access, destructive actions, or code that attacks third-party systems.",
        "State clearly that generated code is unexecuted and unverified until a human runs the tests in a safe environment.",
        "Return concise Markdown with these sections: Purpose, Capabilities, Workflow, Required APIs (mark unknown/free status as unverified), Data and security, Tests, Limitations, Human approval points.",
        "Never claim you have executed code, tested a live API, deployed software, or verified pricing unless actually done.",
        "Do not request API keys in chat or put secrets in client-side code. Use server environment variables.",
        "For cyber/security tasks, restrict guidance to systems the user owns or is explicitly authorized to test; focus on defense and safe labs.",
        "For financial, betting, medical, or other high-impact tasks, state uncertainty and do not promise outcomes.",
        "User's agent name: " + name,
        "Agent category: " + category,
        "User mission: " + mission
      ].join("\n\n");
      const model = "gemini-3.5-flash-lite";
      const response = await fetch("https://generativelanguage.googleapis.com/v1beta/interactions", {
        method: "POST",
        headers: { "Content-Type": "application/json", "x-goog-api-key": env.GEMINI_API_KEY },
        body: JSON.stringify({
          model,
          input: prompt,
          store: false,
          generation_config: { thinking_level: "medium", max_output_tokens: 1800 }
        })
      });
      const data = await response.json();
      if (!response.ok) {
        return Response.json({ error: data.error?.message || "Gemini request failed." }, { status: 502, headers });
      }
      const result = (data.steps || [])
        .filter(step => step.type === "model_output")
        .flatMap(step => step.content || [])
        .filter(item => item.type === "text")
        .map(item => item.text || "")
        .join("\\n").trim();
      if (!result) {
        return Response.json({ error: "Gemini returned no usable text." }, { status: 502, headers });
      }
      return Response.json({ ok: true, model, result }, { headers });
    } catch (error) {
      return Response.json({ error: "Request failed: " + String(error.message || error).slice(0, 240) }, { status: 400, headers });
    }
  }
};
