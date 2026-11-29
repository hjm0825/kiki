export function ensureTeamTables(db){
 db.exec(`CREATE TABLE IF NOT EXISTS team_documents(id TEXT PRIMARY KEY,kind TEXT NOT NULL,entity TEXT NOT NULL,version INTEGER NOT NULL,created TEXT NOT NULL,body TEXT NOT NULL,digest TEXT NOT NULL,UNIQUE(kind,entity,version));
 CREATE INDEX IF NOT EXISTS team_document_entity ON team_documents(entity,kind,version);
 CREATE TABLE IF NOT EXISTS team_events(seq INTEGER PRIMARY KEY AUTOINCREMENT,run_id TEXT NOT NULL,task_id TEXT,kind TEXT NOT NULL,at TEXT NOT NULL,body TEXT NOT NULL);
 CREATE INDEX IF NOT EXISTS team_event_run ON team_events(run_id,seq);
 CREATE TRIGGER IF NOT EXISTS team_documents_immutable_update BEFORE UPDATE ON team_documents BEGIN SELECT RAISE(ABORT,'immutable document'); END;
 CREATE TRIGGER IF NOT EXISTS team_documents_immutable_delete BEFORE DELETE ON team_documents BEGIN SELECT RAISE(ABORT,'immutable document'); END;
 CREATE TRIGGER IF NOT EXISTS team_events_immutable_update BEFORE UPDATE ON team_events BEGIN SELECT RAISE(ABORT,'immutable event'); END;
 CREATE TRIGGER IF NOT EXISTS team_events_immutable_delete BEFORE DELETE ON team_events BEGIN SELECT RAISE(ABORT,'immutable event'); END;`);
}
