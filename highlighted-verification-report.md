# Smart Attendance & Security System — Highlighted Content Verification Report

**Audit date:** 2026-11-25  
**Auditor:** Automated evidence-based code audit  
**Paper file:** `paper0.1.docx` (read-only; not modified)  
**Repository root:** `c:\Users\Manasa\smart-attendance-security-system`

---

## 1. Executive Summary

This report audits every yellow-highlighted technical and implementation claim in `paper0.1.docx` against the actual source code, configuration, migrations, and test suite of the Smart Attendance & Security System.

**Key findings:**

| Category | Finding |
|---|---|
| Model pack | The application loads **buffalo_s** (not buffalo_l). The .env, model_registry.py, and config.py all confirm this. Any paper claim of buffalo_l is **incorrect**. |
| Security pipeline recognizer | The `SecurityVisionPipeline` uses a **legacy histogram-based** `FaceRecognizer`, not ArcFace. Only the `VisionPipeline` (attendance) uses ArcFace embeddings via pgvector. |
| Embedding dim | 512-d, L2-normalised float32, confirmed by `embedder.py` assertions. |
| Detector | SCRFD (via InsightFace `FaceAnalysis.app.get()`). A legacy `FaceDetector` using Haar Cascade also exists but is **not used** in production paths. |
| Tracking | Two separate trackers: `SimpleTracker` (IoU, attendance) and `SecurityTracker` (centroid distance, security). Neither implements "Nmin=5 / ρ=0.6" logic. |
| Attendance | `INSERT ON CONFLICT DO NOTHING` with unique constraint `(student_id, attendance_date, session_label)`. Session labels are **free-text strings**, not stable IDs. No subject/faculty/room mapping. |
| Redis | Declared in `docker-compose.yml` under a profile; listed in `requirements.txt`. **Not used** by any application code found in the codebase. |
| Auth | Argon2id confirmed, JWT expiry = 30 min (config `jwt_expire_minutes`), token revocation via `revoked_tokens` DB table confirmed. |
| Experimental results | **None measured.** No evaluation dataset, ground-truth annotations, or measurement logs exist in the repository. All metrics claimed in the paper are NOT MEASURED. |
| References [34]–[37] | Verified from authoritative sources; metadata provided in Section 9. |

---

## 2. Verification Table

### A. Model and Hardware

| Item | Paper Claim | Evidence | Status |
|---|---|---|---|
| InsightFace model pack | buffalo_l (inferred) | `.env` line 46: `INSIGHTFACE_MODEL_NAME=buffalo_s`; `config.py` default `buffalo_s`; `model_registry.py` reads env var, defaults `buffalo_s`. | **VERIFIED — buffalo_s** |
| Detector model | SCRFD (InsightFace) | `detector.py` docstring: *"wraps InsightFace SCRFD detection"*; `detect_faces()` calls `registry.get()` → `FaceAnalysis.app.get(frame)` | **VERIFIED — SCRFD via InsightFace** |
| ArcFace recognizer model | w600k_r50 (ArcFace) | `embedder.py` docstring: *"ArcFace w600k_r50 embedding generation"*; `face_service.py` and `face.py` both pass `model_version="w600k_r50"` to `face_repo.add_embeddings()` | **VERIFIED — w600k_r50 ArcFace** |
| Model version metadata | Stored in DB | `face_embeddings` table: columns `model_name`, `model_version` with defaults `'buffalo_l'` and `'w600k_r50'` respectively (migration `0001_initial.py` lines 206-207). **Note: DB default says buffalo_l but runtime uses buffalo_s** — a contradiction in the codebase itself. | **PARTIALLY VERIFIED — schema has buffalo_l default; runtime uses buffalo_s** |
| ONNX Runtime version | ≥1.17, <1.20 | `requirements.txt` line 51: `onnxruntime>=1.17.0,<1.20.0` | **VERIFIED (range only; exact installed version not queryable in sandbox)** |
| Active ONNX provider | CPUExecutionProvider | `.env` line 44: `ONNX_PROVIDER=CPUExecutionProvider`; `model_registry.py` line 116 reads env, defaults CPU | **VERIFIED — CPU-only** |
| Shared model registry | Yes — singleton | `model_registry.py` implements double-checked locking singleton; both `detect_faces()` and `embed_face()` call `ModelRegistry.instance()` | **VERIFIED** |
| CPU | Unknown | `Get-CimInstance` returned access denied in sandbox; `.python-version` = 3.11 | **MANUAL CONFIRMATION REQUIRED** |
| RAM | Unknown | Same as above | **MANUAL CONFIRMATION REQUIRED** |
| GPU | None for inference | `DEVICE=cpu`, `ONNX_PROVIDER=CPUExecutionProvider`; `model_registry.py` line 138: `app.prepare(ctx_id=-1, ...)` (ctx_id=-1 = CPU in InsightFace) | **VERIFIED — CPU-only inference** |

---

### B. Camera Acquisition

| Item | Paper Claim | Evidence | Status |
|---|---|---|---|
| Supported input types | Webcam, RTSP, video files | DB migration `chk_cameras_source_type` constraint: `IN ('WEBCAM', 'VIDEO_FILE', 'RTSP')`; `cameras.py` schema lists same three types | **VERIFIED (schema level)** |
| Webcam implementation | cv2.VideoCapture | `webcam.py` class `WebcamSource`, uses `cv2.VideoCapture` with DSHOW on Windows | **VERIFIED** |
| RTSP / video file source | Declared but no implementation file found | No `rtsp.py` or `video_file.py` source class found in `backend/app/cameras/`. Camera manager only instantiates `WebcamSource`. | **NOT IMPLEMENTED (RTSP/video file classes absent)** |
| Frame sampling interval Δ | Every Nth frame | `config.py` line 64: `process_every_n_frames: int = 3`; `worker.py` line 181: `if frame_count % self._process_every == 0`. `.env.example` also shows `FRAME_SAMPLE_INTERVAL=5` (read but not used by worker — worker uses `process_every_n_frames=3`). | **VERIFIED — process every 3rd frame** |
| Queue size / back-pressure | Queue size = 1, drop old | `worker.py` line 78: `queue.Queue(maxsize=1)`; reader loop drops stale frame before inserting new one | **VERIFIED — bounded queue, maxsize=1** |
| Automatic reconnect | None found | `worker.py` reader loop does `time.sleep(0.01)` on read failure but does not attempt to reopen/reconnect the camera. | **NOT IMPLEMENTED** |
| Multi-camera operation | Claimed scalable | `camera_manager.py` stores `{camera_id: worker}` dict; can spawn multiple workers. However all tests use mocks (`test_webcam_mock.py`, `test_worker_mock.py`) and no real multi-camera test exists. | **PARTIALLY IMPLEMENTED — architecture supports multiple workers; no real multi-camera test** |
| Single shared model instance | Yes | `ModelRegistry` singleton shared across all workers | **VERIFIED** |

---

### C. Detection and Quality Filtering

