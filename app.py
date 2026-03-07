"""
Smart Study Planner - Main Flask Application
A premium SaaS-style study management platform
"""

import os
import json
import io
import base64
from datetime import datetime, timedelta
from functools import wraps
from dotenv import load_dotenv
from PIL import Image

load_dotenv()

from flask import (Flask, render_template, request, redirect, url_for,
                   session, flash, jsonify)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

from models import get_db, init_db
from utils import (generate_invite_code, get_student_by_user_id, award_xp,
                   update_streak, generate_study_plan, generate_notes_content,
                   generate_weekly_report, get_student_analytics,
                   create_revision_tasks, generate_mcq_questions)

app = Flask(__name__)
@app.context_processor
def inject_user_data():
    profile_photo = None
    if 'user_id' in session:
        db = get_db()
        user = db.execute('SELECT profile_photo FROM users WHERE id=?', (session['user_id'],)).fetchone()
        if user:
            profile_photo = user['profile_photo']
        db.close()
    return dict(profile_photo=profile_photo)

app.secret_key = os.environ.get('SECRET_KEY', 'default-dev-secret-key')
app.config['UPLOAD_FOLDER'] = 'static/uploads'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB

ALLOWED_EXTENSIONS = {'pdf', 'png', 'jpg', 'jpeg', 'txt'}


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


# ─── Auth Decorators ──────────────────────────────────────────────────────────

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated


def student_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        if session.get('role') != 'student':
            flash('Access denied. Students only.', 'error')
            return redirect(url_for('dashboard'))
        return f(*args, **kwargs)
    return decorated


def parent_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        if session.get('role') != 'parent':
            flash('Access denied. Parents only.', 'error')
            return redirect(url_for('dashboard'))
        return f(*args, **kwargs)
    return decorated


# ─── Landing Page ─────────────────────────────────────────────────────────────

@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return render_template('index.html')


# ─── Authentication ───────────────────────────────────────────────────────────

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        name = request.form['name'].strip()
        email = request.form['email'].strip().lower()
        password = request.form['password']
        role = request.form['role']
        invite_code = request.form.get('invite_code', '').strip()

        if not name or not email or not password:
            flash('All fields are required.', 'error')
            return render_template('signup.html')

        db = get_db()
        existing = db.execute('SELECT id FROM users WHERE email=?', (email,)).fetchone()
        if existing:
            flash('Email already registered.', 'error')
            db.close()
            return render_template('signup.html')

        hashed = generate_password_hash(password)
        db.execute('INSERT INTO users (name, email, password, role) VALUES (?,?,?,?)',
                   (name, email, hashed, role))
        user = db.execute('SELECT id FROM users WHERE email=?', (email,)).fetchone()
        user_id = user['id']

        if role == 'student':
            code = generate_invite_code()
            db.execute('INSERT INTO students (user_id, invite_code) VALUES (?,?)',
                       (user_id, code))
        elif role == 'parent':
            student_id = None
            if invite_code:
                student = db.execute('SELECT id FROM students WHERE invite_code=?',
                                     (invite_code,)).fetchone()
                if student:
                    student_id = student['id']
            db.execute('INSERT INTO parents (user_id, student_id) VALUES (?,?)',
                       (user_id, student_id))

        db.commit()
        db.close()
        flash('Account created successfully! Please login.', 'success')
        return redirect(url_for('login'))

    return render_template('signup.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email'].strip().lower()
        password = request.form['password']

        db = get_db()
        user = db.execute('SELECT * FROM users WHERE email=?', (email,)).fetchone()
        db.close()

        if user and check_password_hash(user['password'], password):
            session['user_id'] = user['id']
            session['name'] = user['name']
            session['email'] = user['email']
            session['role'] = user['role']
            flash(f'Welcome back, {user["name"]}!', 'success')
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid email or password.', 'error')

    return render_template('login.html')


@app.route('/logout')
def logout():
    session.clear()
    flash('Logged out successfully.', 'success')
    return redirect(url_for('index'))


# ─── Dashboard ────────────────────────────────────────────────────────────────

