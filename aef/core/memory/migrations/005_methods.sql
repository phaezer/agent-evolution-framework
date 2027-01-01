-- Experiments can also compare methods: ways of choosing notes and ranking problems.
ALTER TABLE experiments DROP CONSTRAINT experiments_kind_check;
ALTER TABLE experiments ADD CONSTRAINT experiments_kind_check CHECK (kind IN ('skill', 'configuration', 'method'));