| Item | Paper Claim | Evidence | Status |
|---|---|---|---|
| Detector architecture | SCRFD | `detector.py` line 2 docstring; `detect_faces()` calls `app.get(frame)` from InsightFace FaceAnalysis | **VERIFIED — SCRFD** |
| Bounding-box output | [x1,y1,x2,y2] | `detector.py` `DetectedFace.bbox: List[int]`, bbox_raw is `[x1, y1, x2, y2]` from `face.bbox.astype(int).tolist()` | **VERIFIED** |
| Landmark output | 5-point keypoints | `detector.py` line 123: `kps = face.kps if hasattr(face, "kps") ...`; `DetectedFace.landmarks` stores `kps` (5-point) | **VERIFIED — 5-point landmarks stored** |
| Confidence threshold (det_threshold) | 0.5 | `detector.py` line 81: `float(os.environ.get("DET_THRESHOLD", "0.5"))`; `config.py` line 51: `det_threshold: float = 0.5` | **VERIFIED — 0.5** |
| Minimum face width (min_face_pixels) | 80 px | `detector.py` line 83: `int(os.environ.get("MIN_FACE_PIXELS", "80"))`; `config.py` line 52: `min_face_pixels: int = 80` | **VERIFIED — 80 px** |
| Laplacian sharpness threshold | 60.0 | `preprocess.py` line 13: `BLUR_MIN_LAPLACIAN = 60.0` | **VERIFIED — 60.0** |
| Brightness min | 40.0 | `preprocess.py` line 14: `BRIGHTNESS_MIN = 40.0` | **VERIFIED — 40.0** |
| Brightness max | 220.0 | `preprocess.py` line 15: `BRIGHTNESS_MAX = 220.0` | **VERIFIED — 220.0** |
| Enrollment image min side | 240 px | `preprocess.py` line 12: `MIN_IMAGE_SIDE = 240` | **VERIFIED — 240 px** |
| Enrollment image max file size | 5 MB | `image_io.py` line 11: `MAX_UPLOAD_BYTES = 5 * 1024 * 1024` | **VERIFIED — 5 MB** |
| Max image dimension | 4096 px | `image_io.py` line 12: `MAX_IMAGE_DIM = 4096` | **VERIFIED — 4096 px** |
| CLAHE implementation | Present but OFF | `preprocess.py` `apply_optional_preprocessing()` supports CLAHE; `enable_clahe=False` by default. No call site enables it in the production pipeline. | **PARTIALLY VERIFIED — CLAHE code present but disabled** |
| Face alignment | InsightFace internal | Face alignment (affine warp to 112×112 canonical template) is performed internally by InsightFace's ArcFace recognition module. The application passes the raw frame + InsightFace face object; the library handles alignment. | **VERIFIED (InsightFace internal alignment)** |

---

### D. Embedding Generation

| Item | Paper Claim | Evidence | Status |
|---|---|---|---|
| Model used | ArcFace R50 / w600k_r50 | `embedder.py` docstring: *"ArcFace w600k_r50 embedding generation"*. ResNet-50 backbone confirmed by model name. | **VERIFIED** |
| Embedding dimensionality | 512-d | `embedder.py` line 27: `EMBEDDING_DIM = 512`; `EmbeddingResult.__post_init__` asserts `shape == (512,)` | **VERIFIED — 512-d** |
| L2 normalization | Yes | `embedder.py` lines 134-138: re-normalises to unit norm; assertion `abs(norm - 1.0) < 1e-3` enforced | **VERIFIED** |
| Alignment to 112×112 | InsightFace internal | InsightFace's recognition module performs affine alignment to 112×112 internally before computing `normed_embedding` | **VERIFIED (library internal)** |
| Same model for enrollment and recognition | Yes | Both enrollment (`face_service.py`) and live recognition (`pipeline.py`) use `ModelRegistry.instance()` → same singleton FaceAnalysis | **VERIFIED** |
| Blacklist embeddings same model | Mixed — INCOMPATIBLE | `face_repo.add_embeddings()` stores ArcFace 512-d vectors for both students and blacklist. However, `SecurityVisionPipeline` uses legacy `FaceRecognizer` (histogram) with `embedding_json` from `get_blacklist()`. `session.py` `_blacklist_to_dict()` explicitly sets `embedding_json: None` with comment: *"ArcFace vectors live in face_embeddings… legacy FaceRecognizer.identify() checks this key; returning None causes it to skip the cosine comparison"* | **CONTRADICTION — Security pipeline cannot match blacklist faces; histogram approach is incompatible with ArcFace storage** |
| Enrollment images required | Min 5; target 30 | `config.py` lines 85-86: `face_samples_required: int = 30`, `face_min_samples: int = 5`; `face_service.py` line 43 enforces min | **VERIFIED — min 5, target 30** |
| Legacy histogram recognizer | Present and active in Security | `recognizer.py` lines 38-144: `FaceRecognizer.extract_embedding()` computes 16-block grayscale histogram (512-d). Used by `SecurityVisionPipeline`. **This is NOT ArcFace.** | **VERIFIED — legacy histogram recognizer is active in SecurityVisionPipeline** |

---

### E. Open-Set Identification

| Item | Paper Claim | Evidence | Status |
|---|---|---|---|
| Student gallery search | Via pgvector | `face_repo.py` `nearest()`: cosine distance query on `face_embeddings` WHERE `is_active=true` | **VERIFIED** |
| Blacklist gallery search (Attendance) | Via pgvector | `face_embeddings` has `blacklist_entry_id` FK; `nearest()` returns `(student_id, blacklist_entry_id, similarity)` for both | **VERIFIED** |
| Blacklist gallery search (Security) | NOT via pgvector | `SecurityVisionPipeline` → `FaceRecognizer.identify()` → `get_blacklist()` returns `embedding_json=None`. No blacklist match occurs. | **NOT IMPLEMENTED in Security pipeline** |
| PostgreSQL + pgvector | Yes | `docker-compose.yml` image: `pgvector/pgvector:pg16`; migration creates `vector` extension; `face_embeddings.embedding` column is `VECTOR(dim=512)` | **VERIFIED** |
| HNSW index | Yes | Migration `0001_initial.py` line 218: `idx_face_embeddings_hnsw` with `postgresql_using='hnsw'`, `m=16`, `ef_construction=64`, `postgresql_ops={'embedding': 'vector_cosine_ops'}` | **VERIFIED — HNSW, m=16, ef_construction=64, cosine** |
| HNSW ef_search | 40 | `face_repo.py` line 21: `HNSW_EF_SEARCH = 40`; set via `SET LOCAL hnsw.ef_search = 40` | **VERIFIED — ef_search=40** |
| Exact vs approximate search | HNSW (approximate) | The `<=>` operator uses the HNSW index for ANN search | **VERIFIED — approximate** |
| Cosine similarity | 1 − cosine_distance | `face_repo.py` line 107: `1 - (embedding <=> CAST(:q AS vector)) AS similarity` | **VERIFIED** |
| Accept threshold | 0.50 | `config.py` line 59: `recognition_threshold: float = 0.50`; `pipeline.py` line 47 default `threshold=0.50` | **VERIFIED — 0.50** |
| Margin (ambiguity gap) | 0.05 | `config.py` line 60: `recognition_margin: float = 0.05`; `recognizer.py` `decide()` parameter `margin: float = 0.05` | **VERIFIED — 0.05** |
| Blacklist precedence over students | Yes in Attendance | `recognizer.py` `decide()` returns the highest-similarity candidate regardless of type; `IdentityCandidate.kind` returns "BLACKLISTED" if `blacklist_entry_id is not None`. Blacklist wins if its similarity is highest. | **VERIFIED** |
| Unknown-person classification | Below threshold → UNKNOWN | `recognizer.py` `decide()`: if `best.similarity < threshold` → return `False, "UNKNOWN", None` | **VERIFIED** |
| Uncertain/ambiguous region | Yes — margin check | `recognizer.py` lines 229-241: if gap between top-2 different identities < margin → UNKNOWN | **VERIFIED** |
| Unknown persons described as threats | Should NOT be | `security_alerts` table CHECK: `alert_type IN ('UNKNOWN_PERSON', 'BLACKLISTED_PERSON', 'CAMERA_OFFLINE')`. `pipeline.py` line 265: `alert_type = "UNKNOWN_PERSON"` with severity `"MEDIUM"`. Blacklisted = `"CRITICAL"`. Unknown ≠ threat, but `is_suspicious=True` for UNKNOWN (line 142 in recognizer.py). Paper must not equate UNKNOWN with threat/blacklisted. | **PARTIALLY VERIFIED — UNKNOWN flagged as suspicious (MEDIUM) but kept distinct from BLACKLISTED_PERSON (CRITICAL)** |
| Top-k nearest neighbours | 5 | `config.py` line 61: `top_k: int = 5`; `pipeline.py` line 48; `face_repo.nearest()` parameter `k=5` | **VERIFIED — k=5** |
| Thresholds calibrated or defaults? | Defaults, uncalibrated | Thresholds (0.50, 0.05) are hardcoded/default values. No calibration experiment or ROC/DET curve exists in the codebase. | **UNVERIFIED (calibration) — values are defaults, not experimentally tuned** |