@app.route('/dashboard')
@login_required
def dashboard():
    db = get_db()
    user_id = session['user_id']
    role = session['role']

    if role == 'student':
        student = db.execute('SELECT * FROM students WHERE user_id=?', (user_id,)).fetchone()
        if not student:
            db.close()
            return redirect(url_for('logout'))

        student_id = student['id']
        today = datetime.now().date().isoformat()

        # Today's tasks
        today_tasks = db.execute('''SELECT t.*, s.name as subject_name, s.color 
            FROM tasks t LEFT JOIN subjects s ON t.subject_id=s.id
            WHERE t.student_id=? AND t.scheduled_date=? ORDER BY t.priority''',
            (student_id, today)).fetchall()

        # Upcoming exams (tasks with type=exam)
        upcoming_exams = db.execute('''SELECT * FROM tasks WHERE student_id=? 
            AND task_type='exam' AND scheduled_date > ? ORDER BY scheduled_date LIMIT 5''',
            (student_id, today)).fetchall()

        # Stats
        total_tasks = db.execute(
            'SELECT COUNT(*) as c FROM tasks WHERE student_id=?', (student_id,)).fetchone()['c']
        done_tasks = db.execute(
            'SELECT COUNT(*) as c FROM tasks WHERE student_id=? AND is_completed=1',
            (student_id,)).fetchone()['c']
        progress = round(done_tasks / max(total_tasks, 1) * 100, 1)

        # Subjects
        subjects = db.execute('SELECT * FROM subjects WHERE student_id=?',
                              (student_id,)).fetchall()

        # Recent badges
        badges = db.execute('SELECT * FROM badges WHERE student_id=? ORDER BY earned_at DESC LIMIT 5',
                            (student_id,)).fetchall()

        # Notifications: pending friend requests
        pending_requests = db.execute('''SELECT fr.*, u.name as sender_name 
            FROM friend_requests fr JOIN students s ON fr.sender_id=s.id
            JOIN users u ON s.user_id=u.id
            WHERE fr.receiver_id=? AND fr.status='pending' ''', (student_id,)).fetchall()

        analytics = get_student_analytics(student_id)
        db.close()

        return render_template('dashboard.html',
                               student=student, today_tasks=today_tasks,
                               upcoming_exams=upcoming_exams, progress=progress,
                               subjects=subjects, badges=badges,
                               pending_requests=pending_requests,
                               analytics=analytics, today=today,
                               done_tasks=done_tasks, total_tasks=total_tasks)

    elif role == 'parent':
        parent = db.execute('SELECT * FROM parents WHERE user_id=?', (user_id,)).fetchone()
        student = None
        student_data = {}
        if parent and parent['student_id']:
            student = db.execute('SELECT s.*, u.name, u.email FROM students s '
                                 'JOIN users u ON s.user_id=u.id WHERE s.id=?',
                                 (parent['student_id'],)).fetchone()
            if student:
                analytics = get_student_analytics(student['id'])
                today = datetime.now().date().isoformat()
                today_tasks = db.execute(
                    'SELECT * FROM tasks WHERE student_id=? AND scheduled_date=?',
                    (student['id'], today)).fetchall()
                student_data = {
                    'analytics': analytics,
                    'today_tasks': today_tasks
                }
        db.close()
        return render_template('parent_dashboard.html',
                               parent=parent, student=student, student_data=student_data)


# ─── Study Plan Generator ─────────────────────────────────────────────────────

@app.route('/planner')
@student_required
def planner():
    db = get_db()
    student = get_student_by_user_id(session['user_id'])
    student_id = student['id']
    today = datetime.now().date().isoformat()

    # Get week's tasks
    week_end = (datetime.now().date() + timedelta(days=7)).isoformat()
    tasks = db.execute('''SELECT t.*, s.name as subject_name, s.color
        FROM tasks t LEFT JOIN subjects s ON t.subject_id=s.id
        WHERE t.student_id=? AND t.scheduled_date BETWEEN ? AND ?
        ORDER BY t.scheduled_date, t.priority''',
        (student_id, today, week_end)).fetchall()

    subjects = db.execute('SELECT * FROM subjects WHERE student_id=?', (student_id,)).fetchall()
    db.close()
    return render_template('planner.html', tasks=tasks, subjects=subjects,
                           student=student, today=today)


@app.route('/generate-plan', methods=['POST'])
@student_required
def generate_plan():
    student = get_student_by_user_id(session['user_id'])
    student_id = student['id']

    exam_date = request.form['exam_date']
    daily_hours = int(request.form.get('daily_hours', 4))
    weak_subjects = request.form.getlist('weak_subjects')

    db = get_db()
    subjects = db.execute('SELECT * FROM subjects WHERE student_id=?', (student_id,)).fetchall()
    db.close()

    if not subjects:
        flash('Please add subjects first before generating a plan.', 'error')
        return redirect(url_for('subjects'))

    success = generate_study_plan(student_id, subjects, exam_date, daily_hours, weak_subjects)
    if success:
        flash('Study plan generated successfully! Check your planner.', 'success')
    else:
        flash('Could not generate plan. Check the exam date.', 'error')
    return redirect(url_for('planner'))


@app.route('/task/add', methods=['POST'])
@student_required
def add_task():
    student = get_student_by_user_id(session['user_id'])
    db = get_db()
    db.execute('''INSERT INTO tasks (student_id, subject_id, title, description, 
        task_type, scheduled_date, duration_minutes, xp_reward, priority)
        VALUES (?,?,?,?,?,?,?,?,?)''',
        (student['id'], request.form.get('subject_id') or None,
         request.form['title'], request.form.get('description', ''),
         request.form.get('task_type', 'study'), request.form['scheduled_date'],
         int(request.form.get('duration', 60)), 10,
         request.form.get('priority', 'medium')))
    db.commit()
    db.close()
    flash('Task added!', 'success')
    return redirect(url_for('planner'))


