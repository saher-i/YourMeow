"""SQLite migration 1→2. Source session deletion removes derived content transitively."""

PREFERENCE_SCHEMA = """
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
"""
