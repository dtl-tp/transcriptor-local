import sqlite3
import json
import datetime
from contextlib import contextmanager
from pathlib import Path
from typing import List, Optional
from ...domain.models import Meeting, TranscriptSegment, MeetingMinutes, MeetingType, MeetingStatus
from ...domain.ports import MeetingRepositoryPort
from ...config import config


class SQLiteMeetingRepository(MeetingRepositoryPort):
    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = str(db_path or config.db_path)
        self._verify_and_repair_integrity()
        self._init_db()

    @contextmanager
    def _connection(self):
        """
        Context manager seguro para conexiones SQLite:
        - Abre con timeout suficiente para evitar bloqueos por antivirus o procesos concurrentes.
        - Activa WAL y synchronous=NORMAL para máxima confiabilidad.
        - Cierra la conexión SIEMPRE al salir (liberando file descriptors y bloqueos en disco).
        - Detecta corrupción en caliente y activa auto-recuperación sin tirar la aplicación.
        """
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA busy_timeout = 15000;")
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA synchronous = NORMAL;")
            yield conn
            conn.commit()
        except sqlite3.DatabaseError as e:
            try:
                conn.rollback()
            except Exception:
                pass
            if "malformed" in str(e).lower() or "corrupt" in str(e).lower():
                print(f"[SQLite Repository] Error de corrupción detectado en caliente: {e}")
                try:
                    conn.close()
                except Exception:
                    pass
                del conn
                import gc
                gc.collect()
                self._quarantine_and_reset_db()
                raise RuntimeError("La base de datos estaba dañada pero fue auto-recuperada exitosamente. Por favor reintenta la acción.") from e
            raise
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def _verify_and_repair_integrity(self) -> None:
        """
        Verifica la integridad de la base de datos (PRAGMA quick_check).
        Si el archivo está dañado (database disk image is malformed),
        lo aísla en una copia de respaldo y genera una base limpia.
        """
        db_file = Path(self.db_path)
        if not db_file.exists():
            return

        is_corrupt = False
        conn = None
        try:
            conn = sqlite3.connect(self.db_path, timeout=5.0)
            res = conn.execute("PRAGMA quick_check;").fetchall()
            if not res or res[0][0] != "ok":
                is_corrupt = True
                print(f"[SQLite Repository] Integridad fallida en {self.db_path}: {res}")
        except Exception as e:
            is_corrupt = True
            print(f"[SQLite Repository] Excepción al verificar integridad: {e}")
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass
                del conn
                import gc
                gc.collect()

        if is_corrupt:
            self._quarantine_and_reset_db()

    def _quarantine_and_reset_db(self) -> None:
        """Aísla los archivos corruptos (.db, -wal, -shm) y regenera el esquema limpio."""
        import gc
        import time
        gc.collect()

        db_file = Path(self.db_path)
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        corrupt_backup = db_file.parent / f"{db_file.name}.corrupt_{ts}"
        print(f"[SQLite Repository] ¡ALERTA! Aislando base de datos corrupta en: {corrupt_backup.name}")

        for ext in ["-wal", "-shm", ""]:
            f = Path(f"{self.db_path}{ext}")
            if f.exists():
                for attempt in range(5):
                    try:
                        if ext == "":
                            f.rename(corrupt_backup)
                        else:
                            f.unlink()
                        break
                    except Exception as e:
                        time.sleep(0.15)
                        gc.collect()
                        if attempt == 4:
                            print(f"[SQLite Repository] Error al remover archivo {f}: {e}")
                            if ext == "":
                                try:
                                    with open(f, "wb") as empty_f:
                                        empty_f.write(b"")
                                except Exception:
                                    pass

        self._init_db()
        self._rebuild_from_disk_exports_if_empty()
        print("[SQLite Repository] Base de datos regenerada y sincronizada exitosamente.")

    def _rebuild_from_disk_exports_if_empty(self) -> None:
        """
        Reconstruye automáticamente el historial en la base de datos a partir
        de las actas Markdown guardadas en data/minutes/.
        """
        try:
            with self._connection() as conn:
                count = conn.execute("SELECT count(*) FROM meetings;").fetchone()[0]
                if count > 0:
                    return

                minutes_dir = config.minutes_dir
                if not minutes_dir.exists():
                    return

                rebuilt = 0
                for md_file in sorted(minutes_dir.glob("*_acta.md")):
                    try:
                        content = md_file.read_text(encoding="utf-8", errors="replace")
                        title = md_file.stem.replace("_acta", "")
                        started = datetime.datetime.fromtimestamp(md_file.stat().st_ctime)
                        meeting_type = "virtual"

                        for line in content.splitlines():
                            if line.startswith("# Acta de Reunión:"):
                                title = line.replace("# Acta de Reunión:", "").strip()
                            elif line.startswith("- **Fecha:**"):
                                d_str = line.replace("- **Fecha:**", "").strip()
                                try:
                                    started = datetime.datetime.strptime(d_str, "%Y-%m-%d %H:%M")
                                except Exception:
                                    pass
                            elif line.startswith("- **Tipo:**"):
                                meeting_type = line.replace("- **Tipo:**", "").strip()

                        meeting_id = f"rec_{int(md_file.stat().st_mtime)}_{rebuilt}"
                        started_str = started.isoformat()

                        full_transcript = ""
                        txt_candidates = list(config.transcripts_dir.glob(f"{md_file.stem.replace('_acta', '')}*.txt"))
                        if txt_candidates:
                            try:
                                full_transcript = txt_candidates[0].read_text(encoding="utf-8", errors="replace")
                            except Exception:
                                pass

                        conn.execute("""
                        INSERT INTO meetings (
                            id, title, meeting_type, status, started_at, ended_at,
                            duration_seconds, raw_minutes_markdown, is_favorite
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0);
                        """, (
                            meeting_id, title, meeting_type, MeetingStatus.COMPLETED.value,
                            started_str, started_str, 0, content
                        ))

                        conn.execute("""
                        INSERT INTO meetings_fts (meeting_id, title, scratchpad_notes, raw_minutes_markdown, transcript_text)
                        VALUES (?, ?, '', ?, ?);
                        """, (meeting_id, title, content, full_transcript))
                        rebuilt += 1
                    except Exception as fe:
                        print(f"[SQLite Repository] Error recuperando {md_file.name}: {fe}")

                if rebuilt > 0:
                    print(f"[SQLite Repository] Se restauraron {rebuilt} reuniones anteriores desde las actas en disco.")
        except Exception as e:
            print(f"[SQLite Repository] Error en auto-sincronización desde disco: {e}")

    def _init_db(self) -> None:
        with self._connection() as conn:
            conn.executescript("""
            CREATE TABLE IF NOT EXISTS meetings (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                meeting_type TEXT NOT NULL,
                status TEXT NOT NULL,
                started_at TEXT NOT NULL,
                ended_at TEXT,
                duration_seconds INTEGER DEFAULT 0,
                audio_file_path TEXT,
                scratchpad_notes TEXT DEFAULT '',
                executive_summary TEXT DEFAULT '[]',
                key_decisions TEXT DEFAULT '[]',
                action_items TEXT DEFAULT '[]',
                topics_discussed TEXT DEFAULT '[]',
                raw_minutes_markdown TEXT DEFAULT '',
                is_favorite INTEGER DEFAULT 0,
                created_at TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS transcript_segments (
                id TEXT PRIMARY KEY,
                meeting_id TEXT NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
                speaker_channel INTEGER NOT NULL DEFAULT 0,
                speaker_label TEXT NOT NULL,
                start_sec REAL NOT NULL,
                end_sec REAL NOT NULL,
                text TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_segments_meeting ON transcript_segments(meeting_id, start_sec);

            -- Virtual Table for Instant Offline Full-Text Search (FTS5)
            CREATE VIRTUAL TABLE IF NOT EXISTS meetings_fts USING fts5(
                meeting_id UNINDEXED,
                title,
                scratchpad_notes,
                raw_minutes_markdown,
                transcript_text,
                tokenize = 'porter unicode61'
            );
            """)

    def save(self, meeting: Meeting) -> None:
        with self._connection() as conn:
            exec_summary_json = json.dumps(meeting.minutes.executive_summary if meeting.minutes else [])
            decisions_json = json.dumps(meeting.minutes.key_decisions if meeting.minutes else [])
            actions_json = json.dumps(meeting.minutes.action_items if meeting.minutes else [])
            topics_json = json.dumps(meeting.minutes.topics_discussed if meeting.minutes else [])
            raw_minutes = meeting.minutes.raw_markdown if meeting.minutes else ""

            started_str = meeting.started_at.isoformat() if meeting.started_at else datetime.datetime.now().isoformat()
            ended_str = meeting.ended_at.isoformat() if meeting.ended_at else None

            conn.execute("""
            INSERT INTO meetings (
                id, title, meeting_type, status, started_at, ended_at,
                duration_seconds, audio_file_path, scratchpad_notes,
                executive_summary, key_decisions, action_items, topics_discussed,
                raw_minutes_markdown, is_favorite
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                title = excluded.title,
                status = excluded.status,
                ended_at = excluded.ended_at,
                duration_seconds = excluded.duration_seconds,
                audio_file_path = excluded.audio_file_path,
                scratchpad_notes = excluded.scratchpad_notes,
                executive_summary = excluded.executive_summary,
                key_decisions = excluded.key_decisions,
                action_items = excluded.action_items,
                topics_discussed = excluded.topics_discussed,
                raw_minutes_markdown = excluded.raw_minutes_markdown,
                is_favorite = excluded.is_favorite;
            """, (
                meeting.id, meeting.title, meeting.meeting_type.value, meeting.status.value,
                started_str, ended_str, meeting.duration_seconds, meeting.audio_file_path,
                meeting.scratchpad_notes, exec_summary_json, decisions_json, actions_json,
                topics_json, raw_minutes, 1 if meeting.is_favorite else 0
            ))

            # Guardar segmentos de transcripción
            if meeting.segments:
                conn.execute("DELETE FROM transcript_segments WHERE meeting_id = ?;", (meeting.id,))
                conn.executemany("""
                INSERT INTO transcript_segments (
                    id, meeting_id, speaker_channel, speaker_label, start_sec, end_sec, text
                ) VALUES (?, ?, ?, ?, ?, ?, ?);
                """, [
                    (s.id, meeting.id, s.speaker_channel, s.speaker_label, s.start_sec, s.end_sec, s.text)
                    for s in meeting.segments
                ])

            # Actualizar índice FTS5
            full_transcript = meeting.full_verbatim_transcript
            conn.execute("DELETE FROM meetings_fts WHERE meeting_id = ?;", (meeting.id,))
            conn.execute("""
            INSERT INTO meetings_fts (meeting_id, title, scratchpad_notes, raw_minutes_markdown, transcript_text)
            VALUES (?, ?, ?, ?, ?);
            """, (meeting.id, meeting.title, meeting.scratchpad_notes, raw_minutes, full_transcript))

        # Escribir archivos de exportación en disco para acceso directo del usuario
        self._export_files(meeting)

    def _export_files(self, meeting: Meeting) -> None:
        """Exporta copias limpias de acta y transcripción a data/ para el usuario."""
        try:
            safe_id = meeting.id[:8]
            clean_title = "".join(c for c in meeting.title if c.isalnum() or c in (" ", "-", "_")).strip() or "reunion"
            filename_base = f"{clean_title}_{safe_id}"

            # 1. Transcripción original completa con oradores (TXT y Markdown)
            transcript_txt = config.transcripts_dir / f"{filename_base}_transcripcion.txt"
            with open(transcript_txt, "w", encoding="utf-8") as f:
                f.write(f"REUNIÓN: {meeting.title}\n")
                f.write(f"FECHA: {meeting.started_at.strftime('%Y-%m-%d %H:%M')}\n")
                f.write(f"DURACIÓN: {meeting.duration_seconds} segundos\n")
                f.write("=" * 60 + "\n\n")
                f.write(meeting.full_verbatim_transcript)

            transcript_md = config.transcripts_dir / f"{filename_base}_transcripcion.md"
            with open(transcript_md, "w", encoding="utf-8") as f:
                f.write(meeting.full_markdown_transcript)

            # 2. Acta de reunión en Markdown
            if meeting.minutes and meeting.minutes.raw_markdown:
                minutes_md = config.minutes_dir / f"{filename_base}_acta.md"
                with open(minutes_md, "w", encoding="utf-8") as f:
                    f.write(f"# Acta de Reunión: {meeting.title}\n\n")
                    f.write(f"- **Fecha:** {meeting.started_at.strftime('%Y-%m-%d %H:%M')}\n")
                    f.write(f"- **Tipo:** {meeting.meeting_type.value}\n")
                    f.write(f"- **Transcripción de referencia:** `{transcript_txt.name}`\n\n")
                    f.write(meeting.minutes.raw_markdown)
        except Exception as e:
            print(f"[Storage] Error exportando archivos de texto: {e}")

    def get_by_id(self, meeting_id: str) -> Optional[Meeting]:
        with self._connection() as conn:
            row = conn.execute("SELECT * FROM meetings WHERE id = ?;", (meeting_id,)).fetchone()
            if not row:
                return None

            segments_rows = conn.execute(
                "SELECT * FROM transcript_segments WHERE meeting_id = ? ORDER BY start_sec ASC;",
                (meeting_id,)
            ).fetchall()

            segments = [
                TranscriptSegment(
                    id=s["id"],
                    meeting_id=s["meeting_id"],
                    speaker_channel=s["speaker_channel"],
                    speaker_label=s["speaker_label"],
                    start_sec=s["start_sec"],
                    end_sec=s["end_sec"],
                    text=s["text"]
                )
                for s in segments_rows
            ]

            minutes = MeetingMinutes(
                executive_summary=json.loads(row["executive_summary"] or "[]"),
                key_decisions=json.loads(row["key_decisions"] or "[]"),
                action_items=json.loads(row["action_items"] or "[]"),
                topics_discussed=json.loads(row["topics_discussed"] or "[]"),
                raw_markdown=row["raw_minutes_markdown"] or ""
            )

            started = datetime.datetime.fromisoformat(row["started_at"])
            ended = datetime.datetime.fromisoformat(row["ended_at"]) if row["ended_at"] else None

            return Meeting(
                id=row["id"],
                title=row["title"],
                meeting_type=MeetingType(row["meeting_type"]),
                status=MeetingStatus(row["status"]),
                started_at=started,
                ended_at=ended,
                duration_seconds=row["duration_seconds"] or 0,
                audio_file_path=row["audio_file_path"],
                scratchpad_notes=row["scratchpad_notes"] or "",
                minutes=minutes,
                segments=segments,
                is_favorite=bool(row["is_favorite"])
            )

    def list_all(self, limit: int = 50) -> List[Meeting]:
        with self._connection() as conn:
            rows = conn.execute(
                "SELECT id, title, meeting_type, status, started_at, duration_seconds, is_favorite "
                "FROM meetings ORDER BY started_at DESC LIMIT ?;",
                (limit,)
            ).fetchall()

            result = []
            for r in rows:
                result.append(Meeting(
                    id=r["id"],
                    title=r["title"],
                    meeting_type=MeetingType(r["meeting_type"]),
                    status=MeetingStatus(r["status"]),
                    started_at=datetime.datetime.fromisoformat(r["started_at"]),
                    duration_seconds=r["duration_seconds"] or 0,
                    is_favorite=bool(r["is_favorite"])
                ))
            return result

    def search(self, query: str) -> List[Meeting]:
        if not query.strip():
            return self.list_all()

        with self._connection() as conn:
            # FTS5 match query
            match_query = query.replace("'", "''") + "*"
            rows = conn.execute("""
            SELECT m.* FROM meetings m
            JOIN meetings_fts fts ON m.id = fts.meeting_id
            WHERE meetings_fts MATCH ?
            ORDER BY rank
            LIMIT 30;
            """, (match_query,)).fetchall()

            result = []
            for r in rows:
                result.append(self.get_by_id(r["id"]))
            return [m for m in result if m is not None]

    def delete(self, meeting_id: str) -> None:
        with self._connection() as conn:
            conn.execute("DELETE FROM meetings WHERE id = ?;", (meeting_id,))
            conn.execute("DELETE FROM meetings_fts WHERE meeting_id = ?;", (meeting_id,))