@app.route('/task/complete/<int:task_id>', methods=['POST'])
@student_required
def complete_task(task_id):
    student = get_student_by_user_id(session['user_id'])
    db = get_db()
    task = db.execute('SELECT * FROM tasks WHERE id=? AND student_id=?',
                      (task_id, student['id'])).fetchone()
    if task and not task['is_completed']:
        db.execute('UPDATE tasks SET is_completed=1, completed_at=CURRENT_TIMESTAMP WHERE id=?',
                   (task_id,))
        db.commit()
        award_xp(student['id'], task['xp_reward'], f'Completed task: {task["title"]}')
        update_streak(student['id'])
    db.close()
    return redirect(request.referrer or url_for('planner'))


@app.route('/task/delete/<int:task_id>', methods=['POST'])
@student_required
def delete_task(task_id):
    student = get_student_by_user_id(session['user_id'])
    db = get_db()
    db.execute('DELETE FROM tasks WHERE id=? AND student_id=?', (task_id, student['id']))
    db.commit()
    db.close()
    flash('Task deleted.', 'success')
    return redirect(request.referrer or url_for('planner'))


# ─── Subjects & Chapters ──────────────────────────────────────────────────────

@app.route('/subjects')
@student_required
def subjects():
    student = get_student_by_user_id(session['user_id'])
    db = get_db()
    subjects_list = db.execute('SELECT * FROM subjects WHERE student_id=?',
                               (student['id'],)).fetchall()
    result = []
    for s in subjects_list:
        chapters = db.execute('SELECT * FROM chapters WHERE subject_id=?', (s['id'],)).fetchall()
        result.append({'subject': s, 'chapters': chapters})
    db.close()
    return render_template('subjects.html', subjects=result, student=student)


@app.route('/subjects/add', methods=['POST'])
@student_required
def add_subject():
    student = get_student_by_user_id(session['user_id'])
    db = get_db()
    db.execute('INSERT INTO subjects (student_id, name, is_weak, color) VALUES (?,?,?,?)',
               (student['id'], request.form['name'],
                1 if request.form.get('is_weak') else 0,
                request.form.get('color', '#6366F1')))
    db.commit()
    db.close()
    flash('Subject added!', 'success')
    return redirect(url_for('subjects'))


@app.route('/subjects/delete/<int:subject_id>', methods=['POST'])
@student_required
def delete_subject(subject_id):
    student = get_student_by_user_id(session['user_id'])
    db = get_db()
    db.execute('DELETE FROM subjects WHERE id=? AND student_id=?', (subject_id, student['id']))
    db.commit()
    db.close()
    flash('Subject deleted.', 'success')
    return redirect(url_for('subjects'))


@app.route('/chapters/add', methods=['POST'])
@student_required
def add_chapter():
    student = get_student_by_user_id(session['user_id'])
    subject_id = request.form['subject_id']
    db = get_db()
    # Verify subject belongs to student
    subject = db.execute('SELECT * FROM subjects WHERE id=? AND student_id=?',
                         (subject_id, student['id'])).fetchone()
    if subject:
        db.execute('INSERT INTO chapters (subject_id, name, difficulty) VALUES (?,?,?)',
                   (subject_id, request.form['name'], request.form.get('difficulty', 'medium')))
        db.execute('UPDATE subjects SET total_chapters=total_chapters+1 WHERE id=?', (subject_id,))
        db.commit()
        flash('Chapter added!', 'success')
    db.close()
    return redirect(url_for('subjects'))


@app.route('/chapters/complete/<int:chapter_id>', methods=['POST'])
@student_required
def complete_chapter(chapter_id):
    student = get_student_by_user_id(session['user_id'])
    db = get_db()
    chapter = db.execute(
        'SELECT c.*, s.student_id FROM chapters c JOIN subjects s ON c.subject_id=s.id WHERE c.id=?',
        (chapter_id,)).fetchone()
    if chapter and chapter['student_id'] == student['id']:
        db.execute('UPDATE chapters SET is_completed=1, completion_percent=100 WHERE id=?',
                   (chapter_id,))
        db.execute('''UPDATE subjects SET completed_chapters=completed_chapters+1 
            WHERE id=?''', (chapter['subject_id'],))
        db.commit()
        award_xp(student['id'], 25, f'Completed chapter: {chapter["name"]}')
        today = datetime.now().date().isoformat()
        create_revision_tasks(student['id'], chapter_id, today)
        flash('Chapter completed! Revision tasks scheduled.', 'success')
    db.close()
    return redirect(url_for('subjects'))


# ─── Notes ────────────────────────────────────────────────────────────────────

@app.route('/notes')
@student_required
def notes():
    student = get_student_by_user_id(session['user_id'])
    db = get_db()
    notes_list = db.execute('''SELECT n.*, s.name as subject_name FROM notes n
        LEFT JOIN subjects s ON n.subject_id=s.id
        WHERE n.student_id=? ORDER BY n.updated_at DESC''', (student['id'],)).fetchall()
    subjects = db.execute('SELECT * FROM subjects WHERE student_id=?', (student['id'],)).fetchall()
    db.close()
    return render_template('notes.html', notes=notes_list, subjects=subjects, student=student)


