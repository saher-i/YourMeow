-- YourMeow complete schema v2; initialized/migrated transactionally.
-- Existing v1 databases apply only preferences-schema.sql; existing records are preserved.
CREATE TABLE sessions (id TEXT PRIMARY KEY, agent_id TEXT NOT NULL, updated_at TEXT NOT NULL, payload TEXT NOT NULL);
CREATE INDEX sessions_agent ON sessions(agent_id, updated_at);
CREATE TABLE tasks (id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE, payload TEXT NOT NULL);
CREATE TABLE turns (id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE, task_id TEXT REFERENCES tasks(id), sequence INTEGER NOT NULL, status TEXT NOT NULL, payload TEXT NOT NULL, UNIQUE(session_id,sequence));
CREATE TABLE runs (id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE, turn_id TEXT NOT NULL UNIQUE REFERENCES turns(id) ON DELETE CASCADE, status TEXT NOT NULL, payload TEXT NOT NULL);
CREATE UNIQUE INDEX one_active_run ON runs(session_id) WHERE status='running';
CREATE TABLE messages (session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE, sequence INTEGER NOT NULL, turn_id TEXT REFERENCES turns(id) ON DELETE CASCADE, payload TEXT NOT NULL, PRIMARY KEY(session_id,sequence));
CREATE TABLE model_invocations (id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE, sequence INTEGER NOT NULL, payload TEXT NOT NULL, UNIQUE(run_id,sequence));
CREATE TABLE tool_executions (id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE, invocation_id TEXT NOT NULL REFERENCES model_invocations(id) ON DELETE CASCADE, payload TEXT NOT NULL);
CREATE TABLE runtime_events (id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE, sequence INTEGER NOT NULL, payload TEXT NOT NULL, UNIQUE(run_id,sequence));
CREATE INDEX turns_session ON turns(session_id);
CREATE INDEX runs_session ON runs(session_id);
CREATE INDEX tools_run ON tool_executions(run_id);


-- M4.5 preference tables

CREATE TABLE preference_datasets (id TEXT PRIMARY KEY, updated_at TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE preference_examples (id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL REFERENCES preference_datasets(id) ON DELETE CASCADE, source_session_id TEXT REFERENCES sessions(id) ON DELETE CASCADE, source_invocation_id TEXT REFERENCES model_invocations(id) ON DELETE CASCADE, payload TEXT NOT NULL);
CREATE TABLE preference_candidates (id TEXT PRIMARY KEY, example_id TEXT NOT NULL REFERENCES preference_examples(id) ON DELETE CASCADE, payload TEXT NOT NULL);
CREATE TABLE preference_comparisons (id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL REFERENCES preference_datasets(id) ON DELETE CASCADE, example_id TEXT NOT NULL REFERENCES preference_examples(id) ON DELETE CASCADE, candidate_a_id TEXT NOT NULL REFERENCES preference_candidates(id) ON DELETE CASCADE, candidate_b_id TEXT NOT NULL REFERENCES preference_candidates(id) ON DELETE CASCADE, status TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE preference_labels (id TEXT PRIMARY KEY, comparison_id TEXT NOT NULL UNIQUE REFERENCES preference_comparisons(id) ON DELETE CASCADE, revision INTEGER NOT NULL, payload TEXT NOT NULL);
CREATE INDEX preference_examples_dataset ON preference_examples(dataset_id);
CREATE INDEX preference_examples_source ON preference_examples(source_session_id);
CREATE INDEX preference_candidates_example ON preference_candidates(example_id);
CREATE INDEX preference_comparisons_dataset ON preference_comparisons(dataset_id,status);
PRAGMA user_version=2;
