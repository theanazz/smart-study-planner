"""
Database models and schema for Smart Study Planner
"""
import os
import sqlite3
import urllib.parse
try:
    import libsql_client
except ImportError:
    libsql_client = None

# Define the local database fallback
DATABASE = os.environ.get('DATABASE_PATH', 'database.db')

class LibsqlProxyConnection:
    """A minimal proxy to make libsql_client act like sqlite3 for this app."""
    def __init__(self, client):
        self.client = client
        self.row_factory = sqlite3.Row

    def cursor(self):
        return self

    def execute(self, query, params=()):
        # Convert sqlite3 ? placeholders to libsql ? placeholders (which are the same)
        # But libsql_client expects params as a list/tuple
        try:
            rs = self.client.execute(query, list(params))
            return LibsqlProxyCursor(rs.rows, rs.columns)
        except Exception as e:
            print(f"LIBSQL EXECUTE ERROR: {str(e)} | QUERY: {query}")
            raise e

    def executemany(self, query, param_seq):
        batch = []
        for params in param_seq:
            batch.append(libsql_client.Statement(query, list(params)))
        self.client.batch(batch)

    def commit(self):
        # Libsql client execute() is auto-committing over HTTP
        pass
        
    def close(self):
        self.client.close()

class LibsqlProxyCursor:
    def __init__(self, rows, columns):
        # Convert Libsql rows to dictionary-like objects that support string indices
        self.results = []
        for r in rows:
            row_dict = {}
            for i, col_name in enumerate(columns):
                row_dict[col_name] = r[i]
            self.results.append(row_dict)
        self.idx = 0
        
    def fetchone(self):
        if self.results and self.idx < len(self.results):
            res = self.results[self.idx]
            self.idx += 1
            return res
        return None
        
    def fetchall(self):
        return self.results