@app.route('/notes/generate', methods=['POST'])
@student_required
def generate_note():
    student = get_student_by_user_id(session['user_id'])
    topic = request.form['topic']
    note_type = request.form['note_type']
    subject_id = request.form.get('subject_id')

    db = get_db()
    subject_name = 'General'
    if subject_id:
        sub = db.execute('SELECT name FROM subjects WHERE id=?', (subject_id,)).fetchone()
        if sub:
            subject_name = sub['name']

    content = generate_notes_content(topic, note_type, subject_name)
    title = f"{note_type.title()} Notes: {topic}"

    db.execute('INSERT INTO notes (student_id, subject_id, title, content, note_type) VALUES (?,?,?,?,?)',
               (student['id'], subject_id or None, title, content, note_type))
    db.commit()
    db.close()
    flash('Notes generated!', 'success')
    return redirect(url_for('notes'))


@app.route('/api/notes/generate', methods=['POST'])
@student_required
def api_generate_note():
    student = get_student_by_user_id(session['user_id'])
    topic = request.form.get('topic', '')
    note_type = request.form.get('note_type', 'short')
    subject_id = request.form.get('subject_id')

    db = get_db()
    subject_name = 'General'
    if subject_id:
        sub = db.execute('SELECT name FROM subjects WHERE id=?', (subject_id,)).fetchone()
        if sub:
            subject_name = sub['name']

    # Generate the actual note content
    content = generate_notes_content(topic, note_type, subject_name)
    title = f"{note_type.title()} Notes: {topic}"

    # Insert it into the database
    db.execute('INSERT INTO notes (student_id, subject_id, title, content, note_type) VALUES (?,?,?,?,?)',
               (student['id'], subject_id or None, title, content, note_type))
    note_id = db.execute('SELECT last_insert_rowid() as id').fetchone()['id']
    db.commit()
    db.close()
    
    return jsonify({'success': True, 'note_id': note_id})


@app.route('/notes/delete/<int:note_id>', methods=['POST'])
@student_required
def delete_note(note_id):
    student = get_student_by_user_id(session['user_id'])
    db = get_db()
    db.execute('DELETE FROM notes WHERE id=? AND student_id=?', (note_id, student['id']))
    db.commit()
    db.close()
    flash('Note deleted.', 'success')
    return redirect(url_for('notes'))


@app.route('/notes/edit/<int:note_id>', methods=['GET', 'POST'])
@student_required
def edit_note(note_id):
    student = get_student_by_user_id(session['user_id'])
    db = get_db()
    note = db.execute('SELECT * FROM notes WHERE id=? AND student_id=?',
                      (note_id, student['id'])).fetchone()
    if not note:
        db.close()
        return redirect(url_for('notes'))

    if request.method == 'POST':
        db.execute('UPDATE notes SET title=?, content=?, updated_at=CURRENT_TIMESTAMP WHERE id=?',
                   (request.form['title'], request.form['content'], note_id))
        db.commit()
        db.close()
        flash('Note updated!', 'success')
        return redirect(url_for('notes'))

    db.close()
    return render_template('edit_note.html', note=note, student=student)


# ─── Quiz ─────────────────────────────────────────────────────────────────────

@app.route('/quiz')
@student_required
def quiz():
    student = get_student_by_user_id(session['user_id'])
    db = get_db()
    quizzes = db.execute('''SELECT q.*, s.name as subject_name,
        (SELECT COUNT(*) FROM quiz_attempts WHERE quiz_id=q.id AND student_id=?) as attempts,
        (SELECT id FROM quiz_attempts WHERE quiz_id=q.id AND student_id=? ORDER BY attempted_at DESC LIMIT 1) as latest_attempt_id
        FROM quizzes q LEFT JOIN subjects s ON q.subject_id=s.id
        WHERE q.student_id=? ORDER BY q.created_at DESC''',
        (student['id'], student['id'], student['id'])).fetchall()
    subjects = db.execute('SELECT * FROM subjects WHERE student_id=?', (student['id'],)).fetchall()
    db.close()
    return render_template('quiz.html', quizzes=quizzes, subjects=subjects, student=student)


@app.route('/quiz/generate', methods=['POST'])
@student_required
def generate_quiz():
    student = get_student_by_user_id(session['user_id'])
    topic = request.form['topic']
    subject_id = request.form.get('subject_id')
    num_q = int(request.form.get('num_questions', 5))

    db = get_db()
    subject_name = 'General'
    if subject_id:
        sub = db.execute('SELECT name FROM subjects WHERE id=?', (subject_id,)).fetchone()
        if sub:
            subject_name = sub['name']

    db.execute('INSERT INTO quizzes (student_id, subject_id, title, quiz_type, total_questions) VALUES (?,?,?,?,?)',
               (student['id'], subject_id or None, f'Quiz: {topic}', 'mcq', num_q))
    quiz_id = db.execute('SELECT last_insert_rowid() as id').fetchone()['id']

    questions = generate_mcq_questions(subject_name, topic, num_q)
    for q in questions:
        db.execute('''INSERT INTO questions (quiz_id, question_text, option_a, option_b, option_c, option_d, correct_answer, explanation)
            VALUES (?,?,?,?,?,?,?,?)''',
            (quiz_id, q['question'], q['options'][0], q['options'][1],
             q['options'][2], q['options'][3], q['correct'], q['explanation']))

    db.commit()
    db.close()
    flash('Quiz generated!', 'success')
    return redirect(url_for('take_quiz', quiz_id=quiz_id))


