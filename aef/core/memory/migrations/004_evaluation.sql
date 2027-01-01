-- What each session took, and the archive of experiments. Experiments can be added and read, never changed.
ALTER TABLE sessions ADD COLUMN metrics jsonb NOT NULL DEFAULT '{}';
CREATE TABLE experiments (
  id text PRIMARY KEY, seq bigint GENERATED ALWAYS AS IDENTITY, kind text NOT NULL CHECK (kind IN ('skill', 'configuration')),
  subject text NOT NULL, record jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX experiments_subject ON experiments (kind, subject, seq DESC);