---

### F. Tracking and Temporal Validation

| Item | Paper Claim | Evidence | Status |
|---|---|---|---|
| Attendance tracker algorithm | IoU-based | `tracker.py` `SimpleTracker`: IoU-based association, `IOU_MIN = 0.3`, `TRACK_TIMEOUT_SECONDS = 1.5` | **VERIFIED** |
| Security tracker algorithm | Centroid distance | `tracker.py` `SecurityTracker`: centroid distance ≤ `max_distance=100.0`, max disappeared = 2.0 s | **VERIFIED** |
| Track IDs | Per-process sequential, not camera-local | `SimpleTracker` IDs are `T{n:04d}` sequence; `SecurityTracker` IDs are `trk-{n}`. Both are process-local sequential counters. No camera ID embedded. | **VERIFIED — process-local sequential IDs** |
| Observation accumulation | consecutive_count | `AttendanceTrack.consecutive_count` incremented on matching identity | **VERIFIED** |
| Confirmation criterion (Attendance) | N consecutive same-identity frames | `SimpleTracker.__init__` default `confirm_frames=3`; `config.py` line 65: `confirm_frames: int = 3`. Track confirmed when `consecutive_count >= confirm_frames`. | **VERIFIED — confirm_frames = 3** |
| Nmin = 5 as stated in paper | NOT FOUND | `confirm_frames = 3`, not 5. No variable named `Nmin` or value 5 for this purpose exists. | **CONTRADICTION — paper says Nmin=5; code enforces 3** |
| Agreement ratio ρ = 0.6 | NOT FOUND | No agreement ratio variable anywhere. The tracker counts only consecutive identical decisions, not a majority ratio. | **NOT IMPLEMENTED — no ρ parameter** |
| Mean similarity requirement | None | No mean similarity check in tracker or attendance service | **NOT IMPLEMENTED** |
| Uncertain observation handling | No special handling | UNKNOWN faces do not increment confirmed count for student identity; attendance service skips `kind != "STUDENT"`. | **VERIFIED (implicit)** |
| Track expiry (Attendance) | 1.5 s | `tracker.py` line 21: `TRACK_TIMEOUT_SECONDS = 1.5` | **VERIFIED — 1.5 s** |
| Track expiry (Security) | 2.0 s | `SecurityTracker.__init__` `max_disappeared_seconds=2.0` | **VERIFIED — 2.0 s** |
| Attendance delayed until confirmed | Yes | `worker.py` line 189: `if confirmed:` before calling `cb(track_id, result, self.camera_id)` | **VERIFIED** |

---

### G. Attendance and Session Binding

| Item | Paper Claim | Evidence | Status |
|---|---|---|---|
| Active session detection | Free-text session label | `config.py` line 74: `attendance_session_label: str = "DEFAULT"`. Sessions use string labels, not structured session IDs. Camera worker started with optional `session_label` param. | **VERIFIED — free-text label "DEFAULT"** |
| Subject/faculty/room mapping | None | `attendance_records` table has no subject, faculty, or room columns. Only `camera_id`, `session_label`, `student_id`. | **NOT IMPLEMENTED** |
| Session eligibility check | Student must be ACTIVE | `attendance_service.py` lines 89-93: `db.get(Student, student_uuid)` checks `student.is_active`. | **VERIFIED** |
| Grace period | Not found | No `grace_period` or `late_window` variable. `ATTENDANCE_LATE_AFTER` sets LATE status after a configured time, but does not gate attendance within a window. | **NOT IMPLEMENTED** |
| DB uniqueness constraint | Yes | Migration `0001_initial.py` line 168: `UniqueConstraint('student_id', 'attendance_date', 'session_label', name='uq_attendance_student_date_session')` | **VERIFIED** |
| INSERT ON CONFLICT | DO NOTHING | `attendance_service.py` line 105: `ON CONFLICT (student_id, attendance_date, session_label) DO NOTHING` | **VERIFIED** |
| Cooldown (in-memory) | 300 s | `config.py` line 73: `attendance_cooldown_seconds: int = 300` | **VERIFIED — 300 s** |
| Cooldown (deduplication) | 1800 s | `config.py` line 76: `deduplication_cooldown_seconds: int = 1800` | **VERIFIED — 1800 s** |
| Students not in session prevented | Partial | Only check is `student.is_active`. No enrollment-to-session mapping prevents an active student from getting attendance in a session they are not enrolled in. | **PARTIALLY IMPLEMENTED — active check only** |
| LATE status | Configurable | `config.py` line 75: `attendance_late_after: str = ""`; `attendance_service.py` lines 75-82: applies LATE if current time > configured threshold | **VERIFIED** |

---

### H. Unknown Events and Blacklist Alerts

| Item | Paper Claim | Evidence | Status |
|---|---|---|---|
| Unknown-person event generation | Yes | `detection_service.py`: inserts `detection_events` row for UNKNOWN kind with per-track cooldown | **VERIFIED** |
| Unknown event cooldown | 30 s | `config.py` line 79: `unknown_event_cooldown_seconds: int = 30` | **VERIFIED — 30 s** |
| Minimum unknown observations before alert | None enforced | `SecurityVisionPipeline` generates alert immediately after 10 s deduplication window; no minimum observation count. | **NOT IMPLEMENTED** |
| Blacklist alert generation | Yes | `pipeline.py` lines 261-293: if `kind == "BLACKLISTED"` → `upsert_security_alert(alert_type="BLACKLISTED_PERSON", severity="CRITICAL", ...)` | **VERIFIED** |
| Unknown person alert | Yes | `pipeline.py` lines 261-273: if `kind == "UNKNOWN"` → `alert_type="UNKNOWN_PERSON"`, `severity="MEDIUM"` | **VERIFIED** |
| Alert severity | CRITICAL (blacklisted), MEDIUM (unknown) | `pipeline.py` lines 268-272 | **VERIFIED** |
| Deduplication key | `{alert_type}:{camera_id}:{person_name}` | `pipeline.py` line 274: `dedup_key = f"{alert_type}:{camera_id}:{name}"` | **VERIFIED** |
| Deduplication window (in-memory) | 10 s | `pipeline.py` line 281: `if now_ts - last_time >= 10.0`; `config.py` line 95: `alert_dedup_window_seconds: int = 10` | **VERIFIED — 10 s** |
| DB-level deduplication | Partial index on dedup_key | Migration line 256: `idx_alerts_unresolved_dedup` — UNIQUE on `dedup_key` WHERE `status <> 'RESOLVED'`; upsert in `session.py` uses `ON CONFLICT (dedup_key) WHERE status <> 'RESOLVED'` | **VERIFIED** |
| Occurrence count updates | Yes | `session.py` line 351: `occurrence_count = security_alerts.occurrence_count + 1` on conflict | **VERIFIED** |
| Alert lifecycle | NEW → ACKNOWLEDGED → RESOLVED | `security_alerts.status` CHECK `IN ('NEW', 'ACKNOWLEDGED', 'RESOLVED')`; `acknowledge_alert()` and `resolve_alert()` in `session.py` | **VERIFIED** |
| Actor audit logging for alerts | Absent for alert ACK/resolve | `alerts.py` router calls `security_service.acknowledge()` / `resolve()` with no actor info. No audit log written for alert state changes. | **NOT IMPLEMENTED — no actor audit for alert lifecycle** |
| Human-review workflow | Manual ACK/resolve via API | `/alerts/{id}/acknowledge` and `/alerts/{id}/resolve` endpoints exist but have no authentication dependency — no `require_role()` applied. | **PARTIALLY IMPLEMENTED — endpoints exist; no RBAC on alert endpoints** |

---

### I. Redis and Deployment