@app.route('/quiz/<int:quiz_id>')
@student_required
def take_quiz(quiz_id):
    student = get_student_by_user_id(session['user_id'])
    db = get_db()
    quiz = db.execute('SELECT * FROM quizzes WHERE id=? AND student_id=?',
                      (quiz_id, student['id'])).fetchone()
    if not quiz:
        db.close()
        return redirect(url_for('quiz'))
    questions = db.execute('SELECT * FROM questions WHERE quiz_id=?', (quiz_id,)).fetchall()
    db.close()
    return render_template('take_quiz.html', quiz=quiz, questions=questions, student=student)


@app.route('/quiz/<int:quiz_id>/submit', methods=['POST'])
@student_required
def submit_quiz(quiz_id):
    student = get_student_by_user_id(session['user_id'])
    db = get_db()
    questions = db.execute('SELECT * FROM questions WHERE quiz_id=?', (quiz_id,)).fetchall()

    score = 0
    total = len(questions)
    user_answers = {}
    for q in questions:
        answer = request.form.get(f'q_{q["id"]}', '')
        user_answers[q['id']] = answer
        if answer.upper() == q['correct_answer'].upper():
            score += 1

    percentage = round(score / max(total, 1) * 100, 1)
    
    # Store the attempt
    cursor = db.execute('INSERT INTO quiz_attempts (quiz_id, student_id, score, total, percentage) VALUES (?,?,?,?,?)',
               (quiz_id, student['id'], score, total, percentage))
    
    # Get the ID of the attempt we just inserted. 
    # LibsqlProxyConnection doesn't have lastrowid on the connection itself, 
    # but our proxy execute should return a cursor if it's local sqlite, 
    # or we might need another way for Turso.
    
    # For now, let's get the latest attempt ID for this user/quiz
    attempt = db.execute('SELECT id FROM quiz_attempts WHERE student_id=? AND quiz_id=? ORDER BY attempted_at DESC LIMIT 1',
                         (student['id'], quiz_id)).fetchone()
    attempt_id = attempt['id']

    # Store individual answers
    for q_id, ans in user_answers.items():
        is_correct = 1 if ans.upper() == [q['correct_answer'] for q in questions if q['id'] == q_id][0].upper() else 0
        db.execute('INSERT INTO quiz_answers (attempt_id, question_id, user_answer, is_correct) VALUES (?,?,?,?)',
                   (attempt_id, q_id, ans, is_correct))

    db.commit()

    xp = int(percentage / 10) * 5
    award_xp(student['id'], xp, f'Completed quiz with {percentage}%')
    db.close()
    flash(f'Quiz completed! Score: {score}/{total}', 'success')
    return redirect(url_for('quiz_results', attempt_id=attempt_id))

@app.route('/quiz/results/<int:attempt_id>')
@student_required
def quiz_results(attempt_id):
    student = get_student_by_user_id(session['user_id'])
    db = get_db()
    
    # Verify the attempt exists and belongs to the student
    attempt = db.execute('''SELECT qa.*, q.title as quiz_title, q.subject_id 
                         FROM quiz_attempts qa 
                         JOIN quizzes q ON qa.quiz_id = q.id 
                         WHERE qa.id = ? AND qa.student_id = ?''', 
                         (attempt_id, student['id'])).fetchone()
    
    if not attempt:
        db.close()
        flash('Result not found.', 'error')
        return redirect(url_for('quiz'))

    # Get questions joined with the user's answers for this specific attempt
    questions_and_answers = db.execute('''
        SELECT q.*, an.user_answer, an.is_correct
        FROM questions q
        LEFT JOIN quiz_answers an ON q.id = an.question_id
        WHERE q.quiz_id = ? AND an.attempt_id = ?
    ''', (attempt['quiz_id'], attempt_id)).fetchall()
    
    db.close()
    return render_template('quiz_results.html', attempt=attempt, 
                           questions=questions_and_answers, student=student)


# ─── Analytics ────────────────────────────────────────────────────────────────

@app.route('/analytics')
@student_required
def analytics():
    student = get_student_by_user_id(session['user_id'])
    analytics_data = get_student_analytics(student['id'])
    report = generate_weekly_report(student['id'])
    db = get_db()
    badges = db.execute('SELECT * FROM badges WHERE student_id=?', (student['id'],)).fetchall()
    xp_logs = db.execute('SELECT * FROM xp_logs WHERE student_id=? ORDER BY logged_at DESC LIMIT 10',
                         (student['id'],)).fetchall()
    db.close()
    return render_template('analytics.html', student=student,
                           analytics=analytics_data, report=report,
                           badges=badges, xp_logs=xp_logs)


