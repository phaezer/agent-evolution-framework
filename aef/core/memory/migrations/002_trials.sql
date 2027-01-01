-- Results of skill tests. They can be added and read, never changed.
CREATE TABLE trials (
  id text PRIMARY KEY, seq bigint GENERATED ALWAYS AS IDENTITY, skill text NOT NULL, content_hash text NOT NULL,
  record jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX trials_content ON trials (content_hash, seq DESC);