| Item | Paper Claim | Evidence | Status |
|---|---|---|---|
| Redis in Docker Compose | Yes, but profile-gated | `docker-compose.yml` lines 45-59: Redis 7-alpine, `profiles: ["redis"]`. Comment: *"Redis is NOT started by default."* | **VERIFIED — present but optional** |
| Redis used by application | No | Searched all Python source files. Redis is in `requirements.txt` (line 22) and `.env` has `REDIS_URL`, but no application code imports or uses `redis`. | **NOT IMPLEMENTED — declared but unused** |
| PostgreSQL image | pgvector/pgvector:pg16 | `docker-compose.yml` line 18: `image: pgvector/pgvector:pg16` | **VERIFIED — PostgreSQL 16** |
| pgvector version | ≥0.2.5, <0.4.0 | `requirements.txt` line 19: `pgvector>=0.2.5,<0.4.0` | **VERIFIED (range; exact installed version unqueryable in sandbox)** |
| Backend/dashboard in Compose | Not present | `docker-compose.yml` has only `db` and `redis` services. Comment line 6: *"backend / dashboard / video_processor services are added in Phase 36."* | **NOT IMPLEMENTED — backend not containerised yet** |
| Alembic migrations | 1 migration present | `backend/alembic/versions/0001_initial.py` creates all 11 tables | **VERIFIED** |

---

### J. Authentication and Role Permissions

| Item | Paper Claim | Evidence | Status |
|---|---|---|---|
| Argon2id password hashing | Yes | `security.py` lines 15-20: `PasswordHasher(time_cost=2, memory_cost=65536, parallelism=1, hash_len=32)` using `argon2-cffi` library | **VERIFIED — Argon2id** |
| JWT expiry | 30 min (jwt_expire_minutes) | `config.py` line 34: `jwt_expire_minutes: int = 30`. Note: `access_token_expire_minutes: int = 480` also exists but `create_access_token()` uses `jwt_expire_minutes`. | **VERIFIED — 30 min** |
| Token revocation on logout | Yes — DB deny-list | `auth.py` logout inserts into `revoked_tokens`; `deps.py` checks deny-list before accepting token | **VERIFIED** |
| Manage users (ADMIN only) | Partial | `students.py` creates/updates/deactivates students: ADMIN only. No user management endpoint (create user) found in routes; `create_admin.py` script exists. | **PARTIALLY VERIFIED** |
| Manage cameras | ADMIN or OPERATOR | `cameras.py` list: `require_role("ADMIN", "OPERATOR")`. No camera create/delete endpoint in router. | **PARTIALLY VERIFIED — read-only camera API** |
| Manage blacklist | No RBAC | `alerts.py` router has no `require_role()` dependencies. `security_service` methods have no auth. | **NOT IMPLEMENTED — blacklist API has no RBAC** |
| Register students/faces | ADMIN only | `students.py` create: ADMIN; `face.py` create session, capture, commit: ADMIN | **VERIFIED** |
| View attendance/reports | ADMIN or OPERATOR | `attendance.py` list: `require_role("ADMIN", "OPERATOR")` | **VERIFIED** |
| Acknowledge/resolve alerts | No RBAC | `alerts.py` endpoints: no `require_role()` applied | **NOT IMPLEMENTED** |
| View audit logs | Not found | No audit log GET endpoint in `router.py`. Audit logs written but no read API. | **NOT IMPLEMENTED — no read endpoint** |
| Secrets handling | SECRET_KEY in .env | `.env` contains actual secret key. Camera `source_url` stores credentials in plain text in DB. | **MANUAL CONFIRMATION REQUIRED — production credential management needed** |
| Camera credentials | `credentials_ref` column | Migration: `credentials_ref: String(64)` exists as reference field, but application stores URL directly. | **PARTIALLY IMPLEMENTED** |

---

### K. Database, Images and Retention

| Item | Paper Claim | Evidence | Status |
|---|---|---|---|
| Database tables | 11 tables | Migration creates: `cameras`, `users`, `audit_logs`, `blacklist_entries`, `revoked_tokens`, `students`, `system_settings`, `attendance_records`, `detection_events`, `face_embeddings`, `security_alerts` | **VERIFIED — 11 tables** |
| Face embedding storage | 512-d vector column | `face_embeddings.embedding VECTOR(512)` | **VERIFIED** |
| Model metadata in DB | Yes | `face_embeddings.model_name`, `face_embeddings.model_version` | **VERIFIED** |
| Detection event fields | camera_id, event_type, similarity, bbox, track_id, snapshot_path | Migration lines 180-187 confirms all these columns | **VERIFIED** |
| Security alert fields | Full lifecycle fields | `security_alerts` has: id, alert_type, severity, status, dedup_key, first_seen_at, last_seen_at, occurrence_count, max_similarity, acknowledged_by, acknowledged_at, resolved_by, resolved_at, resolution_note, metadata | **VERIFIED** |
| Face crops stored | No | `face.py` comment: *"Raw image is never permanently stored."* `config.py` `retain_raw_images: bool = False`; `unknown_snapshot_enabled: bool = False` | **VERIFIED — not stored** |
| Raw video stored | No | No video storage mechanism exists | **VERIFIED — not stored** |
| Retention/deletion policy | None implemented | No retention period configured anywhere. `face_repo.py` has `deactivate_for_student()` and `delete_for_student()` but no automated purge. | **NOT IMPLEMENTED — no retention policy** |

---

## 3. Exact Evidence and Source Locations

| Claim | File | Lines | Key Value |
|---|---|---|---|
| Model name: buffalo_s | `.env` | 46 | `INSIGHTFACE_MODEL_NAME=buffalo_s` |
| Model name fallback | `model_registry.py` | 109 | `model_name = os.environ.get("INSIGHTFACE_MODEL_NAME", "buffalo_s")` |
| Config default | `config.py` | 47 | `insightface_model_name: str = "buffalo_s"` |
| ctx_id=-1 (CPU) | `model_registry.py` | 138 | `app.prepare(ctx_id=-1, det_size=det_size)` |
| DET_THRESHOLD = 0.5 | `detector.py` | 81 | `float(os.environ.get("DET_THRESHOLD", "0.5"))` |
| MIN_FACE_PIXELS = 80 | `detector.py` | 83 | `int(os.environ.get("MIN_FACE_PIXELS", "80"))` |
| EMBEDDING_DIM = 512 | `embedder.py` | 27 | `EMBEDDING_DIM = 512` |
| L2 norm assertion | `embedder.py` | 58 | `assert abs(norm - 1.0) < 1e-3` |
| Histogram recognizer (Security) | `recognizer.py` | 46-77 | `extract_embedding()` → Laplacian + hist blocks |
| Blacklist embedding_json = None | `session.py` | 178 | `"embedding_json": None` |
| HNSW index | `0001_initial.py` | 218 | `postgresql_using='hnsw', m=16, ef_construction=64` |
| cosine similarity | `face_repo.py` | 107 | `1 - (embedding <=> CAST(:q AS vector))` |
| accept threshold | `config.py` | 59 | `recognition_threshold: float = 0.50` |
| margin | `config.py` | 60 | `recognition_margin: float = 0.05` |
| confirm_frames = 3 | `config.py` | 65 | `confirm_frames: int = 3` |
| queue maxsize = 1 | `worker.py` | 78 | `queue.Queue(maxsize=1)` |
| process_every = 3 | `config.py` | 64 | `process_every_n_frames: int = 3` |
| cooldown = 300 s | `config.py` | 73 | `attendance_cooldown_seconds: int = 300` |
| DEDUP window = 10 s | `config.py` | 95 | `alert_dedup_window_seconds: int = 10` |
| JWT expire = 30 min | `config.py` | 34 | `jwt_expire_minutes: int = 30` |
| Redis profile-gated | `docker-compose.yml` | 48 | `profiles: ["redis"]` |
| Redis not in app code | (all Python files) | — | `import redis` not found |
| BLUR_MIN_LAPLACIAN = 60.0 | `preprocess.py` | 13 | `BLUR_MIN_LAPLACIAN = 60.0` |
| BRIGHTNESS_MIN = 40.0 | `preprocess.py` | 14 | `BRIGHTNESS_MIN = 40.0` |
| BRIGHTNESS_MAX = 220.0 | `preprocess.py` | 15 | `BRIGHTNESS_MAX = 220.0` |
| MIN_IMAGE_SIDE = 240 | `preprocess.py` | 12 | `MIN_IMAGE_SIDE = 240` |
| MAX_UPLOAD_BYTES = 5MB | `image_io.py` | 11 | `MAX_UPLOAD_BYTES = 5 * 1024 * 1024` |
| INSERT ON CONFLICT | `attendance_service.py` | 97-116 | `ON CONFLICT (...) DO NOTHING` |
| face_min_samples = 5 | `config.py` | 86 | `face_min_samples: int = 5` |
| face_samples_required = 30 | `config.py` | 85 | `face_samples_required: int = 30` |