# ─── Focus Mode ───────────────────────────────────────────────────────────────

@app.route('/focus')
@student_required
def focus():
    student = get_student_by_user_id(session['user_id'])
    db = get_db()
    subjects = db.execute('SELECT * FROM subjects WHERE student_id=?', (student['id'],)).fetchall()
    recent_sessions = db.execute('''SELECT ss.*, s.name as subject_name FROM study_sessions ss
        LEFT JOIN subjects s ON ss.subject_id=s.id
        WHERE ss.student_id=? ORDER BY ss.session_date DESC LIMIT 10''',
        (student['id'],)).fetchall()
    db.close()
    return render_template('focus.html', student=student, subjects=subjects,
                           recent_sessions=recent_sessions)


@app.route('/focus/log', methods=['POST'])
@student_required
def log_focus_session():
    student = get_student_by_user_id(session['user_id'])
    db = get_db()
    today = datetime.now().date().isoformat()
    duration = int(request.form.get('duration', 25))
    subject_id = request.form.get('subject_id') or None
    session_type = request.form.get('session_type', 'pomodoro')

    db.execute('''INSERT INTO study_sessions (student_id, subject_id, duration_minutes, session_type, session_date)
        VALUES (?,?,?,?,?)''', (student['id'], subject_id, duration, session_type, today))
    db.commit()
    db.close()

    xp = duration // 5
    award_xp(student['id'], xp, f'Focus session: {duration} minutes')
    update_streak(student['id'])
    return jsonify({'success': True, 'xp': xp})


# ─── Resources ────────────────────────────────────────────────────────────────

@app.route('/resources')
@student_required
def resources():
    student = get_student_by_user_id(session['user_id'])
    db = get_db()
    resources_list = db.execute('''SELECT r.*, s.name as subject_name FROM resources r
        LEFT JOIN subjects s ON r.subject_id=s.id
        WHERE r.student_id=? ORDER BY r.uploaded_at DESC''', (student['id'],)).fetchall()
    subjects = db.execute('SELECT * FROM subjects WHERE student_id=?', (student['id'],)).fetchall()
    db.close()
    return render_template('resources.html', resources=resources_list,
                           subjects=subjects, student=student)


@app.route('/resources/add', methods=['POST'])
@student_required
def add_resource():
    student = get_student_by_user_id(session['user_id'])
    db = get_db()
    title = request.form['title']
    resource_type = request.form['resource_type']
    subject_id = request.form.get('subject_id') or None
    description = request.form.get('description', '')
    url = request.form.get('url', '')
    filename = None

    if resource_type == 'pdf' and 'file' in request.files:
        file = request.files['file']
        if file and allowed_file(file.filename):
            filename = secure_filename(file.filename)
            os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
            file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))

    db.execute('''INSERT INTO resources (student_id, subject_id, title, resource_type, url, filename, description)
        VALUES (?,?,?,?,?,?,?)''', (student['id'], subject_id, title, resource_type, url, filename, description))
    db.commit()
    db.close()
    flash('Resource added!', 'success')
    return redirect(url_for('resources'))


@app.route('/resources/delete/<int:resource_id>', methods=['POST'])
@student_required
def delete_resource(resource_id):
    student = get_student_by_user_id(session['user_id'])
    db = get_db()
    db.execute('DELETE FROM resources WHERE id=? AND student_id=?', (resource_id, student['id']))
    db.commit()
    db.close()
    flash('Resource deleted.', 'success')
    return redirect(url_for('resources'))


# ─── Groups & Friends ─────────────────────────────────────────────────────────

@app.route('/groups')
@student_required
def groups():
    student = get_student_by_user_id(session['user_id'])
    db = get_db()

    # My groups
    my_groups = db.execute('''SELECT sg.*, u.name as creator_name, sg.invite_code,
        (SELECT COUNT(*) FROM group_members WHERE group_id=sg.id) as member_count
        FROM study_groups sg JOIN students s ON sg.created_by=s.id
        JOIN users u ON s.user_id=u.id
        WHERE sg.id IN (SELECT group_id FROM group_members WHERE student_id=?)''',
        (student['id'],)).fetchall()

    # Friends
    friends_list = db.execute('''SELECT s.*, u.name, u.email FROM friends f
        JOIN students s ON f.friend_id=s.id JOIN users u ON s.user_id=u.id
        WHERE f.student_id=?''', (student['id'],)).fetchall()

    # Pending requests
    pending = db.execute('''SELECT fr.*, u.name as sender_name FROM friend_requests fr
        JOIN students s ON fr.sender_id=s.id JOIN users u ON s.user_id=u.id
        WHERE fr.receiver_id=? AND fr.status='pending' ''', (student['id'],)).fetchall()

    db.close()
    return render_template('groups.html', student=student, my_groups=my_groups,
                           friends=friends_list, pending_requests=pending)


