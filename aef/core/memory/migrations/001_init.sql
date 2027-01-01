-- Evidence and proposals are append-only for the agent. Decisions can only be added by the owner role.
CREATE TABLE sessions (
  task_id text PRIMARY KEY, host text NOT NULL, started_at text NOT NULL, cwd text NOT NULL, path text NOT NULL,
  cost double precision NOT NULL, stats jsonb NOT NULL, reflection jsonb NOT NULL
);
CREATE TABLE evidence (
  id text PRIMARY KEY, task_id text NOT NULL REFERENCES sessions, started_at text NOT NULL, path text NOT NULL, line int NOT NULL,
  tool text NOT NULL, signature text NOT NULL, family text NOT NULL, noise boolean NOT NULL, recovered boolean NOT NULL,
  excerpt text NOT NULL, command text NOT NULL
);
CREATE INDEX evidence_signature ON evidence (signature);
CREATE TABLE memories (
  id text PRIMARY KEY, seq bigint GENERATED ALWAYS AS IDENTITY, key text NOT NULL,
  category text NOT NULL CHECK (category IN ('experience', 'knowledge', 'skill', 'capability')),
  origin text NOT NULL CHECK (origin IN ('rules', 'agent', 'host')),
  host text NOT NULL, title text NOT NULL, body text NOT NULL, signatures text[] NOT NULL, evidence text[] NOT NULL,
  confidence double precision NOT NULL, embedder text NOT NULL, embedding vector(384) NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX memories_key ON memories (key, seq DESC);
CREATE TABLE proposals (
  id text NOT NULL, version int NOT NULL, content jsonb NOT NULL, content_hash text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (id, version)
);
CREATE TABLE decisions (seq int PRIMARY KEY, record jsonb NOT NULL, hash text NOT NULL UNIQUE, signature text NOT NULL);
CREATE TABLE audit (seq bigint PRIMARY KEY, record jsonb NOT NULL, hash text NOT NULL UNIQUE);