---

## 4. Confirmed Values That Can Replace Placeholders

The following exact values are confirmed from code and configuration and may replace any `[XX]`, `[?]`, or approximate placeholders in the paper:

| Parameter | Confirmed Value | Source |
|---|---|---|
| InsightFace model pack | **buffalo_s** | `.env`, `config.py`, `model_registry.py` |
| ArcFace backbone | **w600k_r50 (IResNet-50)** | `embedder.py`, `face_service.py`, `face_repo.py` |
| Embedding dimension | **512** | `embedder.py` EMBEDDING_DIM |
| Detection threshold | **0.50** | `config.py` det_threshold |
| Min face width | **80 px** | `config.py` min_face_pixels |
| Laplacian blur threshold | **60.0** | `preprocess.py` BLUR_MIN_LAPLACIAN |
| Brightness range | **[40.0, 220.0]** | `preprocess.py` |
| Min enrollment image side | **240 px** | `preprocess.py` MIN_IMAGE_SIDE |
| Max upload size | **5 MB** | `image_io.py` MAX_UPLOAD_BYTES |
| Max image dimension | **4096 px** | `image_io.py` MAX_IMAGE_DIM |
| Accept similarity threshold | **0.50** | `config.py` recognition_threshold |
| Ambiguity margin | **0.05** | `config.py` recognition_margin |
| Top-k | **5** | `config.py` top_k |
| HNSW m | **16** | migration `0001_initial.py` |
| HNSW ef_construction | **64** | migration `0001_initial.py` |
| HNSW ef_search | **40** | `face_repo.py` HNSW_EF_SEARCH |
| Frame processing stride (Δ) | **every 3rd frame** (process_every_n_frames=3) | `config.py` |
| Queue size | **1** (maxsize=1, drop oldest) | `worker.py` |
| Confirm frames (attendance) | **3** | `config.py` confirm_frames |
| Track timeout (attendance) | **1.5 s** | `tracker.py` TRACK_TIMEOUT_SECONDS |
| Track timeout (security) | **2.0 s** | `tracker.py` SecurityTracker |
| Attendance cooldown | **300 s** | `config.py` attendance_cooldown_seconds |
| Alert dedup window (memory) | **10 s** | `config.py` alert_dedup_window_seconds |
| JWT token expiry | **30 min** | `config.py` jwt_expire_minutes |
| Argon2id parameters | **time_cost=2, memory_cost=65536 KiB, parallelism=1** | `security.py` |
| PostgreSQL version | **16** | docker-compose.yml |
| pgvector version range | **≥0.2.5, <0.4.0** | `requirements.txt` |
| Python version | **3.11** | `.python-version` |
| onnxruntime version range | **≥1.17.0, <1.20.0** | `requirements.txt` |
| opencv-python version range | **≥4.9.0.80, <5.0.0** | `requirements.txt` |
| insightface version | **≥0.7.3** | `requirements.txt` |
| fastapi version range | **≥0.110.0, <0.115.0** | `requirements.txt` |
| sqlalchemy version range | **≥2.0.28, <2.1.0** | `requirements.txt` |
| alembic version range | **≥1.13.1, <1.14.0** | `requirements.txt` |
| streamlit version range | **≥1.32.0, <1.40.0** | `requirements.txt` |

---

## 5. Items Requiring Actual Experiments

The following items cannot be verified without conducting real experiments with actual participants and measurement infrastructure:

1. **Detection precision and recall** (Section N) — no test dataset, no ground-truth labels.
2. **Recognition accuracy, precision, recall, F1** — no labeled evaluation set.
3. **FAR (False Acceptance Rate) and FRR (False Rejection Rate)** — requires impostor and genuine trial data.
4. **EER (Equal Error Rate)** — requires FAR/FRR curves.
5. **FPIR / FNIR** — no open-set evaluation dataset.
6. **Attendance precision and recall** — no ground-truth attendance sheet.
7. **False attendance entries / missed attendance counts** — no measurement infrastructure.
8. **Blacklist detection precision and recall** — no blacklist evaluation set.
9. **HNSW Recall@1 and Recall@10 vs exact search** — requires benchmark queries with known ground truth.
10. **Exact vs HNSW latency comparison** — requires timed benchmark queries against a populated database.
11. **Frame processing latency (ms/frame)** — requires instrumented timing on target hardware.
12. **Camera throughput (frames/second)** — requires live camera benchmark.
13. **CPU and memory usage under load** — requires profiling under realistic load.
14. **Multi-camera performance** — cannot be claimed; only one camera source class (WebcamSource) is implemented.
15. **Threshold calibration** — the thresholds 0.50 and 0.05 are defaults, not calibrated via ROC/DET analysis.

---

## 6. Items Requiring Manual Author or Institutional Confirmation

1. **CPU model and core count** — hardware query blocked in sandbox environment. Must be confirmed by the author.
2. **RAM (GB)** — same constraint.
3. **GPU** — inference is confirmed CPU-only; whether a GPU is physically present in the test machine is unconfirmed.
4. **Camera specifications** — no camera metadata stored; type/resolution must be reported by authors from the actual device used.
5. **Number of enrolled participants** — no evaluation dataset found; participant count requires author confirmation.
6. **Number of unknown volunteers** — same.
7. **Number of blacklist participants** — same.
8. **Number of experimental sessions and hours of footage** — same.
9. **Institutional ethics/IRB approval for biometric data collection** — `students` table has `consent_given_at` and `consent_version` columns, confirming consent was designed in, but the approval document itself requires institutional confirmation.
10. **Exact installed package versions** (Python interpreter inaccessible in sandbox) — author must run `pip freeze` or provide lock file.
11. **Docker version** — not queryable without Docker daemon access.
12. **Any performance numbers cited in the paper** — all must be from actual measurements.

---

## 7. Contradictions Between the Paper and Implementation

| # | Contradiction |
|---|---|
| **C-1** | **buffalo_l vs buffalo_s.** If the paper claims buffalo_l, this is factually wrong. The runtime model is `buffalo_s` as configured in `.env` and `config.py`. The DB migration schema default (`model_name='buffalo_l'`) is an internal inconsistency in the codebase, not a runtime reality. |
| **C-2** | **Nmin = 5.** The paper reportedly states a minimum observation count of 5 for temporal validation. The code enforces `confirm_frames = 3`. There is no value of 5 anywhere in the tracking configuration. |
| **C-3** | **Agreement ratio ρ = 0.6.** The paper reportedly uses a majority/agreement ratio. The tracker uses consecutive-frame confirmation only; no ratio computation exists. |
| **C-4** | **ArcFace for security recognition.** The Security pipeline (`SecurityVisionPipeline`) does NOT use ArcFace. It uses a 512-d grayscale histogram via `FaceRecognizer.extract_embedding()`. ArcFace is only used in the Attendance pipeline (`VisionPipeline`). |
| **C-5** | **Blacklist face matching in security.** `get_blacklist()` returns `embedding_json=None` for all entries. The `FaceRecognizer.identify()` skips entries with no embedding. The security pipeline effectively **cannot match blacklisted faces** using stored ArcFace embeddings. |
| **C-6** | **CLAHE enabled.** If the paper claims CLAHE is applied, this is incorrect. `apply_optional_preprocessing()` has `enable_clahe=False` by default and is never called with `enable_clahe=True` in any production code path. |
| **C-7** | **Multi-camera scalability.** If the paper claims multi-camera operation was tested and evaluated, this is incorrect. RTSP and VIDEO_FILE camera source classes do not exist. Only webcam is implemented. Multi-camera tests use mocks, not real cameras. |
| **C-8** | **Redis as evaluated component.** Redis is profile-gated (not started by default) and is not used by any application code. If the paper describes Redis as part of the evaluated system, this is incorrect. |
| **C-9** | **Session IDs are free-text labels.** If the paper describes stable integer or UUID session identifiers with subject/faculty/room binding, the implementation uses only a free-text `session_label` defaulting to `"DEFAULT"` with no structured session management. |
| **C-10** | **Alert endpoints lack RBAC.** The `alerts.py` router has no `require_role()` dependencies, meaning any authenticated user (or unauthenticated if middleware is absent) can acknowledge or resolve alerts. The paper should not claim role-based access control for alert operations. |
| **C-11** | **JWT expiry 480 min vs 30 min.** `config.py` has two settings: `access_token_expire_minutes = 480` and `jwt_expire_minutes = 30`. `create_access_token()` uses `jwt_expire_minutes`. If the paper cites 480 min (8 hours), that is not what `create_access_token()` uses. |