@app.route('/friends/send', methods=['POST'])
@student_required
def send_friend_request():
    student = get_student_by_user_id(session['user_id'])
    email = request.form['email'].strip().lower()
    db = get_db()
    target_user = db.execute('SELECT * FROM users WHERE email=? AND role="student"', (email,)).fetchone()
    if target_user:
        target_student = db.execute('SELECT * FROM students WHERE user_id=?',
                                    (target_user['id'],)).fetchone()
        if target_student and target_student['id'] != student['id']:
            existing = db.execute('''SELECT * FROM friend_requests 
                WHERE sender_id=? AND receiver_id=? AND status='pending' ''',
                (student['id'], target_student['id'])).fetchone()
            if not existing:
                db.execute('INSERT INTO friend_requests (sender_id, receiver_id) VALUES (?,?)',
                           (student['id'], target_student['id']))
                db.commit()
                flash('Friend request sent!', 'success')
            else:
                flash('Request already sent.', 'info')
        else:
            flash('Cannot send request to yourself.', 'error')
    else:
        flash('Student not found.', 'error')
    db.close()
    return redirect(url_for('groups'))


@app.route('/friends/accept/<int:request_id>', methods=['POST'])
@student_required
def accept_friend(request_id):
    student = get_student_by_user_id(session['user_id'])
    db = get_db()
    fr = db.execute('SELECT * FROM friend_requests WHERE id=? AND receiver_id=?',
                    (request_id, student['id'])).fetchone()
    if fr:
        db.execute("UPDATE friend_requests SET status='accepted' WHERE id=?", (request_id,))
        db.execute('INSERT INTO friends (student_id, friend_id) VALUES (?,?)',
                   (student['id'], fr['sender_id']))
        db.execute('INSERT INTO friends (student_id, friend_id) VALUES (?,?)',
                   (fr['sender_id'], student['id']))
        db.commit()
        flash('Friend request accepted!', 'success')
    db.close()
    return redirect(url_for('groups'))


@app.route('/groups/create', methods=['POST'])
@student_required
def create_group():
    student = get_student_by_user_id(session['user_id'])
    db = get_db()
    import random
    import string
    invite_code = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
    
    db.execute('INSERT INTO study_groups (name, created_by, description, invite_code) VALUES (?,?,?,?)',
               (request.form['name'], student['id'], request.form.get('description', ''), invite_code))
    group_id = db.execute('SELECT last_insert_rowid() as id').fetchone()['id']
    db.execute('INSERT INTO group_members (group_id, student_id) VALUES (?,?)',
               (group_id, student['id']))
    db.commit()
    db.close()
    flash('Study group created!', 'success')
    return redirect(url_for('groups'))


@app.route('/groups/join', methods=['POST'])
@student_required
def join_group():
    student = get_student_by_user_id(session['user_id'])
    invite_code = request.form.get('invite_code', '').strip().upper()
    db = get_db()
    
    group = db.execute('SELECT * FROM study_groups WHERE invite_code=?', (invite_code,)).fetchone()
    if group:
        existing = db.execute('SELECT * FROM group_members WHERE group_id=? AND student_id=?',
                              (group['id'], student['id'])).fetchone()
        if not existing:
            db.execute('INSERT INTO group_members (group_id, student_id) VALUES (?,?)',
                       (group['id'], student['id']))
            db.commit()
            flash(f"Successfully joined {group['name']}!", 'success')
        else:
            flash("You are already a member of this group.", 'info')
    else:
        flash("Invalid invite code.", 'error')
        
    db.close()
    return redirect(url_for('groups'))


@app.route('/group/<int:group_id>')
@student_required
def group_dashboard(group_id):
    student = get_student_by_user_id(session['user_id'])
    db = get_db()
    
    # 1. Verify membership and get group details
    group = db.execute('SELECT * FROM study_groups WHERE id=?', (group_id,)).fetchone()
    if not group:
        flash("Group not found.", "error")
        return redirect(url_for('groups'))
        
    is_member = db.execute('SELECT * FROM group_members WHERE group_id=? AND student_id=?',
                           (group_id, student['id'])).fetchone()
    if not is_member:
        flash("You are not a member of this group.", "error")
        return redirect(url_for('groups'))
        
    # 2. Leaderboard: Get all members and their XP
    leaderboard = db.execute('''
        SELECT s.id, u.name, s.xp, s.level, s.streak 
        FROM students s
        JOIN users u ON s.user_id = u.id
        JOIN group_members gm ON s.id = gm.student_id
        WHERE gm.group_id = ?
        ORDER BY s.xp DESC
    ''', (group_id,)).fetchall()
    
    # 3. Activity Feed: Get recent XP logs from all group members
    activities = db.execute('''
        SELECT xl.xp_gained, xl.reason, xl.logged_at, u.name 
        FROM xp_logs xl
        JOIN students s ON xl.student_id = s.id
        JOIN users u ON s.user_id = u.id
        JOIN group_members gm ON s.id = gm.student_id
        WHERE gm.group_id = ?
        ORDER BY xl.logged_at DESC
        LIMIT 20
    ''', (group_id,)).fetchall()
    
    db.close()
    return render_template('group_dashboard.html', student=student, group=group, 
                           leaderboard=leaderboard, activities=activities)


