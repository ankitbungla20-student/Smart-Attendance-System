"""Smart Attendance System Using Face Recognition - Flask backend."""
import os, io, re, csv, time, sqlite3, secrets
from datetime import datetime, date
from functools import wraps
import numpy as np
from flask import (Flask, g, request, jsonify, session, redirect, url_for,
                   render_template, Response)
from werkzeug.exceptions import HTTPException
from werkzeug.security import generate_password_hash, check_password_hash
import face_engine
from face_engine import ENGINE

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE, "attendance.db")
KEY_PATH = os.path.join(BASE, "secret.key")
if not os.path.exists(KEY_PATH):
    with open(KEY_PATH, "w") as f:
        f.write(secrets.token_hex(32))
app = Flask(__name__)
app.secret_key = open(KEY_PATH).read().strip()
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL, full_name TEXT);
CREATE TABLE IF NOT EXISTS students(
  id INTEGER PRIMARY KEY AUTOINCREMENT, roll_no TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
  erp_no TEXT UNIQUE, email TEXT, department TEXT, semester TEXT, section TEXT, phone TEXT,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS subjects(
  id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
  semester TEXT, department TEXT, faculty TEXT);
CREATE TABLE IF NOT EXISTS student_subjects(
  student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
  subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
  PRIMARY KEY(student_id, subject_id));
CREATE TABLE IF NOT EXISTS face_embeddings(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
  embedding BLOB NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS attendance_sessions(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
  session_date TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active'
    CHECK(status IN ('active','completed','cancelled')),
  started_at TEXT, ended_at TEXT, created_by TEXT);
CREATE TABLE IF NOT EXISTS attendance_records(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id INTEGER NOT NULL REFERENCES attendance_sessions(id) ON DELETE CASCADE,
  student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
  subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
  date TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('PRESENT','ABSENT')),
  recognized_at TEXT, UNIQUE(session_id, student_id));
CREATE TABLE IF NOT EXISTS attendance_audit_logs(
  id INTEGER PRIMARY KEY AUTOINCREMENT, record_id INTEGER, student_name TEXT, roll_no TEXT,
  subject TEXT, date TEXT, old_status TEXT, new_status TEXT, changed_by TEXT,
  changed_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE INDEX IF NOT EXISTS idx_rec_student ON attendance_records(student_id);
CREATE INDEX IF NOT EXISTS idx_rec_subject_date ON attendance_records(subject_id, date);
"""
DEFAULTS = {"threshold": "0.363", "confirm_frames": "3", "min_face": "80", "liveness": "1",
            "min_sharp": "12", "camera_index": "0", "institution": "My College"}


def connect():
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con


def init_db():
    con = connect()
    con.executescript(SCHEMA)
    if not con.execute("SELECT 1 FROM users").fetchone():
        con.execute("INSERT INTO users(username,password_hash,full_name) VALUES(?,?,?)",
                    ("admin", generate_password_hash("admin123"), "Administrator"))
    # a crash/restart can leave an unfinished session: discard it (nobody is marked absent)
    con.execute("DELETE FROM attendance_records WHERE session_id IN "
                "(SELECT id FROM attendance_sessions WHERE status='active')")
    con.execute("UPDATE attendance_sessions SET status='cancelled' WHERE status='active'")
    con.commit()
    con.close()


def db():
    if "db" not in g:
        g.db = connect()
    return g.db


@app.teardown_appcontext
def close_db(_):
    d = g.pop("db", None)
    if d:
        d.close()


def q(sql, args=()):
    return [dict(r) for r in db().execute(sql, args).fetchall()]


def q1(sql, args=()):
    r = db().execute(sql, args).fetchone()
    return dict(r) if r else None


def err(msg, code=400, **kw):
    return jsonify(error=msg, **kw), code


def settings():
    d = dict(DEFAULTS)
    d.update({r["key"]: r["value"] for r in q("SELECT key,value FROM settings")})
    return d


def login_required(f):
    @wraps(f)
    def w(*a, **k):
        if "uid" not in session:
            return redirect(url_for("login"))
        return f(*a, **k)
    return w


def api(f):
    @wraps(f)
    def w(*a, **k):
        if "uid" not in session:
            return err("Your session expired. Please log in again.", 401)
        return f(*a, **k)
    return w


@app.errorhandler(sqlite3.IntegrityError)
def on_integrity(e):
    m = str(e)
    if "students.roll_no" in m:
        return err("A student with this Roll Number already exists.", 409)
    if "students.erp_no" in m:
        return err("A student with this ERP Number already exists.", 409)
    if "subjects.code" in m:
        return err("A subject with this Subject Code already exists.", 409)
    return err("Duplicate or invalid data: " + m, 409)


@app.errorhandler(ValueError)
def on_value(e):
    return err(str(e), 400)


@app.errorhandler(Exception)
def on_error(e):
    if isinstance(e, HTTPException):
        return e
    app.logger.exception(e)
    return err(f"Server error: {e}", 500)


# ------------------------------------------------------------------ auth
@app.route("/login", methods=["GET", "POST"])
def login():
    msg = None
    if request.method == "POST":
        u = q1("SELECT * FROM users WHERE username=?", (request.form.get("username", "").strip(),))
        if u and check_password_hash(u["password_hash"], request.form.get("password", "")):
            session.clear()
            session.update(uid=u["id"], username=u["username"])
            return redirect(url_for("index"))
        msg = "Incorrect username or password."
    return render_template("login.html", msg=msg, institution=settings()["institution"])


@app.route("/logout")
def logout():
    if ENGINE.att is None:
        ENGINE.stop()
    session.clear()
    return redirect(url_for("login"))


@app.route("/")
@login_required
def index():
    return render_template("app.html", institution=settings()["institution"], username=session["username"])


@app.post("/api/change-password")
@api
def change_password():
    d = request.json or {}
    u = q1("SELECT * FROM users WHERE id=?", (session["uid"],))
    if not check_password_hash(u["password_hash"], d.get("old", "")):
        return err("Current password is incorrect.")
    if len(d.get("new", "")) < 6:
        return err("New password must be at least 6 characters.")
    db().execute("UPDATE users SET password_hash=? WHERE id=?", (generate_password_hash(d["new"]), u["id"]))
    db().commit()
    return jsonify(ok=True)


# ------------------------------------------------------------------ settings
@app.get("/api/settings")
@api
def get_settings():
    return jsonify(settings())


@app.put("/api/settings")
@api
def put_settings():
    d = request.json or {}
    s = settings()
    for k in DEFAULTS:
        if k in d:
            v = str(d[k]).strip()
            if k in ("threshold", "min_sharp"):
                float(v)
            elif k in ("confirm_frames", "min_face", "camera_index"):
                int(v)
            if k == "threshold" and not 0.1 <= float(v) <= 0.9:
                raise ValueError("Matching threshold must be between 0.10 and 0.90.")
            s[k] = v
            db().execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (k, v))
    db().commit()
    return jsonify(s)


# ------------------------------------------------------------------ dashboard
@app.get("/api/dashboard")
@api
def dashboard():
    today = date.today().isoformat()
    C = "JOIN attendance_sessions s ON s.id=r.session_id AND s.status='completed'"
    tot = q1(f"SELECT COUNT(*) n, COALESCE(SUM(r.status='PRESENT'),0) p FROM attendance_records r {C}")
    pres = q1(f"SELECT COUNT(DISTINCT r.student_id) n FROM attendance_records r {C} WHERE r.date=? AND r.status='PRESENT'", (today,))["n"]
    absn = q1(f"""SELECT COUNT(DISTINCT r.student_id) n FROM attendance_records r {C}
                  WHERE r.date=? AND r.status='ABSENT' AND r.student_id NOT IN
                  (SELECT r2.student_id FROM attendance_records r2 JOIN attendance_sessions s2 ON s2.id=r2.session_id
                   AND s2.status='completed' WHERE r2.date=? AND r2.status='PRESENT')""", (today, today))["n"]
    return jsonify(
        students=q1("SELECT COUNT(*) n FROM students")["n"],
        subjects=q1("SELECT COUNT(*) n FROM subjects")["n"],
        sessions=q1("SELECT COUNT(*) n FROM attendance_sessions WHERE status='completed'")["n"],
        present_today=pres, absent_today=absn,
        overall=round(100 * tot["p"] / tot["n"], 1) if tot["n"] else 0,
        recent=q("""SELECT s.id, s.session_date date, sb.code, sb.name subject, s.ended_at,
                    SUM(r.status='PRESENT') present, SUM(r.status='ABSENT') absent
                    FROM attendance_sessions s JOIN subjects sb ON sb.id=s.subject_id
                    LEFT JOIN attendance_records r ON r.session_id=s.id
                    WHERE s.status='completed' GROUP BY s.id ORDER BY s.id DESC LIMIT 8"""),
        by_subject=q(f"""SELECT sb.code label, ROUND(100.0*SUM(r.status='PRESENT')/COUNT(*),1) pct
                         FROM attendance_records r {C} JOIN subjects sb ON sb.id=r.subject_id GROUP BY sb.id"""),
        by_month=q(f"""SELECT strftime('%Y-%m', r.date) label, ROUND(100.0*SUM(r.status='PRESENT')/COUNT(*),1) pct
                       FROM attendance_records r {C} GROUP BY label ORDER BY label DESC LIMIT 12""")[::-1])


# ------------------------------------------------------------------ students
SF = ["roll_no", "name", "erp_no", "email", "department", "semester", "section", "phone"]


def clean_student(d):
    v = {k: str(d.get(k) or "").strip() for k in SF}
    if not v["roll_no"] or not v["name"]:
        raise ValueError("Roll number and full name are required.")
    if v["email"] and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", v["email"]):
        raise ValueError("Please enter a valid email address.")
    if v["phone"] and not re.match(r"^[0-9+\-\s]{7,15}$", v["phone"]):
        raise ValueError("Please enter a valid phone number.")
    v["erp_no"] = v["erp_no"] or None
    return v


def set_enrol(student_id, subject_ids):
    db().execute("DELETE FROM student_subjects WHERE student_id=?", (student_id,))
    for sid in set(int(x) for x in subject_ids or []):
        db().execute("INSERT OR IGNORE INTO student_subjects VALUES(?,?)", (student_id, sid))


@app.get("/api/students")
@api
def students_list():
    sql = """SELECT s.*, (SELECT COUNT(*) FROM face_embeddings f WHERE f.student_id=s.id) faces,
             (SELECT COUNT(*) FROM student_subjects x WHERE x.student_id=s.id) subjects
             FROM students s WHERE 1=1"""
    a = []
    if request.args.get("q"):
        sql += " AND (s.name LIKE ? OR s.roll_no LIKE ?)"
        a += [f"%{request.args['q']}%"] * 2
    for k in ("semester", "section"):
        if request.args.get(k):
            sql += f" AND s.{k}=?"
            a.append(request.args[k])
    return jsonify(q(sql + " ORDER BY s.roll_no", a))


@app.post("/api/students")
@api
def students_add():
    d = request.json or {}
    v = clean_student(d)
    cur = db().execute(f"INSERT INTO students({','.join(SF)}) VALUES({','.join('?' * len(SF))})", [v[k] for k in SF])
    set_enrol(cur.lastrowid, d.get("subject_ids"))
    db().commit()
    return jsonify(id=cur.lastrowid)


@app.get("/api/students/<int:sid>")
@api
def students_get(sid):
    s = q1("SELECT * FROM students WHERE id=?", (sid,))
    if not s:
        return err("Student not found.", 404)
    s["subject_ids"] = [r["subject_id"] for r in q("SELECT subject_id FROM student_subjects WHERE student_id=?", (sid,))]
    s["faces"] = q1("SELECT COUNT(*) n FROM face_embeddings WHERE student_id=?", (sid,))["n"]
    s["history"] = q("""SELECT r.date, sb.code, sb.name subject, r.status, r.recognized_at
                        FROM attendance_records r JOIN attendance_sessions x ON x.id=r.session_id AND x.status='completed'
                        JOIN subjects sb ON sb.id=r.subject_id WHERE r.student_id=? ORDER BY r.date DESC, r.id DESC""", (sid,))
    s["summary"] = build_report({"type": "student", "student_id": sid})["rows"]
    return jsonify(s)


@app.put("/api/students/<int:sid>")
@api
def students_put(sid):
    d = request.json or {}
    v = clean_student(d)
    db().execute(f"UPDATE students SET {','.join(k + '=?' for k in SF)} WHERE id=?", [v[k] for k in SF] + [sid])
    if "subject_ids" in d:
        set_enrol(sid, d["subject_ids"])
    db().commit()
    return jsonify(ok=True)


@app.delete("/api/students/<int:sid>")
@api
def students_del(sid):
    db().execute("DELETE FROM students WHERE id=?", (sid,))
    db().commit()
    return jsonify(ok=True)


# ------------------------------------------------------------------ subjects
SUF = ["code", "name", "semester", "department", "faculty"]


def clean_subject(d):
    v = {k: str(d.get(k) or "").strip() for k in SUF}
    if not v["code"] or not v["name"]:
        raise ValueError("Subject code and name are required.")
    return v


@app.get("/api/subjects")
@api
def subjects_list():
    sql = "SELECT sb.*, (SELECT COUNT(*) FROM student_subjects x WHERE x.subject_id=sb.id) enrolled FROM subjects sb WHERE 1=1"
    a = []
    if request.args.get("q"):
        sql += " AND (sb.name LIKE ? OR sb.code LIKE ? OR sb.faculty LIKE ?)"
        a += [f"%{request.args['q']}%"] * 3
    return jsonify(q(sql + " ORDER BY sb.code", a))


@app.post("/api/subjects")
@api
def subjects_add():
    v = clean_subject(request.json or {})
    cur = db().execute(f"INSERT INTO subjects({','.join(SUF)}) VALUES({','.join('?' * len(SUF))})", [v[k] for k in SUF])
    db().commit()
    return jsonify(id=cur.lastrowid)


@app.put("/api/subjects/<int:sid>")
@api
def subjects_put(sid):
    v = clean_subject(request.json or {})
    db().execute(f"UPDATE subjects SET {','.join(k + '=?' for k in SUF)} WHERE id=?", [v[k] for k in SUF] + [sid])
    db().commit()
    return jsonify(ok=True)


@app.delete("/api/subjects/<int:sid>")
@api
def subjects_del(sid):
    db().execute("DELETE FROM subjects WHERE id=?", (sid,))
    db().commit()
    return jsonify(ok=True)


@app.get("/api/subjects/<int:sid>/students")
@api
def subject_students(sid):
    return jsonify(q("""SELECT s.id, s.roll_no, s.name, s.semester, s.section,
                        EXISTS(SELECT 1 FROM student_subjects x WHERE x.student_id=s.id AND x.subject_id=?) enrolled
                        FROM students s ORDER BY s.roll_no""", (sid,)))


@app.put("/api/subjects/<int:sid>/students")
@api
def subject_students_put(sid):
    ids = set(int(x) for x in (request.json or {}).get("student_ids", []))
    db().execute("DELETE FROM student_subjects WHERE subject_id=?", (sid,))
    for i in ids:
        db().execute("INSERT OR IGNORE INTO student_subjects VALUES(?,?)", (i, sid))
    db().commit()
    return jsonify(ok=True, enrolled=len(ids))


# ------------------------------------------------------------------ camera + face registration
@app.post("/api/camera/start")
@api
def camera_start():
    mode = (request.json or {}).get("mode", "register")
    if ENGINE.att is not None and mode != "attend":
        return err("An attendance session is running. End or cancel it first.", 409)
    try:
        ok, e = ENGINE.start(mode if ENGINE.att is None else "attend", int(settings()["camera_index"]))
    except RuntimeError as ex:
        return err(str(ex), 503)
    return jsonify(ok=True) if ok else err(e, 503)


@app.post("/api/camera/stop")
@api
def camera_stop():
    if ENGINE.att is not None:
        return jsonify(ok=False)
    ENGINE.stop()
    return jsonify(ok=True)


@app.get("/video_feed")
@login_required
def video_feed():
    def gen():
        last = None
        while ENGINE.running:
            j = ENGINE.jpeg
            if j is not None and j is not last:
                last = j
                yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + j + b"\r\n"
            else:
                time.sleep(0.02)
    return Response(gen(), mimetype="multipart/x-mixed-replace; boundary=frame")


@app.post("/api/face/capture")
@api
def face_capture():
    sid = (request.json or {}).get("student_id")
    st = q1("SELECT * FROM students WHERE id=?", (sid,))
    if not st:
        return err("Select a student first.", 404)
    count = q1("SELECT COUNT(*) n FROM face_embeddings WHERE student_id=?", (sid,))["n"]
    if count >= 20:
        return err("Maximum of 20 samples reached. Clear samples to re-register.")
    emb, e = ENGINE.capture_face()
    if e:
        return err(e)
    thr = float(settings()["threshold"])
    for r in q("""SELECT f.embedding, s.name, s.roll_no FROM face_embeddings f
                  JOIN students s ON s.id=f.student_id WHERE f.student_id!=?""", (sid,)):
        if float(np.dot(emb, np.frombuffer(r["embedding"], dtype=np.float32))) >= thr:
            return err(f"This face is already registered to {r['name']} ({r['roll_no']}). Duplicate registration blocked.", 409)
    own = [np.frombuffer(r["embedding"], dtype=np.float32) for r in q("SELECT embedding FROM face_embeddings WHERE student_id=?", (sid,))]
    if own and max(float(np.dot(emb, o)) for o in own) < 0.25:
        return err("This face does not match this student's earlier samples. Use 'Clear samples' to re-register.", 409)
    db().execute("INSERT INTO face_embeddings(student_id, embedding) VALUES(?,?)", (sid, emb.astype(np.float32).tobytes()))
    db().commit()
    return jsonify(ok=True, count=count + 1)


@app.delete("/api/face/<int:sid>")
@api
def face_clear(sid):
    db().execute("DELETE FROM face_embeddings WHERE student_id=?", (sid,))
    db().commit()
    return jsonify(ok=True)


# ------------------------------------------------------------------ live attendance
def mark_present(session_id, subject_id, day, student_id):
    con = connect()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        con.execute("""INSERT OR IGNORE INTO attendance_records
                       (session_id,student_id,subject_id,date,status,recognized_at) VALUES(?,?,?,?, 'PRESENT',?)""",
                    (session_id, student_id, subject_id, day, now))
        con.commit()
    finally:
        con.close()
    return now


@app.post("/api/attendance/start")
@api
def att_start():
    d = request.json or {}
    if ENGINE.att is not None:
        return err("An attendance session is already running. End or cancel it first.", 409)
    sb = q1("SELECT * FROM subjects WHERE id=?", (d.get("subject_id"),))
    if not sb:
        return err("Please select a subject.")
    try:
        day = datetime.strptime(d.get("date", ""), "%Y-%m-%d").date().isoformat()
    except ValueError:
        return err("Please select a valid date.")
    enrolled = {r["student_id"] for r in q("SELECT student_id FROM student_subjects WHERE subject_id=?", (sb["id"],))}
    if not enrolled:
        return err("No students are enrolled in this subject. Enrol students first (Subjects > Enrol).")
    emb = q("SELECT f.student_id, f.embedding, s.name, s.roll_no FROM face_embeddings f JOIN students s ON s.id=f.student_id")
    if not any(e["student_id"] in enrolled for e in emb):
        return err("None of the enrolled students have a registered face. Use Face Registration first.")
    dup = q1("SELECT id, status FROM attendance_sessions WHERE subject_id=? AND session_date=? AND status='completed'", (sb["id"], day))
    if dup and not d.get("force"):
        return err("An attendance session for this subject and date already exists.", 409, duplicate=True)
    s = settings()
    try:
        ok, e = ENGINE.start("attend", int(s["camera_index"]))
    except RuntimeError as ex:
        return err(str(ex), 503)
    if not ok:
        return err(e, 503)
    cur = db().execute("INSERT INTO attendance_sessions(subject_id,session_date,status,started_at,created_by) VALUES(?,?, 'active',?,?)",
                       (sb["id"], day, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), session["username"]))
    db().commit()
    sess_id = cur.lastrowid
    students = {}
    for e_ in emb:
        students[e_["student_id"]] = {"name": e_["name"], "roll": e_["roll_no"], "enrolled": e_["student_id"] in enrolled}
    ENGINE.events = []
    ENGINE.att = {
        "session_id": sess_id, "subject": f"{sb['code']} - {sb['name']}", "subject_id": sb["id"], "date": day,
        "mode": "single" if d.get("mode") == "single" else "multi", "threshold": float(s["threshold"]),
        "confirm": max(1, int(s["confirm_frames"])), "min_face": int(s["min_face"]),
        "liveness": s["liveness"] == "1", "min_sharp": float(s["min_sharp"]),
        "gal_mat": np.vstack([np.frombuffer(e_["embedding"], dtype=np.float32) for e_ in emb]),
        "gal_ids": [e_["student_id"] for e_ in emb], "students": students, "enrolled": enrolled,
        "present": {}, "votes": {}, "closed": False,
        "on_mark": lambda stu: mark_present(sess_id, sb["id"], day, stu)}
    no_face = len(enrolled - {e_["student_id"] for e_ in emb})
    return jsonify(ok=True, session_id=sess_id, no_face=no_face)


@app.get("/api/attendance/status")
@api
def att_status():
    a = ENGINE.att
    if a is None:
        return jsonify(active=False)
    since = int(request.args.get("since", 0))
    with ENGINE.lock:
        present = sorted(a["present"].values(), key=lambda p: p["time"], reverse=True)
        events = [e for e in ENGINE.events if e["id"] > since]
    n = len(a["enrolled"])
    return jsonify(active=True, session_id=a["session_id"], subject=a["subject"], date=a["date"], mode=a["mode"],
                   enrolled=n, present=len(present), remaining=n - len(present), absent=0,
                   present_list=present, events=events, last_event=ENGINE.event_id,
                   camera_error=ENGINE.error, running=ENGINE.running)


@app.post("/api/attendance/mode")
@api
def att_mode():
    if ENGINE.att is not None:
        ENGINE.att["mode"] = "single" if (request.json or {}).get("mode") == "single" else "multi"
    return jsonify(ok=True)


def close_session():
    a = ENGINE.att
    with ENGINE.lock:
        a["closed"] = True
        ENGINE.att = None
    ENGINE.stop()
    return a


@app.post("/api/attendance/end")
@api
def att_end():
    if ENGINE.att is None:
        return err("No active attendance session.", 404)
    a = close_session()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    con = db()
    try:
        with con:  # single transaction: every enrolled student gets exactly one record
            con.execute("""INSERT OR IGNORE INTO attendance_records(session_id,student_id,subject_id,date,status,recognized_at)
                           SELECT ?, student_id, ?, ?, 'ABSENT', NULL FROM student_subjects WHERE subject_id=?""",
                        (a["session_id"], a["subject_id"], a["date"], a["subject_id"]))
            con.execute("UPDATE attendance_sessions SET status='completed', ended_at=? WHERE id=?", (now, a["session_id"]))
    except Exception:
        raise
    c = q1("SELECT SUM(status='PRESENT') p, SUM(status='ABSENT') a, COUNT(*) t FROM attendance_records WHERE session_id=?", (a["session_id"],))
    return jsonify(ok=True, session_id=a["session_id"], present=c["p"], absent=c["a"], total=c["t"])


@app.post("/api/attendance/cancel")
@api
def att_cancel():
    if ENGINE.att is None:
        return err("No active attendance session.", 404)
    a = close_session()
    with db():
        db().execute("DELETE FROM attendance_records WHERE session_id=?", (a["session_id"],))
        db().execute("UPDATE attendance_sessions SET status='cancelled', ended_at=? WHERE id=?",
                     (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), a["session_id"]))
    return jsonify(ok=True)


# ------------------------------------------------------------------ records + audit
@app.get("/api/records")
@api
def records():
    sql = """SELECT r.id, st.name, st.roll_no, sb.code||' - '||sb.name subject, r.subject_id, r.date, r.status,
             r.recognized_at, r.session_id FROM attendance_records r
             JOIN students st ON st.id=r.student_id JOIN subjects sb ON sb.id=r.subject_id
             JOIN attendance_sessions s ON s.id=r.session_id AND s.status='completed' WHERE 1=1"""
    a = []
    A = request.args
    if A.get("q"):
        sql += " AND (st.name LIKE ? OR st.roll_no LIKE ?)"
        a += [f"%{A['q']}%"] * 2
    for k, col in (("subject_id", "r.subject_id"), ("date", "r.date"), ("status", "r.status"), ("session_id", "r.session_id")):
        if A.get(k):
            sql += f" AND {col}=?"
            a.append(A[k])
    return jsonify(q(sql + " ORDER BY r.date DESC, r.id DESC LIMIT 2000", a))


def snapshot(rid):
    return q1("""SELECT r.id, r.status, r.date, st.name, st.roll_no, sb.code||' - '||sb.name subject
                 FROM attendance_records r JOIN students st ON st.id=r.student_id JOIN subjects sb ON sb.id=r.subject_id
                 WHERE r.id=?""", (rid,))


def audit(r, new):
    db().execute("""INSERT INTO attendance_audit_logs(record_id,student_name,roll_no,subject,date,old_status,new_status,changed_by,changed_at)
                    VALUES(?,?,?,?,?,?,?,?,?)""", (r["id"], r["name"], r["roll_no"], r["subject"], r["date"], r["status"], new,
                                                   session["username"], datetime.now().strftime("%Y-%m-%d %H:%M:%S")))


@app.put("/api/records/<int:rid>")
@api
def record_put(rid):
    new = (request.json or {}).get("status")
    if new not in ("PRESENT", "ABSENT"):
        return err("Status must be PRESENT or ABSENT.")
    r = snapshot(rid)
    if not r:
        return err("Record not found.", 404)
    if r["status"] != new:
        db().execute("UPDATE attendance_records SET status=? WHERE id=?", (new, rid))
        audit(r, new)
        db().commit()
    return jsonify(ok=True)


@app.delete("/api/records/<int:rid>")
@api
def record_del(rid):
    r = snapshot(rid)
    if not r:
        return err("Record not found.", 404)
    audit(r, "DELETED")
    db().execute("DELETE FROM attendance_records WHERE id=?", (rid,))
    db().commit()
    return jsonify(ok=True)


@app.get("/api/audit")
@api
def audit_list():
    return jsonify(q("SELECT * FROM attendance_audit_logs ORDER BY id DESC LIMIT 500"))


# ------------------------------------------------------------------ reports
def pct(p, t):
    return round(100.0 * p / t, 1) if t else 0.0


def agg(where, args):
    return q(f"""SELECT st.id sid, st.roll_no roll, st.name, sb.id bid, sb.code, sb.name subject,
                 COUNT(*) total, SUM(r.status='PRESENT') present
                 FROM attendance_records r JOIN students st ON st.id=r.student_id
                 JOIN subjects sb ON sb.id=r.subject_id JOIN attendance_sessions s ON s.id=r.session_id
                 WHERE s.status='completed' {where} GROUP BY st.id, sb.id ORDER BY st.roll_no, sb.code""", args)


def build_report(a):
    t = a.get("type", "overall")
    where, args = "", []
    for key, col in (("student_id", "st.id"), ("subject_id", "sb.id")):
        if a.get(key):
            where += f" AND {col}=?"
            args.append(a[key])
    if t == "monthly":
        if not a.get("month"):
            raise ValueError("Select a month.")
        where += " AND strftime('%Y-%m', r.date)=?"
        args.append(a["month"])
    if t == "date":
        if not a.get("date"):
            raise ValueError("Select a date.")
        rows = q(f"""SELECT st.roll_no, st.name, sb.code||' - '||sb.name, r.date, r.status, COALESCE(r.recognized_at,'Absent / manual')
                     FROM attendance_records r JOIN students st ON st.id=r.student_id JOIN subjects sb ON sb.id=r.subject_id
                     JOIN attendance_sessions s ON s.id=r.session_id AND s.status='completed'
                     WHERE r.date=? {where} ORDER BY sb.code, st.roll_no""", [a["date"]] + args)
        rows = [list(r.values()) for r in rows]
        p = sum(1 for r in rows if r[4] == "PRESENT")
        return {"title": f"Date-wise Attendance Report - {a['date']}", "type": t,
                "columns": ["Roll No", "Name", "Subject", "Date", "Status", "Recognition Time"], "rows": rows,
                "summary": f"Present: {p}  |  Absent: {len(rows) - p}  |  Attendance: {pct(p, len(rows))}%"}
    data = agg(where, args)
    P, T = sum(r["present"] for r in data), sum(r["total"] for r in data)
    summary = f"Conducted: {T}  |  Present: {P}  |  Absent: {T - P}  |  Attendance: {pct(P, T)}%"
    if t == "student":
        st = q1("SELECT name, roll_no FROM students WHERE id=?", (a.get("student_id"),))
        if not st:
            raise ValueError("Select a student.")
        return {"title": f"Student Attendance Report - {st['name']} ({st['roll_no']})", "type": t,
                "columns": ["Subject", "Conducted", "Present", "Absent", "Attendance %"],
                "rows": [[f"{r['code']} - {r['subject']}", r["total"], r["present"], r["total"] - r["present"], pct(r["present"], r["total"])] for r in data],
                "summary": summary}
    if t == "subject":
        if not a.get("subject_id"):
            raise ValueError("Select a subject.")
        sb = q1("SELECT code,name FROM subjects WHERE id=?", (a["subject_id"],))
        return {"title": f"Subject-wise Attendance Report - {sb['code']} {sb['name']}", "type": t,
                "columns": ["Roll No", "Name", "Conducted", "Present", "Absent", "Attendance %"],
                "rows": [[r["roll"], r["name"], r["total"], r["present"], r["total"] - r["present"], pct(r["present"], r["total"])] for r in data],
                "summary": summary}
    title = f"Monthly Attendance Report - {a['month']}" if t == "monthly" else "Overall Attendance Report (Student x Subject)"
    return {"title": title, "type": t,
            "columns": ["Roll No", "Name", "Subject", "Conducted", "Present", "Absent", "Attendance %"],
            "rows": [[r["roll"], r["name"], f"{r['code']} - {r['subject']}", r["total"], r["present"], r["total"] - r["present"], pct(r["present"], r["total"])] for r in data],
            "summary": summary}


@app.get("/api/report")
@api
def report():
    return jsonify(build_report(request.args.to_dict()))


@app.get("/api/report/export")
@api
def report_export():
    a = request.args.to_dict()
    rep = build_report(a)
    fname = re.sub(r"[^A-Za-z0-9_-]+", "_", rep["title"])[:60]
    if a.get("format") == "pdf":
        try:
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import A4, landscape
            from reportlab.lib.styles import getSampleStyleSheet
            from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
        except ImportError:
            return err("PDF export needs reportlab. Run: pip install reportlab", 501)
        buf = io.BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=30, rightMargin=30, topMargin=30, bottomMargin=30)
        st = getSampleStyleSheet()
        tbl = Table([rep["columns"]] + [[str(c) for c in r] for r in rep["rows"]], repeatRows=1)
        tbl.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f4c5c")),
                                 ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTSIZE", (0, 0), (-1, -1), 8),
                                 ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                                 ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#eef4f6")])]))
        doc.build([Paragraph(settings()["institution"], st["Title"]), Paragraph(rep["title"], st["Heading2"]),
                   Paragraph(f"Generated {datetime.now():%Y-%m-%d %H:%M} | {rep['summary']}", st["Normal"]), Spacer(1, 10), tbl])
        return Response(buf.getvalue(), mimetype="application/pdf",
                        headers={"Content-Disposition": f"attachment; filename={fname}.pdf"})
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow([rep["title"]])
    w.writerow(rep["columns"])
    w.writerows(rep["rows"])
    w.writerow([])
    w.writerow([rep["summary"]])
    return Response("\ufeff" + out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename={fname}.csv"})


if __name__ == "__main__":
    face_engine.ensure_assets()
    init_db()
    print("\n  Smart Attendance System running at  http://127.0.0.1:5000   (login: admin / admin123)\n")
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