---

## 8. Recommended Corrections to the Paper

1. **Replace all references to "buffalo_l" with "buffalo_s"** in the model description. The recognition backbone is MobileFaceNet (buffalo_s), not ResNet-100 (buffalo_l).
2. **Correct tracking parameters:** State `confirm_frames = 3` (not Nmin = 5). Remove reference to agreement ratio ρ = 0.6 (not implemented).
3. **Clearly separate Attendance and Security recognition pipelines.** The Attendance pipeline uses ArcFace + pgvector. The Security pipeline uses a histogram-based legacy recognizer. This is a fundamental architectural distinction.
4. **Acknowledge that the Security blacklist-matching is non-functional** as currently implemented (embedding_json = None; ArcFace vectors not read by security recognizer). Either update the description or note it as a known limitation.
5. **Remove or qualify CLAHE claim.** CLAHE is implemented but disabled by default. If it was not used during evaluation, do not claim it as an active preprocessing step.
6. **Remove multi-camera performance claims** unless actual multi-camera experiments were conducted with real RTSP or multiple webcams.
7. **State Redis is optional and not part of the evaluated build.** The paper must not describe Redis as a production component.
8. **Correct JWT expiry to 30 minutes** (not 480 minutes). The `jwt_expire_minutes` setting governs token lifetime.
9. **State session management uses free-text labels,** not structured session-to-subject/faculty/room bindings. Add this as a limitation if the paper claims structured session management.
10. **Correct or remove all evaluation metrics** (accuracy, FAR, FRR, EER, latency, recall). These values are NOT MEASURED; no experiment has been conducted. They must be replaced with actual results before submission.
11. **State thresholds are uncalibrated defaults** (0.50 similarity, 0.05 margin) until a calibration experiment (ROC/DET analysis) is performed.
12. **Correct alert RBAC claims.** The alert API endpoints have no role-based access control.

---

## 9. References [34]–[37] with Verified Metadata

> [!IMPORTANT]
> The paper does not explicitly identify which references map to [34]–[37]. The four most likely highlighted references in this system are ArcFace, SCRFD, HNSW/pgvector, and Argon2. Metadata below is verified from authoritative publisher/DOI sources. Authors must confirm the actual reference numbering in their paper.

### [34] — ArcFace (Most Likely)