# ─── Settings ─────────────────────────────────────────────────────────────────

@app.route('/settings', methods=['GET', 'POST'])
@login_required
def settings():
    import os
    from werkzeug.utils import secure_filename
    
    db = get_db()
    user = db.execute('SELECT * FROM users WHERE id=?', (session['user_id'],)).fetchone()
    student = None
    if session['role'] == 'student':
        student = db.execute('SELECT * FROM students WHERE user_id=?',
                             (session['user_id'],)).fetchone()

    if request.method == 'POST':
        name = request.form.get('name', user['name'])
        db.execute('UPDATE users SET name=? WHERE id=?', (name, session['user_id']))
        session['name'] = name

        if student:
            db.execute('''UPDATE students SET class_name=?, board=?, target_exam=?, daily_hours=?
                WHERE user_id=?''',
                (request.form.get('class_name', ''),
                 request.form.get('board', ''),
                 request.form.get('target_exam', ''),
                 int(request.form.get('daily_hours', 4)),
                 session['user_id']))

        new_pass = request.form.get('new_password', '')
        if new_pass:
            db.execute('UPDATE users SET password=? WHERE id=?',
                       (generate_password_hash(new_pass), session['user_id']))

        # Handle profile photo upload with Base64 storage for Vercel compatibility
        photo = request.files.get('profile_photo')
        if photo and photo.filename != '':
            try:
                # Read image and open with Pillow
                img = Image.open(photo.stream)
                
                # Convert to RGB if necessary (e.g. for RGBA/PNG with transparency)
                if img.mode in ("RGBA", "P"):
                    img = img.convert("RGB")
                
                # Resize image (max 400x400)
                img.thumbnail((400, 400), Image.Resampling.LANCZOS)
                
                # Save to bytes buffer
                buffer = io.BytesIO()
                img.save(buffer, format="JPEG", quality=85)
                img_str = base64.b64encode(buffer.getvalue()).decode()
                data_uri = f"data:image/jpeg;base64,{img_str}"
                
                # Save the Base64 data URI to db
                db.execute('UPDATE users SET profile_photo=? WHERE id=?', (data_uri, session['user_id']))
                # Note: No longer storing in session to keep cookie size small
            except Exception as e:
                print(f"Error processing profile photo: {e}")
                flash('Error processing photo. Please try a different image.', 'error')

        db.commit()
        flash('Settings saved!', 'success')
        return redirect(url_for('settings'))

    db.close()
    return render_template('settings.html', user=user, student=student)


# ─── Contact Us ───────────────────────────────────────────────────────────────

@app.route('/contact', methods=['GET', 'POST'])
def contact():
    db = get_db()
    user = None
    if session.get('user_id'):
        user = db.execute('SELECT * FROM users WHERE id=?', (session['user_id'],)).fetchone()
    db.close()

    if request.method == 'POST':
        # Simulated sending message flow
        flash('Thank you for reaching out! We will get back to you shortly.', 'success')
        return redirect(url_for('contact'))

    return render_template('contact.html', user=user)


# ─── API endpoints for JS ─────────────────────────────────────────────────────

@app.route('/api/tasks')
@student_required
def api_tasks():
    student = get_student_by_user_id(session['user_id'])
    db = get_db()
    tasks = db.execute('''SELECT t.*, s.name as subject_name, s.color FROM tasks t
        LEFT JOIN subjects s ON t.subject_id=s.id
        WHERE t.student_id=?''', (student['id'],)).fetchall()
    db.close()
    return jsonify([dict(t) for t in tasks])


@app.route('/api/revision-tasks')
@student_required
def api_revision():
    student = get_student_by_user_id(session['user_id'])
    db = get_db()
    today = datetime.now().date().isoformat()
    tasks = db.execute('''SELECT rt.*, c.name as chapter_name FROM revision_tasks rt
        JOIN chapters c ON rt.chapter_id=c.id
        WHERE rt.student_id=? AND rt.scheduled_date <= ? AND rt.is_completed=0
        ORDER BY rt.scheduled_date''', (student['id'], today)).fetchall()
    db.close()
    return jsonify([dict(t) for t in tasks])


@app.route('/api/revision/complete/<int:task_id>', methods=['POST'])
@student_required
def complete_revision(task_id):
    student = get_student_by_user_id(session['user_id'])
    db = get_db()
    db.execute('UPDATE revision_tasks SET is_completed=1 WHERE id=? AND student_id=?',
               (task_id, student['id']))
    db.commit()
    db.close()
    award_xp(student['id'], 15, 'Completed revision task')
    return jsonify({'success': True})


if __name__ == '__main__':
    os.makedirs('static/uploads', exist_ok=True)
    os.makedirs('static/profile_pics', exist_ok=True)
    init_db()
    app.run(debug=True, host='0.0.0.0', port=5000)
