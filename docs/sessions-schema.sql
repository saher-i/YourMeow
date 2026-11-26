-- YourMeow session schema v1; initialized transactionally.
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
PRAGMA user_version=1;
