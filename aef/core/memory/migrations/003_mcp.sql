-- Builds and tests of MCP servers, and how their calls went. They can be added and read, never changed.
CREATE TABLE mcp_builds (
  id text PRIMARY KEY, seq bigint GENERATED ALWAYS AS IDENTITY, server text NOT NULL, draft text NOT NULL,
  record jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX mcp_builds_draft ON mcp_builds (draft, seq DESC);
CREATE TABLE mcp_calls (
  seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, server text NOT NULL, proposal text NOT NULL, tool text NOT NULL,
  failed boolean NOT NULL, ms integer NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX mcp_calls_server ON mcp_calls (server, seq DESC);