def get_db():
    turso_url = os.environ.get('TURSO_DB_URL')
    turso_token = os.environ.get('TURSO_AUTH_TOKEN')
    
    # Aggressive sanitization
    if turso_token:
        turso_token = str(turso_token).strip().strip('"').strip("'").strip()
    if turso_url:
        turso_url = str(turso_url).strip().strip('"').strip("'").strip().rstrip('/')
        # Force HTTPS for Vercel Serverless consistency
        if turso_url.startswith("libsql://"):
            turso_url = turso_url.replace("libsql://", "https://", 1)
        elif not turso_url.startswith("http"):
            turso_url = f"https://{turso_url}"
    
    if turso_url and turso_token and libsql_client:
        try:
            client = libsql_client.create_client_sync(url=turso_url, auth_token=turso_token)
            return LibsqlProxyConnection(client)
        except Exception as e:
            # DO NOT fallback quietly. Raise the error so the user knows Turso failed!
            print(f"CRITICAL ERROR: Failed to connect to Turso at {turso_url}")
            print(f"ERROR DETAILS: {str(e)}")
            raise e
            
    # Fallback to local SQLite only if Turso is NOT configured
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()

    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'student',
        profile_photo TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')

    c.execute('''CREATE TABLE IF NOT EXISTS students (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER UNIQUE NOT NULL,
        class_name TEXT,
        board TEXT,
        target_exam TEXT,
        daily_hours INTEGER DEFAULT 4,
        xp INTEGER DEFAULT 0,
        level INTEGER DEFAULT 1,
        streak INTEGER DEFAULT 0,
        last_study_date TEXT,
        invite_code TEXT UNIQUE,
        FOREIGN KEY (user_id) REFERENCES users(id))''')

    c.execute('''CREATE TABLE IF NOT EXISTS parents (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER UNIQUE NOT NULL,
        student_id INTEGER,
        FOREIGN KEY (user_id) REFERENCES users(id),
        FOREIGN KEY (student_id) REFERENCES students(id))''')

    c.execute('''CREATE TABLE IF NOT EXISTS subjects (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        is_weak INTEGER DEFAULT 0,
        color TEXT DEFAULT '#6366F1',
        total_chapters INTEGER DEFAULT 0,
        completed_chapters INTEGER DEFAULT 0,
        FOREIGN KEY (student_id) REFERENCES students(id))''')

    c.execute('''CREATE TABLE IF NOT EXISTS chapters (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        subject_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        difficulty TEXT DEFAULT 'medium',
        is_completed INTEGER DEFAULT 0,
        completion_percent INTEGER DEFAULT 0,
        FOREIGN KEY (subject_id) REFERENCES subjects(id))''')

    c.execute('''CREATE TABLE IF NOT EXISTS tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER NOT NULL,
        subject_id INTEGER,
        chapter_id INTEGER,
        title TEXT NOT NULL,
        description TEXT,
        task_type TEXT DEFAULT 'study',
        scheduled_date TEXT NOT NULL,
        duration_minutes INTEGER DEFAULT 60,
        is_completed INTEGER DEFAULT 0,
        completed_at TIMESTAMP,
        xp_reward INTEGER DEFAULT 10,
        priority TEXT DEFAULT 'medium',
        FOREIGN KEY (student_id) REFERENCES students(id))''')

    c.execute('''CREATE TABLE IF NOT EXISTS revision_tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER NOT NULL,
        chapter_id INTEGER NOT NULL,
        revision_number INTEGER DEFAULT 1,
        scheduled_date TEXT NOT NULL,
        is_completed INTEGER DEFAULT 0,
        FOREIGN KEY (student_id) REFERENCES students(id))''')

    c.execute('''CREATE TABLE IF NOT EXISTS quizzes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER NOT NULL,
        subject_id INTEGER,
        title TEXT NOT NULL,
        quiz_type TEXT DEFAULT 'mcq',
        total_questions INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (student_id) REFERENCES students(id))''')

    c.execute('''CREATE TABLE IF NOT EXISTS questions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        quiz_id INTEGER NOT NULL,
        question_text TEXT NOT NULL,
        option_a TEXT,
        option_b TEXT,
        option_c TEXT,
        option_d TEXT,
        correct_answer TEXT NOT NULL,
        explanation TEXT,
        FOREIGN KEY (quiz_id) REFERENCES quizzes(id))''')

    c.execute('''CREATE TABLE IF NOT EXISTS quiz_attempts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        quiz_id INTEGER NOT NULL,
        student_id INTEGER NOT NULL,
        score INTEGER DEFAULT 0,
        total INTEGER DEFAULT 0,
        percentage REAL DEFAULT 0,
        attempted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (quiz_id) REFERENCES quizzes(id))''')

    c.execute('''CREATE TABLE IF NOT EXISTS quiz_answers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        attempt_id INTEGER NOT NULL,
        question_id INTEGER NOT NULL,
        user_answer TEXT,
        is_correct INTEGER,
        FOREIGN KEY (attempt_id) REFERENCES quiz_attempts(id),
        FOREIGN KEY (question_id) REFERENCES questions(id))''')

    c.execute('''CREATE TABLE IF NOT EXISTS notes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER NOT NULL,
        subject_id INTEGER,
        title TEXT NOT NULL,
        content TEXT,
        note_type TEXT DEFAULT 'short',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (student_id) REFERENCES students(id))''')

    c.execute('''CREATE TABLE IF NOT EXISTS study_sessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER NOT NULL,
        subject_id INTEGER,
        duration_minutes INTEGER NOT NULL,
        session_type TEXT DEFAULT 'pomodoro',
        focus_score INTEGER DEFAULT 100,
        session_date TEXT NOT NULL,
        FOREIGN KEY (student_id) REFERENCES students(id))''')

    c.execute('''CREATE TABLE IF NOT EXISTS xp_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER NOT NULL,
        xp_gained INTEGER NOT NULL,
        reason TEXT,
        logged_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (student_id) REFERENCES students(id))''')

    c.execute('''CREATE TABLE IF NOT EXISTS badges (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER NOT NULL,
        badge_name TEXT NOT NULL,
        badge_icon TEXT DEFAULT '🏆',
        earned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (student_id) REFERENCES students(id))''')

    c.execute('''CREATE TABLE IF NOT EXISTS weekly_reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER NOT NULL,
        week_start TEXT NOT NULL,
        week_end TEXT NOT NULL,
        completed_tasks INTEGER DEFAULT 0,
        missed_tasks INTEGER DEFAULT 0,
        total_hours REAL DEFAULT 0,
        xp_earned INTEGER DEFAULT 0,
        report_data TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (student_id) REFERENCES students(id))''')

    c.execute('''CREATE TABLE IF NOT EXISTS friend_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sender_id INTEGER NOT NULL,
        receiver_id INTEGER NOT NULL,
        status TEXT DEFAULT 'pending',
        sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')

    c.execute('''CREATE TABLE IF NOT EXISTS friends (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER NOT NULL,
        friend_id INTEGER NOT NULL,
        since TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')

    c.execute('''CREATE TABLE IF NOT EXISTS study_groups (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        created_by INTEGER NOT NULL,
        description TEXT,
        group_streak INTEGER DEFAULT 0,
        invite_code TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')

    c.execute('''CREATE TABLE IF NOT EXISTS group_members (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_id INTEGER NOT NULL,
        student_id INTEGER NOT NULL,
        joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')

    c.execute('''CREATE TABLE IF NOT EXISTS resources (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER NOT NULL,
        subject_id INTEGER,
        title TEXT NOT NULL,
        resource_type TEXT DEFAULT 'link',
        url TEXT,
        filename TEXT,
        description TEXT,
        uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (student_id) REFERENCES students(id))''')

    conn.commit()
    conn.close()