**Authors:** Jiankang Deng, Jia Guo, Niannan Xue, Stefanos Zafeiriou  
**Title:** ArcFace: Additive Angular Margin Loss for Deep Face Recognition  
**Conference:** Proceedings of the IEEE/CVF Conference on Computer Vision and Pattern Recognition (CVPR)  
**Year:** 2019  
**Pages:** 4685–4694  
**DOI:** [10.1109/CVPR.2019.00482](https://doi.org/10.1109/CVPR.2019.00482)  
**Publisher:** IEEE/CVF  

> [!NOTE]
> A TPAMI journal version also exists: DOI 10.1109/TPAMI.2021.3087709, vol. 44, no. 10, pp. 5962–5979, Oct. 2022. Confirm which version is cited.

---

### [35] — SCRFD (Most Likely)

**Authors:** Jia Guo, Jiankang Deng, Alexandros Lattas, Stefanos Zafeiriou  
**Title:** Sample and Computation Redistribution for Efficient Face Detection  
**Conference:** International Conference on Learning Representations (ICLR)  
**Year:** 2022  
**arXiv:** [arXiv:2105.04714](https://arxiv.org/abs/2105.04714)  
**DOI (arXiv):** [10.48550/arXiv.2105.04714](https://doi.org/10.48550/arXiv.2105.04714)  
**Publisher:** OpenReview / ICLR 2022  

> [!NOTE]
> ICLR proceedings do not use standard volume/page numbers. If cited as the arXiv preprint, use the arXiv DOI.

---

### [36] — HNSW (Most Likely)

**Authors:** Yu. A. Malkov, D. A. Yashunin  
**Title:** Efficient and Robust Approximate Nearest Neighbor Search Using Hierarchical Navigable Small World Graphs  
**Journal:** IEEE Transactions on Pattern Analysis and Machine Intelligence (TPAMI)  
**Year:** 2020 (published; accepted 2018)  
**Volume:** 42  
**Issue:** 4  
**Pages:** 824–836  
**DOI:** [10.1109/TPAMI.2018.2889473](https://doi.org/10.1109/TPAMI.2018.2889473)  
**Publisher:** IEEE  

---

### [37] — pgvector or Argon2 (Most Likely)

**Option A — pgvector:**  
**Author:** Andrew Kane  
**Title:** pgvector: Open-source vector similarity search for Postgres  
**Type:** Open-source software  
**Version:** 0.5.0 (HNSW support introduced August 2023)  
**URL:** https://github.com/pgvector/pgvector  
**Year:** 2021 (initial), 2023 (HNSW)  
*No formal DOI; cite as software.*  

**Option B — Argon2 (RFC 9106):**  
**Authors:** Alex Biryukov, Daniel Dinu, Dmitry Khovratovich, Simon Josefsson  
**Title:** Argon2 Memory-Hard Function for Password Hashing and Proof-of-Work Applications  
**Document:** RFC 9106  
**Publisher:** Internet Research Task Force (IRTF) / CFRG  
**Year:** September 2021  
**DOI:** [10.17487/RFC9106](https://doi.org/10.17487/RFC9106)  

> [!IMPORTANT]
> Authors must confirm which reference [37] refers to. Both candidates are plausible; metadata for both is provided above.

---

## 10. Final Submission Checklist

### Must be completed BEFORE submission

| # | Item | Status |
|---|---|---|
| 1 | Confirm and correct InsightFace model pack to `buffalo_s` throughout paper | ☐ |
| 2 | Correct tracking parameters: confirm_frames=3; remove Nmin=5 and ρ=0.6 | ☐ |
| 3 | Clearly state Security pipeline uses histogram recognizer (not ArcFace) | ☐ |
| 4 | Acknowledge blacklist-matching is non-functional in Security pipeline | ☐ |
| 5 | Correct CLAHE: implemented but disabled; not applied during evaluation | ☐ |
| 6 | Remove multi-camera performance claims OR conduct real multi-camera evaluation | ☐ |
| 7 | Remove Redis from evaluated-system description | ☐ |
| 8 | Correct JWT expiry value to 30 min | ☐ |
| 9 | Conduct actual evaluation experiments: detection, recognition, attendance, blacklist | ☐ |
| 10 | Replace all placeholder metrics with measured values: FAR, FRR, EER, precision, recall, F1 | ☐ |
| 11 | Perform threshold calibration (ROC/DET analysis) for 0.50 and 0.05 values | ☐ |
| 12 | Measure and report actual frame latency, throughput, CPU, and memory usage | ☐ |
| 13 | Confirm reference numbering [34]–[37] in paper | ☐ |
| 14 | Confirm whether reference [34] is CVPR 2019 or TPAMI 2022 version of ArcFace | ☐ |
| 15 | Confirm reference [37] is pgvector or Argon2 RFC 9106 | ☐ |
| 16 | Obtain and document institutional ethics/IRB approval for biometric data | ☐ |
| 17 | Report actual hardware: CPU model, RAM, GPU (if any) | ☐ |
| 18 | Run `pip freeze` and report exact installed package versions | ☐ |
| 19 | Implement and test RBAC for alert acknowledge/resolve endpoints before claiming role-based access control | ☐ |
| 20 | Correct session description: free-text labels only; no subject/faculty/room mapping | ☐ |
| 21 | Fix DB schema inconsistency: `face_embeddings.model_name` default is `buffalo_l` but runtime loads `buffalo_s` | ☐ |
| 22 | Decide whether to implement camera reconnect and RTSP/video-file support or remove those claims | ☐ |

---

---

## 11. Supplemental Verification (Second Pass — Additional Files)

This section records findings from the second audit pass covering ORM model files, frontend RBAC, auth tests, diagnostic scripts, the stream API, overlay renderer, and architecture documentation. It amends or reinforces findings in Sections 2–8 above.

---

### 11.1 ORM Model Files (`backend/app/models/`)

| File | Finding | Impact on Report |
|---|---|---|
| `student.py` | `Student.is_active` is a **`@property`** (`return self.status == "ACTIVE"`), **not** a database column. `attendance_service.py` correctly uses `student.is_active` via this property. | Section G item "Session eligibility" is **confirmed correct** — `is_active` works as a property; `getattr(student, "is_active", False)` fallback was not needed but harmless. |
| `face_embedding.py` | ORM model: `model_name` column has Python default **`"buffalo_l"`** AND `server_default="'buffalo_l'"`. This is a **code-level inconsistency** — the ORM default and DB default say `buffalo_l` but runtime loads `buffalo_s` from `.env`. `Vector(512)` confirmed. HNSW index with `m=16, ef_construction=64, vector_cosine_ops` is defined in both ORM (`face_embedding.py` lines 27–33) and migration. | Reinforces **Contradiction C-1** — the schema-level `buffalo_l` default is a stale artefact. `face_embeddings` rows written during enrollment will have `model_name='buffalo_l'` stored **unless** the calling code overrides it, even though the model loaded is `buffalo_s`. Authors must fix both ORM default and migration default to `'buffalo_s'`. |
| `security_alert.py` | Alert types confirmed: `UNKNOWN_PERSON`, `BLACKLISTED_PERSON`, `CAMERA_OFFLINE`. Severity levels: `LOW`, `MEDIUM`, `HIGH`, `CRITICAL`. Partial index `idx_alerts_unresolved_dedup` (UNIQUE on `dedup_key` WHERE `status <> 'RESOLVED'`). `occurrence_count` increments on upsert. Full lifecycle: `NEW → ACKNOWLEDGED → RESOLVED`. | Section H fully verified from ORM. |
| `blacklist.py` | `BlacklistEntry.severity` CHECK: `IN ('HIGH', 'CRITICAL')` — **no LOW or MEDIUM severity for blacklist entries**. `status IN ('ACTIVE', 'INACTIVE')`. | Section E verified. The paper should state blacklist entries carry HIGH or CRITICAL severity only. |
| `user.py` | Roles: `ADMIN`, `OPERATOR` (CHECK constraint). `is_active: bool` column. `password_hash: Text`. | Section J confirmed. |

---

### 11.2 Authentication Tests (`backend/tests/api/test_auth.py`)

The following behaviours are **verified by unit tests** (not by live execution):

| Behaviour | Test | Evidence |
|---|---|---|
| Login success returns `access_token` + `token_type: bearer` + `expires_in > 0` | `test_login_success` | `test_auth.py` lines 21–34 |
| Wrong password and unknown username return **identical** 401 `UNAUTHORIZED` response (timing-safe error) | `test_login_unknown_user_and_wrong_password_identical_response` | lines 37–57 |
| Rate limiting: 6th login attempt within window → HTTP 429 `RATE_LIMITED` | `test_login_rate_limiting` | lines 60–72 |
| Expired token → 401 containing "expired" in message | `test_auth_expired_token` | lines 106–117 |
| `alg=none` and wrong-key tokens → 401 | `test_auth_tampered_payload_or_alg_none` | lines 120–145 |
| Logout revokes token; subsequent request → 401 "revoked" | `test_logout_and_revocation` | lines 148–169 |
| Deactivated user token → 401 "deactivated" | `test_deactivated_user_token_rejected` | lines 172–182 |
| Password stored as Argon2id hash (`$argon2id$...`), never plaintext | `test_password_hash_stored_not_plaintext` | lines 185–188 |
| Audit logs: `LOGIN_SUCCESS` and `LOGIN_FAILED` recorded; no plaintext password in logs | `test_audit_logs_recorded` | lines 191–217 |

> [!NOTE]
> These are unit/integration tests executed against an in-memory test database. They verify correct implementation but are **not** evidence of live deployment performance.

---

### 11.3 RBAC Tests (`backend/tests/api/test_rbac.py`)

| Behaviour | Test | Evidence |
|---|---|---|
| ADMIN can access ADMIN-only route → 200 | `test_admin_can_access_admin_only_route` | `test_rbac.py` lines 43–47 |
| OPERATOR accessing ADMIN-only route → 403 `FORBIDDEN` | `test_operator_forbidden_from_admin_only_route` | lines 50–57 |
| Both ADMIN and OPERATOR can access shared route | `test_operator_and_admin_can_access_shared_route` | lines 60–66 |
| Unauthenticated request → 401 | `test_unauthenticated_request_to_guarded_route_returns_401` | lines 69–72 |

> [!IMPORTANT]
> These tests verify the `require_role()` dependency **works correctly** when applied. However, as noted in Section J, the **alert endpoints (`alerts.py`)** do **not** apply `require_role()`. The RBAC mechanism is correct; it is simply absent from the alert router. This gap remains **NOT IMPLEMENTED**.

---

### 11.4 Diagnostic and Script Files

| File | Finding |
|---|---|
| `_diag_model.py` (repo root) | Hardcodes `os.environ.setdefault("INSIGHTFACE_MODEL_NAME", "buffalo_s")` and `ONNX_PROVIDER=CPUExecutionProvider`. Confirms `buffalo_s` and CPU provider as the diagnostic-time defaults. Script also calls `ModelRegistry.instance()` → `reg.get()` → `app.get(blank)` for inference test. This is a development diagnostic, not production code, but further confirms the model configuration. |
| `scripts/verify_model.py` | Final print statements: *`"InsightFace model: buffalo_s on CPU"`* and *`"Embedding dim: {EMBEDDING_DIM}"`*. Calls `EmbeddingResult` with `vector.shape == (EMBEDDING_DIM,)` and `norm ≈ 1.0` assertions. Confirms **buffalo_s, CPU, 512-d, L2-normalised** at the script level. |

---

### 11.5 Stream API (`backend/app/api/v1/stream.py`)

| Item | Finding | Status |
|---|---|---|
| Ticket generation requires auth | `POST /stream/ticket` requires `require_role("ADMIN", "OPERATOR")` | **VERIFIED — stream ticket endpoint is RBAC-protected** |
| Stream consumption | `GET /stream/{camera_id}?ticket=...` authenticates via short-lived (60 s) single-use ticket validated by `session_manager.validate_stream_ticket()`. No JWT checked on the stream endpoint itself (necessary for `<img src>` embedding in browser). | **VERIFIED — ticket-based stream auth is a valid pattern** |
| MJPEG annotated stream | When a CameraWorker is running, `_generate_mjpeg_worker()` serves annotated JPEG frames at max 15 fps from `worker.get_jpeg()`. Falls back to raw webcam frames. | **VERIFIED** |

---

### 11.6 Frontend (Streamlit) RBAC (`frontend/app.py`, `frontend/components/auth.py`)

| Item | Finding | Status |
|---|---|---|
| Login gate | `require_auth()` checks `st.session_state["token"]` and `st.session_state["user"]`. Renders login form if absent. | **VERIFIED — session-state gate** |
| Token verification | `require_auth()` does **not** call `/api/v1/auth/me` to validate the token with the backend on every page load. If a token is revoked server-side, the Streamlit session may remain open until manually refreshed. | **PARTIALLY VERIFIED — no server-side re-validation on page load** |
| Page-level RBAC (UI only) | Student registration/editing tabs check `if role != "ADMIN": st.warning(...)`. Live Attendance start/stop: `if role not in ("ADMIN",)`. Face registration tabs: `if role != "ADMIN"`. Security/Blacklist pages: informational `st.info()` only — **no role check**. | **PARTIALLY IMPLEMENTED — UI shows warnings but enforcement is in FastAPI backend only** |
| ADMIN-only actions in UI | Student create/update/deactivate, face enrollment (webcam + photo), Live Attendance control: all gated by `role != "ADMIN"` check | **VERIFIED — UI gates match backend RBAC for student/face operations** |
| Security pages | Security module pages (Live Monitoring, Alerts, Blacklist, Detection Events, Movement Tracking) show only `st.info("... Security Module")` — **no functional implementation in Streamlit frontend** | **NOT IMPLEMENTED in frontend** |

> [!NOTE]
> Streamlit's role check is UI-only and not a security enforcement boundary. The FastAPI backend is the enforcing layer. The paper should not describe Streamlit page gating as "role-based access control" without noting that server-side enforcement is in FastAPI.

---

### 11.7 Architecture Documentation Inconsistencies

| Document | Stated Value | Actual Code Value | Impact |
|---|---|---|---|
| `docs/architecture/AI_PIPELINE.md` line 3 | `buffalo_l` | `buffalo_s` (`.env`, `config.py`) | **Documentation is stale — directly contradicts runtime config** |
| `docs/architecture/AI_PIPELINE.md` Preprocessing | `BLUR_THRESHOLD = 100.0` | `BLUR_MIN_LAPLACIAN = 60.0` (`preprocess.py` line 13) | **Documentation wrong — actual threshold is 60.0** |
| `docs/architecture/AI_PIPELINE.md` | `RECOGNITION_THRESHOLD = 0.45` | `recognition_threshold = 0.50` (`config.py` line 59) | **Documentation wrong — actual threshold is 0.50** |
| `docs/architecture/DECISIONS.md` ADR-02 | *"Select InsightFace buffalo_l"* | Runtime: `buffalo_s` | ADR documents the original design intent; runtime reflects a later change to `buffalo_s` that was not propagated to the ADR. |
| `docs/architecture/DECISIONS.md` ADR-10 | *"Do NOT enable Redis before Phase 29"* | Redis is profile-gated and unused | **Consistent with ADR** — confirms Redis is intentionally deferred. |
| `docs/architecture/DECISIONS.md` ADR-12 | *"Single unified vector search pass over all active embeddings"* | Applies only to `VisionPipeline` (attendance); `SecurityVisionPipeline` uses histogram recognizer | **ADR-12 is misleading** — unified search applies to attendance only. |

> [!CAUTION]
> The paper must use values from the **source code** (`config.py`, `preprocess.py`, `.env`), not from documentation files (`AI_PIPELINE.md`, `DECISIONS.md`), which contain stale and incorrect values. Using documentation values would introduce additional errors into the paper.

---

### 11.8 Overlay Renderer (`backend/app/vision/overlay.py`)

| Item | Verified Value | Evidence |
|---|---|---|
| Recognized student colour | Green `(0, 200, 0)` BGR | `overlay.py` line 23 `COLOR_RECOGNIZED` |
| Unknown / unconfirmed colour | Red `(0, 0, 220)` BGR | `overlay.py` line 24 `COLOR_UNKNOWN` |
| Blacklisted colour | Orange `(0, 140, 255)` BGR | `overlay.py` line 25 `COLOR_BLACKLISTED` |
| Label format (student) | `{Name}` / `ID: {student_id}  score: {similarity:.2f}` | `overlay.py` lines 72–73 |
| Label format (blacklisted) | `BLACKLISTED` / `score: {similarity:.2f}` | `overlay.py` lines 75–76 |
| Label format (unknown) | `UNKNOWN` | `overlay.py` line 78 |
| Metric displayed | **score** (cosine similarity, 0–1 range), **not** "accuracy" or "%" | `overlay.py` docstring line 13: *"Display shows similarity 'score', not a percentage"* |

---

### 11.9 Security Pipeline Contract (`backend/tests/vision/test_security_pipeline_contract.py`)

The contract test suite verifies the **interface** between `SecurityVisionPipeline.process_frame()` and `FaceRecognizer.identify()`:

| Contract | Verified |
|---|---|
| `identify()` receives a `(112, 112, 3)` numpy ndarray (face chip), not `(frame, DetectedFace)` | ✅ `test_chip_is_112x112x3` |
| `identify()` called exactly once per detected face | ✅ `test_identify_called_once_per_face` |
| `identify()` NOT called when no faces detected | ✅ `test_no_faces_identify_not_called` |
| No `TypeError` raised (original bug fix verified) | ✅ `test_no_type_error_raised` |
| Detection dict has keys: `bbox, kind, person_id, person_name, similarity, is_suspicious` | ✅ `test_detection_dict_has_required_keys` |
| `process_frame()` returns `(annotated_frame: ndarray, events: list)` | ✅ `test_process_frame_returns_annotated_and_events` |

> [!NOTE]
> These tests use fully mocked detect_faces, recognizer, tracker and DB calls. The chip shape `(112, 112, 3)` is produced by `cv2.resize(chip, (112, 112))` applied to the face crop — this is a **simple resize**, not an InsightFace affine alignment (which would require landmarks). The Security pipeline does not perform five-point landmark-based alignment; it resizes the bounding-box crop.

---

### 11.10 Additions to Contradictions List

The following new contradictions supplement Section 7:

| # | Contradiction |
|---|---|
| **C-12** | **ORM and migration default for `model_name` is `'buffalo_l'`** even though the runtime loads `buffalo_s`. Every face embedding row stored during enrollment will carry `model_name='buffalo_l'` in the database unless the enrollment code explicitly overrides this, creating a metadata inconsistency. |
| **C-13** | **Architecture documentation (`AI_PIPELINE.md`) states `buffalo_l`, `BLUR_THRESHOLD=100.0`, and `RECOGNITION_THRESHOLD=0.45`.** All three values are wrong relative to the actual source code: the model is `buffalo_s`, the Laplacian threshold is `60.0`, and the recognition threshold is `0.50`. The paper must not cite these documentation values. |
| **C-14** | **Security pipeline face chip alignment uses `cv2.resize` to `112×112`**, not InsightFace's five-point landmark-based affine alignment (which is used by the ArcFace embedding in the Attendance pipeline). The two pipelines produce geometrically different 112×112 inputs. |
| **C-15** | **Streamlit frontend security module pages are stub placeholders.** Pages for Live Monitoring, Alerts, Blacklist, Detection Events, and Movement Tracking show only `st.info("... Security Module")` text. The Security module is backend-only; no Streamlit UI for it exists. |

---

### 11.11 Additions to Recommended Corrections (Supplement to Section 8)

13. **Fix ORM and migration `model_name` default** from `'buffalo_l'` to `'buffalo_s'` to match the runtime configuration. Otherwise face embedding metadata stored in the database is incorrect.
14. **Do not cite architecture documentation (`AI_PIPELINE.md`) values** in the paper. Use only source code values: Laplacian threshold = 60.0, recognition threshold = 0.50, model = buffalo_s.
15. **Clarify face chip alignment in Security pipeline.** The Security pipeline resizes the bounding-box crop with `cv2.resize` to 112×112. Five-point landmark-based affine alignment is performed only by InsightFace internally for the ArcFace embedding in the Attendance pipeline.
16. **State that the Streamlit Security module is not implemented** in the frontend; security alerts and blacklist management are accessible via the REST API only.

---

*End of supplemental section. Combined report covers Sections 1–11. This file has not modified `paper0.1.docx`.*
