# JOY AI Cloud Memory setup

The Worker supports optional Cloudflare D1 storage through a binding named MEMORY_DB.

1. In Cloudflare Dashboard open Workers & Pages > D1 SQL Database > Create database. Name it joy-ai-memory.
2. Open the database Console and run the SQL in worker/migrations/0001_create_memories.sql.
3. Open Workers & Pages > joy-ai-agent-builder > Settings > Bindings > Add binding > D1 database.
4. Set Variable name to MEMORY_DB and select joy-ai-memory. Save and redeploy.
5. Check https://joy-ai-agent-builder.muhammadjoy648442.workers.dev/memory/health. Expected: cloud_memory=true.

Until these steps are completed, browser localStorage remains the active memory. Never place API keys in the browser or repository.
