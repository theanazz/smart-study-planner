# 🎓 Smart Study Planner

**Smart Study Planner** is a premium, AI-powered web application designed to help students organize their academic life, track progress, generate study materials, and stay focused. Built with a modern SaaS aesthetic, it features a fully responsive UI with dark/light mode support, gamification elements, and collaborative study groups.

---

## ✨ Key Features

### 📊 **Student Dashboard & Analytics**
- **Overview:** Get a quick glance at your total XP, tasks completed, study hours, and current level.
- **Progress Tracking:** Dynamic charts mapping your study hours and subject performance.
- **Gamification:** Earn XP, build study streaks, and unlock achievements and badges.
- **Weekly Reports:** Automated summaries of your academic progress.

### 📅 **Smart Study Planner**
- **Task Management:** Add, edit, and track daily tasks across various subjects.
- **Calendar View:** Visualize your upcoming schedule up to 7 days in advance.
- **AI Task Generation:** Automatically generate optimized study plans based on your subjects and available time.

### 📓 **AI Notes & Formulae Generator**
- **Powered by Google Gemini 2.5 Flash:** Ask for notes on any topic and receive beautifully formatted Markdown.
- **Note Types:** Choose between Short Notes, Detailed Notes, Revision Summaries, or Formula Sheets.
- **Export to PDF:** Download your AI-generated notes instantly as a professional PDF.
- **Math Formatting:** Full support for MathJax rendering equations inline.

### ⏱️ **Focus Mode (Pomodoro Timer)**
- **Built-in Timer:** Use Pomodoro (25/5), Short Break (10m), or Flow State (50/10) intervals.
- **Progress Ring:** Visual SVG ring that tracks remaining time.
- **Anti-Distraction:** Beautiful, distraction-free interface to maximize productivity.

### 📚 **Subject & Curriculum Tracker**
- **Chapter Tracking:** Monitor completion of individual chapters across all subjects.
- **Weakness Identification:** Mark subjects as 'Weak' to prioritize them.
- **Visual Progress:** Dynamic progress bars update automatically as you complete chapters.

### 👥 **Premium Group Hub**
- **Study Groups:** Create or join collaborative study groups using invite codes.
- **Live Leaderboards:** Compete with friends for the #1 spot based on XP and Streaks.
- **Activity Feed:** Real-time logging of study sessions, completed quizzes, and generated notes within the group.

### 🎨 **Modern SaaS UI & Responsiveness**
- **Glassmorphism Design:** Beautiful translucent cards and smooth gradient accents.
- **Responsive Layout:** fully optimized for desktops, tablets, and mobile devices (includes a mobile slide-out sidebar).
- **Dark/Light Mode:** Seamless toggle between themes, with user preferences saved.

---

## 🛠️ Tech Stack

- **Backend:** Python 3, Flask
- **Database:** SQLite3 (Local file-based)
- **Frontend Core:** HTML5, Jinja2 Templates, Vanilla JavaScript
- **Styling:** Tailwind CSS (via CDN) + Custom CSS Variables
- **AI Integration:** Google GenAI SDK (Gemini API)
- **Charts:** Chart.js
- **Note Rendering:** Marked.js, MathJax, html2pdf.js

---

## 🚀 Installation & Local Setup

### 1. Clone the Repository
```bash
git clone <repository-url>
cd smart-study-planner
```

### 2. Create a Virtual Environment (Recommended)
```bash
python -m venv venv
source venv/bin/activate       # On macOS/Linux
venv\Scripts\activate          # On Windows
```

### 3. Install Dependencies
```bash
pip install -r requirements.txt
```

### 4. Configure Environment Variables
Create a `.env` file in the root directory and add your Google Gemini API key and Flask Secret Key:
```env
FLASK_SECRET_KEY=your_super_secret_key_here
GOOGLE_API_KEY=your_google_gemini_api_key
```

### 5. Initialize & Run the Application
The database is initialized automatically on the first run.
```bash
python app.py
```

### 6. Access the App
Open your browser and navigate to:
**[http://127.0.0.1:5000](http://127.0.0.1:5000)**

---

## 🔒 Security & Privacy
- **Authentication:** Werkzeug password hashing is used for secure user logins.
- **Resource Protection:** Features are protected by `@login_required` decorators preventing unauthorized access.
- **Data:** All study data and analytics are stored locally on your machine in `database.db`.

---

> **Note:** This project is built as a highly interactive, client-side rich Flask application relying heavily on vanilla JS and CDN imports to minimize build steps while retaining a premium aesthetic.
