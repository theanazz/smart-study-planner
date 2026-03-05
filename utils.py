"""
Utility functions: AI simulation, gamification, report generation
"""
import random
import string
import json
from datetime import datetime, timedelta
from models import get_db


def generate_invite_code():
    """Generate a unique invite code for parent linking"""
    return ''.join(random.choices(string.ascii_uppercase + string.digits, k=8))


def get_student_by_user_id(user_id):
    """Get student record by user_id"""
    db = get_db()
    student = db.execute('SELECT * FROM students WHERE user_id=?', (user_id,)).fetchone()
    db.close()
    return student


def award_xp(student_id, xp, reason):
    """Award XP to student and check for level up"""
    db = get_db()
    db.execute('UPDATE students SET xp = xp + ? WHERE id=?', (xp, student_id))
    db.execute('INSERT INTO xp_logs (student_id, xp_gained, reason) VALUES (?,?,?)',
               (student_id, xp, reason))
    # Update level (every 100 XP = 1 level)
    student = db.execute('SELECT xp FROM students WHERE id=?', (student_id,)).fetchone()
    if student:
        new_level = (student['xp'] // 100) + 1
        db.execute('UPDATE students SET level=? WHERE id=?', (new_level, student_id))
    db.commit()
    db.close()
    check_badges(student_id)


def update_streak(student_id):
    """Update daily study streak"""
    db = get_db()
    student = db.execute('SELECT * FROM students WHERE id=?', (student_id,)).fetchone()
    if student:
        today = datetime.now().date().isoformat()
        last_date = student['last_study_date']
        if last_date:
            yesterday = (datetime.now().date() - timedelta(days=1)).isoformat()
            if last_date == today:
                pass  # Already updated today
            elif last_date == yesterday:
                db.execute('UPDATE students SET streak=streak+1, last_study_date=? WHERE id=?',
                           (today, student_id))
            else:
                db.execute('UPDATE students SET streak=1, last_study_date=? WHERE id=?',
                           (today, student_id))
        else:
            db.execute('UPDATE students SET streak=1, last_study_date=? WHERE id=?',
                       (today, student_id))
        db.commit()
    db.close()
    check_badges(student_id)


def check_badges(student_id):
    """Check and award badges based on achievements"""
    db = get_db()
    student = db.execute('SELECT * FROM students WHERE id=?', (student_id,)).fetchone()
    if not student:
        db.close()
        return

    existing = [r['badge_name'] for r in db.execute(
        'SELECT badge_name FROM badges WHERE student_id=?', (student_id,)).fetchall()]

    def award_badge(name, icon):
        if name not in existing:
            db.execute('INSERT INTO badges (student_id, badge_name, badge_icon) VALUES (?,?,?)',
                       (student_id, name, icon))

    # Streak badges
    if student['streak'] >= 7:
        award_badge('7-Day Streak', '🔥')
    if student['streak'] >= 30:
        award_badge('30-Day Streak', '⚡')

    # Level badges
    if student['level'] >= 5:
        award_badge('Rising Star', '⭐')
    if student['level'] >= 10:
        award_badge('Study Champion', '🏆')

    # Quiz master
    quiz_count = db.execute(
        'SELECT COUNT(*) as c FROM quiz_attempts WHERE student_id=? AND percentage>=80',
        (student_id,)).fetchone()
    if quiz_count and quiz_count['c'] >= 5:
        award_badge('Quiz Master', '🧠')

    # Revision king
    rev_count = db.execute(
        'SELECT COUNT(*) as c FROM revision_tasks WHERE student_id=? AND is_completed=1',
        (student_id,)).fetchone()
    if rev_count and rev_count['c'] >= 20:
        award_badge('Revision King', '👑')

    db.commit()
    db.close()


def generate_study_plan(student_id, subjects, exam_date, daily_hours, weak_subjects):
    """
    AI-simulated study plan generator using rule-based logic.
    Distributes subjects across days, giving more time to weak subjects.
    """
    db = get_db()
    today = datetime.now().date()
    exam = datetime.strptime(exam_date, '%Y-%m-%d').date()
    days_left = (exam - today).days

    if days_left <= 0:
        db.close()
        return False

    # Calculate time allocation per subject
    total_subjects = len(subjects)
    if total_subjects == 0:
        db.close()
        return False

    # Base allocation: equal split, weak subjects get 1.5x
    base_weight = 1.0
    weak_weight = 1.5
    weights = {}
    for s in subjects:
        weights[s['id']] = weak_weight if s['name'] in weak_subjects else base_weight

    total_weight = sum(weights.values())

    # Generate daily tasks
    current_date = today
    subject_cycle = list(subjects)
    task_index = 0

    tasks_to_add = []
    for day_offset in range(min(days_left, 90)):  # Plan up to 90 days
        task_date = (today + timedelta(days=day_offset)).isoformat()
        day_minutes = daily_hours * 60

        for s in subjects:
            # Allocate time proportionally
            alloc_minutes = int((weights[s['id']] / total_weight) * day_minutes)
            if alloc_minutes < 30:
                alloc_minutes = 30

            task_type = 'study'
            if day_offset % 7 == 6:  # Sunday = revision
                task_type = 'revision'
            elif day_offset % 3 == 2:  # Every 3rd day = practice
                task_type = 'practice'

            xp = 15 if s['name'] in weak_subjects else 10

            tasks_to_add.append((
                student_id, s['id'], None,
                f"{task_type.title()}: {s['name']}",
                f"Focus on {s['name']} - {'Extra attention needed' if s['name'] in weak_subjects else 'Regular study'}",
                task_type, task_date, alloc_minutes, 0, None, xp, 'medium'
            ))

    db.executemany('''INSERT INTO tasks 
        (student_id, subject_id, chapter_id, title, description, task_type, 
         scheduled_date, duration_minutes, is_completed, completed_at, xp_reward, priority)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)''', tasks_to_add)
    db.commit()
    db.close()
    return True


from google import genai
from google.genai import types

def generate_notes_content(topic, note_type, subject_name):
    """
    Generate study notes using the Google Gemini API.
    """
    import os
    api_key = os.environ.get("GEMINI_API_KEY", "")
    
    try:
        client = genai.Client(api_key=api_key)
        
        # Define prompts based on note_type
        type_prompts = {
            'short': "Create very concise, bullet-point short notes. Focus only on the absolute most important key facts and a brief summary.",
            'long': "Create comprehensive, detailed notes. Include an introduction, detailed explanations of core concepts, important formulas or theorems if applicable, step-by-step examples, and a summary. Break it down with clear headings.",
            'revision': "Create a last-minute revision sheet. Format it for quick scanning. Include 'Must Remember' points, a 5-minute review checklist, exam strategy/tips, and common mistakes to avoid.",
            'formula': "Create a formula and quick-reference sheet. Focus heavily on equations, rules, constants, and step-by-step derivations if applicable. Use markdown tables for organizing formulas where appropriate."
        }
        
        style_instruction = type_prompts.get(note_type, type_prompts['short'])
        
        prompt = f"""
        You are an expert AI Study Assistant for a student app called 'Smart Study Planner'.
        Please generate high-quality study notes STRICTLY limited to the following topic:
        
        Topic: {topic}
        Subject Context: {subject_name}
        Note Type Requested: {note_type.upper()}
        
        CRITICAL RESTRICTION:
        DO NOT generate a general subject overview. Your entire response MUST ONLY cover the specific topic requested ("{topic}"). If the user asks for "Probability", do NOT include general Algebra, Calculus, or other chapters. Stick 100% to "{topic}".
        
        Instructions for this note type:
        {style_instruction}
        
        Formatting rules:
        - Output pure Markdown.
        - Use appropriate headings (#, ##, ###).
        - Make it visually appealing and easy to read.
        - CRITICAL TABLE RULE: If you generate Markdown tables and you need to include a pipe character (`|`) inside a math equation (like for Conditional Probability `$P(A|B)$` or absolute value `$|x|$`), you MUST use `\\mid`, `\\vert`, or `&#124;` instead of a literal `|` character. Literal `|` characters in math equations inside tables will break the markdown table columns. For instance, write `$P(A \\mid B)$` instead of `$P(A|B)$`.
        - Do not include any conversational filler at the beginning or end (like "Here are your notes"). Just output the notes directly.
        """
        
        response = client.models.generate_content(
            model='gemini-2.5-flash',
            contents=prompt,
        )
        return response.text
        
    except Exception as e:
        print(f"Gemini API Error: {e}")
        return f"# Error Generating Notes\n\nThere was an issue connecting to the AI service. Please try again later.\n\nError details: {str(e)}"


def generate_weekly_report(student_id):
    """Generate weekly performance report"""
    db = get_db()
    today = datetime.now().date()
    week_start = (today - timedelta(days=today.weekday())).isoformat()
    week_end = today.isoformat()

    # Get tasks this week
    tasks = db.execute('''SELECT * FROM tasks WHERE student_id=? 
        AND scheduled_date BETWEEN ? AND ?''',
        (student_id, week_start, week_end)).fetchall()

    completed = [t for t in tasks if t['is_completed']]
    missed = [t for t in tasks if not t['is_completed'] and t['scheduled_date'] < week_end]

    # Study hours
    sessions = db.execute('''SELECT SUM(duration_minutes) as total FROM study_sessions 
        WHERE student_id=? AND session_date BETWEEN ? AND ?''',
        (student_id, week_start, week_end)).fetchone()
    total_hours = round((sessions['total'] or 0) / 60, 1)

    # XP earned
    xp_data = db.execute('''SELECT SUM(xp_gained) as total FROM xp_logs 
        WHERE student_id=? AND logged_at >= ?''',
        (student_id, week_start)).fetchone()
    xp_earned = xp_data['total'] or 0

    # Generate suggestions
    suggestions = []
    completion_rate = len(completed) / max(len(tasks), 1) * 100
    if completion_rate < 60:
        suggestions.append("Try to complete at least 80% of planned tasks each week")
    if total_hours < 10:
        suggestions.append("Increase daily study hours for better preparation")
    if len(missed) > 3:
        suggestions.append("Reschedule missed tasks to avoid falling behind")

    report_data = {
        'suggestions': suggestions,
        'completion_rate': round(completion_rate, 1),
        'subjects_studied': len(set([t['subject_id'] for t in completed if t['subject_id']]))
    }

    # Save report
    existing = db.execute('SELECT id FROM weekly_reports WHERE student_id=? AND week_start=?',
                          (student_id, week_start)).fetchone()
    if existing:
        db.execute('''UPDATE weekly_reports SET completed_tasks=?, missed_tasks=?, 
            total_hours=?, xp_earned=?, report_data=? WHERE id=?''',
            (len(completed), len(missed), total_hours, xp_earned,
             json.dumps(report_data), existing['id']))
    else:
        db.execute('''INSERT INTO weekly_reports 
            (student_id, week_start, week_end, completed_tasks, missed_tasks, total_hours, xp_earned, report_data)
            VALUES (?,?,?,?,?,?,?,?)''',
            (student_id, week_start, week_end, len(completed), len(missed),
             total_hours, xp_earned, json.dumps(report_data)))

    db.commit()
    report = db.execute('SELECT * FROM weekly_reports WHERE student_id=? AND week_start=?',
                        (student_id, week_start)).fetchone()
    db.close()
    return report


def get_student_analytics(student_id):
    """Get analytics data for charts"""
    db = get_db()
    today = datetime.now().date()

    # Last 7 days study hours
    study_data = []
    labels = []
    for i in range(6, -1, -1):
        day = (today - timedelta(days=i)).isoformat()
        session = db.execute(
            'SELECT SUM(duration_minutes) as total FROM study_sessions WHERE student_id=? AND session_date=?',
            (student_id, day)).fetchone()
        hours = round((session['total'] or 0) / 60, 1)
        study_data.append(hours)
        labels.append((today - timedelta(days=i)).strftime('%a'))

    # Subject performance from quiz attempts
    subjects = db.execute('SELECT * FROM subjects WHERE student_id=?', (student_id,)).fetchall()
    subject_names = [s['name'] for s in subjects]
    subject_scores = []
    for s in subjects:
        attempt = db.execute(
            'SELECT AVG(percentage) as avg FROM quiz_attempts qa '
            'JOIN quizzes q ON qa.quiz_id=q.id '
            'WHERE qa.student_id=? AND q.subject_id=?',
            (student_id, s['id'])).fetchone()
        subject_scores.append(round(attempt['avg'] or 0, 1))

    # Task completion this week
    week_start = (today - timedelta(days=today.weekday())).isoformat()
    total_tasks = db.execute(
        'SELECT COUNT(*) as c FROM tasks WHERE student_id=? AND scheduled_date >= ?',
        (student_id, week_start)).fetchone()['c']
    done_tasks = db.execute(
        'SELECT COUNT(*) as c FROM tasks WHERE student_id=? AND scheduled_date >= ? AND is_completed=1',
        (student_id, week_start)).fetchone()['c']

    db.close()
    return {
        'study_hours_labels': labels,
        'study_hours_data': study_data,
        'subject_names': subject_names,
        'subject_scores': subject_scores,
        'total_tasks': total_tasks,
        'done_tasks': done_tasks
    }


def create_revision_tasks(student_id, chapter_id, completion_date):
    """Create spaced repetition revision tasks"""
    db = get_db()
    base = datetime.strptime(completion_date, '%Y-%m-%d').date()
    intervals = [1, 3, 7, 14]  # Days after completion

    for i, interval in enumerate(intervals, 1):
        rev_date = (base + timedelta(days=interval)).isoformat()
        db.execute('''INSERT INTO revision_tasks (student_id, chapter_id, revision_number, scheduled_date)
            VALUES (?,?,?,?)''', (student_id, chapter_id, i, rev_date))

    db.commit()
    db.close()


def generate_mcq_questions(subject_name, topic, num_questions=5):
    """Generate MCQ questions using Gemini API"""
    import os
    api_key = os.environ.get("GEMINI_API_KEY", "")
    
    try:
        client = genai.Client(api_key=api_key)
        
        prompt = f"""
        You are an educational AI assistant for a study app.
        Generate exactly {num_questions} multiple-choice questions for the following topic.
        
        Topic: {topic}
        Subject Context: {subject_name}
        
        Return the result ALWAYS as a raw JSON array of objects. Do not include markdown code block formatting like ```json.
        Each object must have exactly these keys:
        - "question": The text of the question.
        - "options": An array of exactly 4 strings representing the possible answers.
        - "correct": A string representing the text of the correct option (must exactly match one of the options).
        - "explanation": A brief explanation of why the answer is correct.
        
        Ensure the output is strictly valid JSON.
        """
        
        response = client.models.generate_content(
            model='gemini-2.5-flash',
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
            ),
        )
        
        text = response.text.strip()
        # Clean up markdown JSON block if present
        if text.startswith('```json'):
            text = text[7:]
        elif text.startswith('```'):
            text = text[3:]
        if text.endswith('```'):
            text = text[:-3]
            
        questions = json.loads(text.strip(), strict=False)
        
        # Ensure correct option format (A, B, C, D) for the legacy route format
        formatted_questions = []
        for q in questions:
            # Safely handle the correct option mapping
            try:
                correct_idx = q['options'].index(q['correct'])
                correct_letter = chr(65 + correct_idx)  # 0 -> A, 1 -> B
            except ValueError:
                correct_letter = 'A' # Fallback
                
            formatted_questions.append({
                'question': q['question'],
                'options': q['options'],
                'correct': correct_letter,
                'explanation': q['explanation']
            })
            
        return formatted_questions[:num_questions]
        
    except Exception as e:
        print(f"Gemini Quiz API Error: {e}")
        try:
            print(f"Raw Gemini Output: {text}")
        except:
            pass
        # Fallback to templates if API fails
        templates = [
            {
                'question': f'What is the primary concept of {topic} in {subject_name}?',
                'options': ['Foundation principle', 'Advanced theorem', 'Applied method', 'Historical fact'],
                'correct': 'A',
                'explanation': f'{topic} is fundamentally based on the foundation principle.'
            }
        ]
        # duplicate to match requested number
        return [templates[0] for _ in range(num_questions)]
