import os
import secrets
import logging
import subprocess
import tempfile
import random
import json
import re
import sys

from datetime import datetime, timedelta
from functools import wraps

from flask import (
    Flask, render_template, request, redirect,
    url_for, flash, abort, send_from_directory, session
)

from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager, UserMixin, login_user,
    login_required, logout_user, current_user
)

from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4

from flask_socketio import SocketIO, emit
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_wtf.csrf import CSRFProtect
from flask_caching import Cache
from celery import Celery

# ======================================================
# 🔥 CREATE FLASK APP FIRST
# ======================================================
app = Flask(__name__)

# ======================================================
# 🔐 BASIC CONFIG
# ======================================================
app.config["SECRET_KEY"] = os.environ.get(
    "SECRET_KEY",
    secrets.token_hex(32)
)

app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get(
    "DATABASE_URL",
    "mysql+mysqldb://root:password@localhost/nexushire"
)

app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
    "pool_size": 50,
    "max_overflow": 100,
    "pool_timeout": 30,
    "pool_recycle": 1800,
    "pool_pre_ping": True
}

app.config["UPLOAD_FOLDER"] = "uploads/resumes"
app.config["ALLOWED_EXTENSIONS"] = {"pdf"}

# ======================================================
# 🔥 REDIS CONFIG (FOR CACHE + LIMITER + CELERY)
# ======================================================
REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")

app.config["CACHE_TYPE"] = "RedisCache"
app.config["CACHE_REDIS_URL"] = REDIS_URL
app.config["CACHE_DEFAULT_TIMEOUT"] = 300

app.config["CELERY_BROKER_URL"] = REDIS_URL
app.config["CELERY_RESULT_BACKEND"] = REDIS_URL

# ======================================================
# 🔐 SECURITY EXTENSIONS (AFTER APP CREATED)
# ======================================================
csrf = CSRFProtect(app)

limiter = Limiter(
    key_func=get_remote_address,
    storage_uri=REDIS_URL
)
limiter.init_app(app)

# ======================================================
# DATABASE
# ======================================================
db = SQLAlchemy(app)

# ======================================================
# LOGIN MANAGER
# ======================================================
login_manager = LoginManager(app)
login_manager.login_view = "login"

# ======================================================
# CACHE
# ======================================================
cache = Cache(app)

# ======================================================
# SOCKET.IO
# ======================================================
socketio = SocketIO(
    app,
    cors_allowed_origins="*",
    async_mode="threading",
    ping_timeout=20,
    ping_interval=25
)

# ======================================================
# CELERY
# ======================================================
def make_celery(app):
    celery = Celery(
        app.import_name,
        broker=app.config["CELERY_BROKER_URL"],
        backend=app.config["CELERY_RESULT_BACKEND"]
    )
    celery.conf.update(app.config)

    class ContextTask(celery.Task):
        def __call__(self, *args, **kwargs):
            with app.app_context():
                return self.run(*args, **kwargs)

    celery.Task = ContextTask
    return celery

celery = make_celery(app)

# ======================================================
# CREATE UPLOAD FOLDER
# ======================================================
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

# ======================================================
# LOGGING
# ======================================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)


# ---------------- HELPERS ----------------
def role_required(role):
    def wrap(fn):
        @wraps(fn)
        def check(*a, **k):
            if current_user.role != role:
                abort(403)
            return fn(*a, **k)
        return check
    return wrap

def allowed_file(name):
    return "." in name and name.rsplit(".", 1)[1].lower() in app.config["ALLOWED_EXTENSIONS"]

try:
    import resource
except:
    resource = None

def limit_resources():
    if resource is None:
        return
    resource.setrlimit(resource.RLIMIT_CPU, (2, 2))
    resource.setrlimit(resource.RLIMIT_AS, (256 * 1024 * 1024, 256 * 1024 * 1024))



def execute_multi_language(language, code, test_input):

    import subprocess
    import tempfile
    import os
    import signal

    # 🔐 Basic sandbox keyword blocking
    DANGEROUS_PATTERNS = [
        "import os", "import sys", "import subprocess",
        "open(", "exec(", "eval(", "__import__",
        "os.system", "sys.exit", "shutil", "socket",
        "fork(", "thread", "multiprocessing"
    ]

    for pattern in DANGEROUS_PATTERNS:
        if pattern in code:
            return "", "Restricted keyword detected"
    if len(code) > 8000:
        return "", "Code too long"

    try:

        # ================= PYTHON =================
        if language == "python":

            with tempfile.NamedTemporaryFile(delete=False, suffix=".py") as f:
                f.write(code.encode())
                filename = f.name

            try:
                try:
                    run_proc = subprocess.run(
                        ["python3", filename],
                        input=str(test_input),
                        capture_output=True,
                        text=True,
                        timeout=3,
                        cwd=os.path.dirname(filename),remaining_seconds = (test.duration_minutes * 60) - int(elapsed)

                        env={},  # 🔐 Remove environment variables
                        preexec_fn=limit_resources
                    )
                except subprocess.TimeoutExpired:
                    return "", "Time Limit Exceeded"

                if run_proc.returncode != 0:
                    return "", run_proc.stderr.strip()

                return run_proc.stdout.strip(), None

            finally:
                if os.path.exists(filename):
                    os.remove(filename)

        # ================= C =================
        elif language == "c":

            with tempfile.NamedTemporaryFile(delete=False, suffix=".c") as f:
                f.write(code.encode())
                filename = f.name

            exe_file = filename.replace(".c", "")

            try:
                # Compile
                try:
                    compile_proc = subprocess.run(
                        ["gcc", filename, "-o", exe_file],
                        capture_output=True,
                        text=True,
                        timeout=3,
                        cwd=os.path.dirname(filename),
                        env={},
                        preexec_fn=limit_resources
                    )
                except subprocess.TimeoutExpired:
                    return "", "Compilation Timeout"

                if compile_proc.returncode != 0:
                    return "", compile_proc.stderr.strip()

                # Execute
                try:
                    run_proc = subprocess.run(
                        [exe_file],
                        input=str(test_input),
                        capture_output=True,
                        text=True,
                        timeout=3,
                        env={},
                        preexec_fn=limit_resources
                    )
                except subprocess.TimeoutExpired:
                    return "", "Time Limit Exceeded"

                if run_proc.returncode != 0:
                    return "", run_proc.stderr.strip()

                return run_proc.stdout.strip(), None

            finally:
                if os.path.exists(filename):
                    os.remove(filename)
                if os.path.exists(exe_file):
                    os.remove(exe_file)

        # ================= JAVA =================
        elif language == "java":

            # 🔐 Enforce correct class name
            if "class Solution" not in code:
                return "", "Java class must be named 'Solution'"

            with tempfile.TemporaryDirectory() as tmpdir:

                file_path = os.path.join(tmpdir, "Solution.java")

                with open(file_path, "w") as f:
                    f.write(code)

                # Compile
                try:
                    compile_proc = subprocess.run(
                        ["javac", file_path],
                        capture_output=True,
                        text=True,
                        timeout=5,
                        env={},
                        preexec_fn=limit_resources
                    )
                except subprocess.TimeoutExpired:
                    return "", "Compilation Timeout"

                if compile_proc.returncode != 0:
                    return "", compile_proc.stderr.strip()

                # Run
                try:
                    run_proc = subprocess.run(
                        ["java", "-cp", tmpdir, "Solution"],
                        input=str(test_input),
                        capture_output=True,
                        text=True,
                        timeout=5,
                        env={},
                        preexec_fn=limit_resources
                    )
                except subprocess.TimeoutExpired:
                    return "", "Time Limit Exceeded"

                if run_proc.returncode != 0:
                    return "", run_proc.stderr.strip()

                return run_proc.stdout.strip(), None

        else:
            return "", "Unsupported language"

    except Exception as e:
        return "", str(e)

@celery.task
def execute_code_task(language, code, test_cases):

    results = []

    for case in test_cases:
        output, error = execute_multi_language(
            language,
            code,
            case["input"]
        )

        results.append({
            "input": case["input"],
            "expected": str(case["output"]).strip(),
            "output": output,
            "error": error
        })

    return results

def generate_suggestion(error, output, expected):

    if not error and output.strip() != expected:
        return "Logic error: Output does not match expected result."

    if error:
        if "syntax" in error.lower():
            return "Syntax Error: Check semicolons, brackets and syntax format."
        if "segmentation" in error.lower():
            return "Runtime Error: Possible invalid memory access."
        if "exception" in error.lower():
            return "Runtime Exception occurred."
        if "Time Limit" in error:
            return "Time Limit Exceeded: Optimize your algorithm."
        return "Compilation or runtime error detected."

    return ""
def calculate_similarity(code1, code2):

    import difflib

    similarity = difflib.SequenceMatcher(None, code1, code2).ratio()

    return round(similarity * 100, 2)


@app.context_processor
def inject_helpers():
    return dict(calculate_readiness=calculate_readiness)


def student_counts(student_id):
    applied = Application.query.filter_by(student_id=student_id).count()
    shortlisted = Application.query.filter(
        Application.student_id == student_id,
        Application.status.in_(["Shortlisted", "Interview"])
    ).count()
    placed = Application.query.filter_by(
        student_id=student_id,
        status="Selected"
    ).count()

    companies_attended = (
        db.session.query(Job.company_id)
        .join(Application, Application.job_id == Job.id)
        .filter(Application.student_id == student_id)
        .distinct()
        .count()
    )

    return {
        "applied": applied,
        "shortlisted": shortlisted,
        "placed": placed,
        "companies": companies_attended
    }


def company_counts(company_id):
    jobs = Job.query.filter_by(company_id=company_id).count()
    applications = (
        Application.query
        .join(Job)
        .filter(Job.company_id == company_id)
        .count()
    )
    shortlisted = (
        Application.query
        .join(Job)
        .filter(
            Job.company_id == company_id,
            Application.status.in_(["Shortlisted", "Interview"])
        )
        .count()
    )

    return {
        "jobs": jobs,
        "applications": applications,
        "shortlisted": shortlisted
    }

@app.context_processor
def inject_counts():
    if current_user.is_authenticated:
        if current_user.role == "student":
            return dict(student_counts=student_counts(current_user.id))
        if current_user.role == "company":
            return dict(company_counts=company_counts(current_user.id))
    return {}

@socketio.on("request_time")
def handle_timer(data):

    app_id = data.get("app_id")

    attempt = TestAttempt.query.filter_by(
        application_id=app_id
    ).first()

    if not attempt:
        emit("time_update", {"remaining": 0})
        return

    test = OnlineTest.query.get(attempt.test_id)

    if not test:
        emit("time_update", {"remaining": 0})
        return

    elapsed = (datetime.utcnow() - attempt.start_time).total_seconds()
    remaining = (test.duration_minutes * 60) - int(elapsed)

    if remaining <= 0:
        remaining = 0

    emit("time_update", {"remaining": remaining})

# =====================================================
# USERS
# =====================================================
class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)

    name = db.Column(db.String(150), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password = db.Column(db.String(200), nullable=False)
    role = db.Column(db.String(20), nullable=False, index=True)

    company_hr_name = db.Column(db.String(100))
    company_website = db.Column(db.String(200))
    company_location = db.Column(db.String(150))
    company_description = db.Column(db.Text)

    is_verified = db.Column(db.Boolean, default=False)
    profile_edit_enabled = db.Column(db.Boolean, default=True)
    offer_lock_enabled = db.Column(db.Boolean, default=False)

    session_token = db.Column(db.String(64))

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Relationships
    jobs = db.relationship("Job", backref="company", cascade="all, delete")
    notifications = db.relationship("Notification", backref="user", cascade="all, delete")


# =====================================================
# STUDENT PROFILE
# =====================================================
class StudentProfile(db.Model):
    __tablename__ = "student_profiles"

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        unique=True,
        nullable=False
    )

    dob = db.Column(db.String(20))
    department = db.Column(db.String(100), index=True)
    cgpa = db.Column(db.Float)
    skills = db.Column(db.Text)
    github = db.Column(db.String(200))
    linkedin = db.Column(db.String(200))
    resume = db.Column(db.String(200))

    placement_interest = db.Column(db.Boolean, default=True)

    student = db.relationship("User")


# =====================================================
# JOB
# =====================================================
class Job(db.Model):
    __tablename__ = "jobs"

    id = db.Column(db.Integer, primary_key=True)

    title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text)

    company_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False,
        index=True
    )

    min_cgpa = db.Column(db.Float)
    eligible_department = db.Column(db.String(100))
    last_date = db.Column(db.Date)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    applications = db.relationship("Application", backref="job", cascade="all, delete")


# =====================================================
# APPLICATION
# =====================================================
class Application(db.Model):
    __tablename__ = "applications"

    id = db.Column(db.Integer, primary_key=True)

    student_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False,
        index=True
    )

    job_id = db.Column(
        db.Integer,
        db.ForeignKey("jobs.id"),
        nullable=False,
        index=True
    )

    status = db.Column(db.String(50), default="Applied", index=True)

    package = db.Column(db.String(50))
    role = db.Column(db.String(100))
    location = db.Column(db.String(100))
    offer_date = db.Column(db.Date)
    offer_response = db.Column(db.String(20))

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    student = db.relationship("User")

    rounds = db.relationship(
        "PlacementRound",
        backref="application",
        cascade="all, delete-orphan"
    )

    test_attempt = db.relationship(
        "TestAttempt",
        backref="application",
        uselist=False,
        cascade="all, delete-orphan"
    )

    __table_args__ = (
        db.UniqueConstraint("student_id", "job_id", name="unique_student_job"),
    )


# =====================================================
# ONLINE TEST
# =====================================================
class OnlineTest(db.Model):
    __tablename__ = "online_tests"

    id = db.Column(db.Integer, primary_key=True)

    job_id = db.Column(db.Integer, db.ForeignKey("jobs.id"), nullable=False)
    company_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)

    duration_minutes = db.Column(db.Integer, nullable=False)
    total_marks = db.Column(db.Integer, nullable=False)
    pass_marks = db.Column(db.Integer, nullable=False)

    start_time = db.Column(db.DateTime)
    end_time = db.Column(db.DateTime)

    is_active = db.Column(db.Boolean, default=True)
    is_locked = db.Column(db.Boolean, default=False)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    questions = db.relationship(
        "TestQuestion",
        backref="test",
        cascade="all, delete-orphan"
    )

    attempts = db.relationship(
        "TestAttempt",
        backref="test",
        cascade="all, delete-orphan"
    )


# =====================================================
# TEST QUESTION
# =====================================================
class TestQuestion(db.Model):
    __tablename__ = "test_questions"

    id = db.Column(db.Integer, primary_key=True)

    test_id = db.Column(
        db.Integer,
        db.ForeignKey("online_tests.id"),
        nullable=False,
        index=True
    )

    section = db.Column(db.String(20), nullable=False)  # MCQ / CODING
    difficulty = db.Column(db.String(20))
    auto_generated = db.Column(db.Boolean, default=False)

    question = db.Column(db.Text, nullable=False)

    # MCQ
    option_a = db.Column(db.String(255))
    option_b = db.Column(db.String(255))
    option_c = db.Column(db.String(255))
    option_d = db.Column(db.String(255))
    correct_option = db.Column(db.String(1))

    # CODING
    test_cases = db.Column(db.Text)
    allowed_languages = db.Column(db.String(100))
    template_code = db.Column(db.Text)

    marks = db.Column(db.Integer, default=1)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)


# =====================================================
# TEST ATTEMPT
# =====================================================
class TestAttempt(db.Model):
    __tablename__ = "test_attempts"

    id = db.Column(db.Integer, primary_key=True)
    __table_args__ = (
        db.Index("idx_test_application", "test_id", "application_id"),
    )


    application_id = db.Column(
        db.Integer,
        db.ForeignKey("applications.id"),
        unique=True,
        nullable=False,
        index=True
    )

    test_id = db.Column(
        db.Integer,
        db.ForeignKey("online_tests.id"),
        nullable=False,
        index=True
    )

    question_order = db.Column(db.Text)

    start_time = db.Column(db.DateTime)
    end_time = db.Column(db.DateTime)

    saved_answers = db.Column(db.Text)

    score = db.Column(db.Integer, default=0)
    status = db.Column(db.String(20), index=True)

    refresh_count = db.Column(db.Integer, default=0)
    malpractice_count = db.Column(db.Integer, default=0)
    malpractice_percentage = db.Column(db.Float, default=0)

    auto_submitted = db.Column(db.Boolean, default=False)
    ip_address = db.Column(db.String(50))

    created_at = db.Column(db.DateTime, default=datetime.utcnow)


# ---------------- LOGIN MANAGER ----------------
@login_manager.user_loader
def load_user(uid):
    return User.query.get(int(uid))


# ---------------- AUTH ----------------
@app.route("/")
def index():
    return render_template(
        "landing.html",
        current_year=datetime.utcnow().year
    )

@app.before_request
def enforce_single_session():
    
    if current_user.is_authenticated:
        db_token = current_user.session_token
        session_token = session.get("session_token")

        # Token mismatch = logged in elsewhere
        if not db_token or db_token != session_token:
            logout_user()
            session.clear()
            flash(
                "You were logged out because your account was accessed from another device.",
                "warning"
            )
            return redirect(url_for("login"))

@app.before_request
def enforce_profile_completion():

    if current_user.is_authenticated and current_user.role == "student":

        # Allowed routes
        allowed_routes = [
            "student_profile",
            "logout",
            "static"
        ]

        # Check profile
        profile = StudentProfile.query.filter_by(
            student_id=current_user.id
        ).first()

        # If no profile → force redirect
        if not profile and request.endpoint and request.endpoint.startswith("student_") and request.endpoint not in allowed_routes:
            flash(
                "⚠ Please complete your profile before accessing other modules.",
                "warning"
            )
            return redirect(url_for("student_profile"))

        
@app.context_processor
def inject_notifications():
    if current_user.is_authenticated:
        notifs = Notification.query.filter_by(
            user_id=current_user.id,
            is_read=False
        ).order_by(Notification.id.desc()).limit(3).all()
        return dict(notifications=notifs)
    return dict(notifications=[])

@app.route("/notification/<int:nid>")
@login_required
def view_notification(nid):
    notif = Notification.query.get_or_404(nid)

    if notif.user_id != current_user.id:
        abort(403)

    notif.is_read = True
    db.session.commit()

    if notif.link:
        return redirect(notif.link)

    return redirect(url_for("index"))

@app.route("/notifications")
@login_required
def all_notifications():
    all_notifs = Notification.query.filter_by(
        user_id=current_user.id
    ).order_by(Notification.id.desc()).all()

    return render_template(
        "common/notifications.html",
        notifications=all_notifs
    )

def placement_marquee():
    return (
        db.session.query(
            User.name,
            Job.title,
            Application.package
        )
        .join(Application, Application.student_id == User.id)
        .join(Job, Application.job_id == Job.id)
        .filter(Application.status == "Selected")
        .order_by(Application.created_at.desc())
        .limit(10)
        .all()
    )

@app.context_processor
def inject_marquee():
    if current_user.is_authenticated and current_user.role in ["student", "staff"]:
        return dict(marquee_data=placement_marquee())
    return dict(marquee_data=[])


@limiter.limit("5 per minute")
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = User.query.filter(
            db.func.lower(User.email) == email
        ).first()

        if not user or not check_password_hash(user.password, password):
            flash("Invalid email or password", "danger")
            return render_template("auth/login.html")

        # Generate unique session token
        token = secrets.token_hex(32)

        # Save token in DB
        user.session_token = token
        db.session.commit()

        # Login user
        login_user(user)

        # Store token in session
        session["session_token"] = token

        flash("Login successful", "success")

        if user.role == "student":
            return redirect(url_for("student_dashboard"))
        elif user.role == "company":
            return redirect(url_for("company_dashboard"))
        elif user.role == "staff":
            return redirect(url_for("staff_dashboard"))

    return render_template("auth/login.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        email = request.form["email"].strip().lower()

        if User.query.filter(db.func.lower(User.email) == email).first():
            flash("Email already registered", "warning")
            return redirect(url_for("register"))

        user = User(
            name=request.form["name"],
            email=email,
            role=request.form["role"],
            password=generate_password_hash(
                request.form["password"],
                method="pbkdf2:sha256"
            )
        )
        db.session.add(user)
        db.session.commit()

        flash("Registration successful. Please login.", "success")
        return redirect(url_for("login"))

    return render_template("auth/register.html")

@app.route("/logout")
@login_required
def logout():
    current_user.session_token = None
    db.session.commit()

    logout_user()
    session.clear()

    flash("You have been logged out.", "info")
    return redirect(url_for("login"))

@app.route("/student")
@login_required
@role_required("student")
def student_dashboard():

    announcements = Announcement.query.order_by(
        Announcement.created_at.desc()
    ).limit(3).all()

    # ======================
    # My Applications
    # ======================
    my_applications = (
        db.session.query(Application, Job, User)
        .join(Job, Application.job_id == Job.id)
        .join(User, Job.company_id == User.id)
        .filter(Application.student_id == current_user.id)
        .all()
    )

    applied_job_ids = [app.job_id for app, _, _ in my_applications]

    jobs = Job.query.filter(
        Job.id.notin_(applied_job_ids)
    ).all()

    consent = PlacementConsent.query.filter_by(
        student_id=current_user.id
    ).first()

    # ======================
    # OPTIMIZED TEST LOGIC
    # ======================
    now = datetime.utcnow()

    # 🔥 PRELOAD ALL ACTIVE TESTS (Fix N+1 Query)
    tests = OnlineTest.query.filter_by(is_active=True).all()
    test_map = {t.job_id: t for t in tests}

    test_job_ids = []

    for app, job, company in my_applications:

        test = test_map.get(job.id)

        if not test:
            continue

        if test.is_locked:
            continue

        if test.start_time and now < test.start_time:
            continue

        if test.end_time and now > test.end_time:
            continue

        attempt = TestAttempt.query.filter_by(
            application_id=app.id
        ).first()

        if attempt:
            continue

        test_job_ids.append(job.id)

    return render_template(
        "student/dashboard.html",
        announcements=announcements,
        my_applications=my_applications,
        jobs=jobs,
        consent=consent,
        test_job_ids=test_job_ids
    )


@app.route("/student/offer-response/<int:app_id>/<string:response>")
@login_required
@role_required("student")
def offer_response(app_id, response):



    app = Application.query.get_or_404(app_id)
    if response not in ["Accepted", "Rejected"]:
        abort(400)
    app.offer_response = response

    # Notify Company
    job = Job.query.get(app.job_id)
    db.session.add(Notification(
        user_id=job.company_id,
        role="company",
        title="Offer Response",
        message=f"{current_user.name} has {response} the offer",
        link=url_for("company_dashboard")
    ))

    # Notify Staff
    for staff in User.query.filter_by(role="staff").all():
        db.session.add(Notification(
            user_id=staff.id,
            role="staff",
            title="Offer Response Update",
            message=f"{current_user.name} {response} offer",
            link=url_for("staff_dashboard")
        ))

    db.session.commit()
    flash(f"Offer {response}", "info")
    return redirect(url_for("student_dashboard"))


@app.route("/student/announcements")
@login_required
@role_required("student")
def student_announcements():
    anns = Announcement.query.order_by(
        Announcement.created_at.desc()
    ).all()

    return render_template(
        "student/announcements.html",
        announcements=anns
    )


@app.route("/student/profile", methods=["GET", "POST"])
@login_required
@role_required("student")
def student_profile():

    if not current_user.profile_edit_enabled:
        flash("Profile editing is locked by Placement Office.", "warning")
        return redirect(url_for("student_dashboard"))

    p = StudentProfile.query.filter_by(student_id=current_user.id).first()

    if request.method == "POST":
        if not p:
            p = StudentProfile(student_id=current_user.id)

        p.dob = request.form["dob"]
        p.department = request.form["department"]
        p.cgpa = float(request.form["cgpa"])
        p.skills = request.form["skills"]
        p.github = request.form["github"]
        p.linkedin = request.form["linkedin"]

        f = request.files.get("resume")
        if f and allowed_file(f.filename):
            name = secure_filename(f"{current_user.id}_resume.pdf")
            f.save(os.path.join(app.config["UPLOAD_FOLDER"], name))
            p.resume = name

        db.session.add(p)
        db.session.commit()
        flash("Profile saved successfully.", "success")
        return redirect(url_for("student_dashboard"))

    return render_template("student/profile.html", profile=p)


def calculate_readiness(student_id):
    profile = StudentProfile.query.filter_by(student_id=student_id).first()
    score = 0

    if not profile:
        return 0

    if profile.department:
        score += 20
    if profile.cgpa and profile.cgpa >= 6.0:
        score += 20
    if profile.skills:
        score += 20
    if profile.resume:
        score += 20
    if profile.placement_interest:
        score += 20

    return score


@app.route("/apply/<int:job_id>")
@login_required
@role_required("student")
def apply(job_id):

    job = Job.query.get_or_404(job_id)

    # ⛔ DEADLINE CHECK (ADD THIS)
    if job.last_date and datetime.utcnow().date() > job.last_date:
        flash("Application deadline passed", "danger")
        return redirect(url_for("student_dashboard"))

    exists = Application.query.filter_by(
        student_id=current_user.id,
        job_id=job_id
    ).first()

    if exists:
        flash("You already applied for this job.", "warning")
        return redirect(url_for("student_dashboard"))

    db.session.add(Application(
        student_id=current_user.id,
        job_id=job_id
    ))

    db.session.commit()
    flash("Applied successfully", "success")
    return redirect(url_for("student_dashboard"))




@app.route("/student/consent", methods=["POST"])
@login_required
@role_required("student")
def placement_consent():

    # Find selected application
    application = Application.query.filter_by(
        student_id=current_user.id,
        status="Selected"
    ).first_or_404()

    job = Job.query.get(application.job_id)
    company = User.query.get(job.company_id)

    consent = PlacementConsent.query.filter_by(
        student_id=current_user.id
    ).first()

    if not consent:
        consent = PlacementConsent(student_id=current_user.id)

    consent.consent_given = True
    consent.signed_at = datetime.utcnow()
    consent.ip_address = request.remote_addr

    # 🔒 Lock student profile
    current_user.profile_edit_enabled = False

    # 🔔 Notify Company
    db.session.add(Notification(
        user_id=company.id,
        role="company",
        title="Placement Accepted",
        message=f"{current_user.name} accepted the offer for {job.title}",
        link=url_for("company_dashboard")
    ))

    # 🔔 Notify Staff
    staff_users = User.query.filter_by(role="staff").all()
    for staff in staff_users:
        db.session.add(Notification(
            user_id=staff.id,
            role="staff",
            title="Placement Confirmed",
            message=f"{current_user.name} placed at {company.name}",
            link=url_for("staff_dashboard")
        ))

    db.session.add(consent)
    db.session.add(AuditLog(
    user_id=current_user.id,
    action="Accepted placement offer"
    ))

    db.session.commit()

    flash("Placement accepted successfully. Profile locked.", "success")
    return redirect(url_for("student_dashboard"))




@app.route("/student/applications")
@login_required
@role_required("student")
def student_applications():
    apps = (
        db.session.query(Application, Job, User)
        .join(Job, Application.job_id == Job.id)
        .join(User, Job.company_id == User.id)
        .filter(Application.student_id == current_user.id)
        .all()
    )

    return render_template(
        "student/applications.html",
        applications=apps
    )

@app.route("/student/application/<int:app_id>")
@login_required
@role_required("student")
def student_application_view(app_id):
    rounds = PlacementRound.query.filter_by(application_id=app_id).all()
    application = Application.query.get_or_404(app_id)

    return render_template(
        "student/application_progress.html",
        rounds=rounds,
        application=application
    )

def auto_generate_questions(test_id, mcq_count, coding_count):

    import random

    # ==============================
    # 0️⃣ Prevent duplicate generation
    # ==============================
    existing = TestQuestion.query.filter_by(test_id=test_id).count()
    if existing > 0:
        print("Questions already generated for this test")
        return

    # ==============================
    # 1️⃣ Get already used question texts (extra safety)
    # ==============================
    used_questions = {
        q.question
        for q in TestQuestion.query.filter_by(test_id=test_id).all()
    }

    # ==============================
    # 2️⃣ Fetch from QUESTION_BANK (secure way)
    # ==============================
    mcq_pool = db.session.execute(
        db.text("SELECT * FROM question_bank WHERE section='MCQ'")
    ).mappings().all()

    coding_pool = db.session.execute(
        db.text("SELECT * FROM question_bank WHERE section='CODING'")
    ).mappings().all()

    # ==============================
    # 3️⃣ Remove duplicates if any
    # ==============================
    mcq_pool = [q for q in mcq_pool if q["question"] not in used_questions]
    coding_pool = [q for q in coding_pool if q["question"] not in used_questions]

    # ==============================
    # 4️⃣ Random Selection
    # ==============================
    selected_mcq = random.sample(
        mcq_pool,
        min(mcq_count, len(mcq_pool))
    )

    selected_coding = random.sample(
        coding_pool,
        min(coding_count, len(coding_pool))
    )

    # ==============================
    # 5️⃣ Insert into TestQuestion
    # ==============================
    for q in selected_mcq:
        db.session.add(TestQuestion(
            test_id=test_id,
            section="MCQ",
            difficulty=q["difficulty"],
            question=q["question"],
            option_a=q["option_a"],
            option_b=q["option_b"],
            option_c=q["option_c"],
            option_d=q["option_d"],
            correct_option=q["correct_option"],
            marks=q["marks"],
            auto_generated=True
        ))

    for q in selected_coding:
        db.session.add(TestQuestion(
            test_id=test_id,
            section="CODING",
            difficulty=q["difficulty"],
            question=q["question"],
            test_cases=q["test_cases"],
            allowed_languages=q["allowed_languages"],
            marks=q["marks"],
            auto_generated=True
        ))

    db.session.commit()

    print(f"Generated {len(selected_mcq)} MCQ and {len(selected_coding)} CODING questions")



@app.route("/company/test/create/<int:job_id>", methods=["GET", "POST"])
@login_required
@role_required("company")
def create_test(job_id):

    job = Job.query.get_or_404(job_id)

    if job.company_id != current_user.id:
        abort(403)

    if request.method == "POST":

        duration = int(request.form.get("duration"))
        mcq_count = int(request.form.get("mcq_count"))
        coding_count = int(request.form.get("coding_count"))

        total_marks = (mcq_count * 1) + (coding_count * 5)
        pass_marks = total_marks // 2

        start_time_str = request.form.get("start_time")
        start_time = datetime.strptime(start_time_str, "%Y-%m-%dT%H:%M")
        end_time = start_time + timedelta(minutes=duration)

        test = OnlineTest(
            job_id=job_id,
            company_id=current_user.id,
            duration_minutes=duration,
            total_marks=total_marks,
            pass_marks=pass_marks,
            start_time=start_time,
            end_time=end_time,
            is_active=True,
            is_locked=False
        )

        db.session.add(test)
        db.session.commit()

        # 🔥 Generate Questions from Pool
        auto_generate_questions(test.id, mcq_count, coding_count)

        flash("Test created successfully!", "success")
        return redirect(url_for("company_dashboard"))

    return render_template("company/create_test.html", job=job)


@app.route("/company/test/<int:test_id>/questions", methods=["GET", "POST"])
@login_required
@role_required("company")
def add_questions(test_id):

    test = OnlineTest.query.get_or_404(test_id)

    if test.company_id != current_user.id:
        abort(403)

    if request.method == "POST":

        q_type = request.form["type"]
        marks = int(request.form.get("marks", 1))

        question = TestQuestion(
            test_id=test_id,
            section=q_type,
            difficulty=request.form.get("difficulty", "Medium"),
            question=request.form["question"],
            marks=marks,
            auto_generated=True
        )

        if q_type == "MCQ":
            question.option_a = request.form["option_a"]
            question.option_b = request.form["option_b"]
            question.option_c = request.form["option_c"]
            question.option_d = request.form["option_d"]
            question.correct_option = request.form["correct_option"]

        elif q_type == "CODING":
            import json
            test_cases_raw = request.form.get("test_cases", "[]")

            try:
                json.loads(test_cases_raw)
                question.test_cases = test_cases_raw
                question.allowed_languages = request.form.get(
                    "allowed_languages",
                    "python,c,java"
                )
            except:
                flash("Invalid test case JSON format", "danger")
                return redirect(request.url)

        db.session.add(question)
        db.session.commit()

        flash("Question added successfully.", "success")
        return redirect(url_for("add_questions", test_id=test_id))

    questions = TestQuestion.query.filter_by(test_id=test_id).all()

    return render_template(
        "company/add_questions.html",
        test=test,
        questions=questions
    )


@app.route("/student/tests")
@login_required
@role_required("student")
def student_tests():

    now = datetime.utcnow()

    records = (
        db.session.query(OnlineTest, Job, Application.id)
        .join(Job, OnlineTest.job_id == Job.id)
        .join(Application, Application.job_id == Job.id)
        .filter(Application.student_id == current_user.id)
        .filter(OnlineTest.is_active == True)
        .filter(OnlineTest.is_locked == False)
        .filter(OnlineTest.start_time <= now)
        .filter(OnlineTest.end_time >= now)
        .all()
    )

    visible_tests = []

    for test, job, app_id in records:

        attempt = TestAttempt.query.filter_by(
            application_id=app_id
        ).first()

        if attempt:
            continue

        visible_tests.append((test, job, app_id))

    return render_template("student/test_list.html", tests=visible_tests)

@app.route("/student/test/<int:app_id>")
@login_required
@role_required("student")
def start_test(app_id):

    # ===============================
    # 1️⃣ Validate Application
    # ===============================
    application = Application.query.get_or_404(app_id)

    if application.student_id != current_user.id:
        abort(403)

    if application.status == "Rejected":
        flash("You are not eligible for this test.", "danger")
        return redirect(url_for("student_dashboard"))

    # ===============================
    # 2️⃣ Get Active Test
    # ===============================
    test = OnlineTest.query.filter_by(
        job_id=application.job_id,
        is_active=True
    ).first_or_404()

    now = datetime.utcnow()

    # ===============================
    # 3️⃣ Time Validations
    # ===============================
    if test.start_time and now < test.start_time:
        flash("Test not started yet.", "warning")
        return redirect(url_for("student_dashboard"))

    if test.end_time and now > test.end_time:
        test.is_active = False
        db.session.commit()
        flash("Test expired.", "danger")
        return redirect(url_for("student_dashboard"))

    # ===============================
    # 4️⃣ Locked Check
    # ===============================
    if test.is_locked:
        flash("Test is locked.", "warning")
        return redirect(url_for("student_dashboard"))

    # ===============================
    # 5️⃣ Handle Attempt (Proper DB Lock)
    # ===============================
    MAX_BROWSER_REFRESH = 3

    with db.session.begin():
        attempt = (
            TestAttempt.query
            .filter_by(application_id=app_id)
            .with_for_update()
            .first()
        )

        if attempt:

            if attempt.status != "In Progress":
                flash("Test already attempted.", "warning")
                return redirect(url_for("student_dashboard"))

            attempt.refresh_count = (attempt.refresh_count or 0) + 1

            if attempt.refresh_count > MAX_BROWSER_REFRESH:
                attempt.status = "Rejected"
                attempt.end_time = datetime.utcnow()
                attempt.score = 0

                flash(
                    "Too many page reloads detected. Test terminated.",
                    "danger"
                )
                return redirect(url_for("student_dashboard"))

        else:
            attempt = TestAttempt(
                application_id=app_id,
                test_id=test.id,
                start_time=datetime.utcnow(),
                status="In Progress",
                ip_address=request.remote_addr,
                refresh_count=0
            )
            db.session.add(attempt)

    # ===============================
    # 6️⃣ Load Questions
    # ===============================
    questions = TestQuestion.query.filter_by(
        test_id=test.id
    ).all()

    if not questions:
        flash("No questions available.", "danger")
        return redirect(url_for("student_dashboard"))

    # ===============================
    # 7️⃣ Persist Question Order
    # ===============================
    if not attempt.question_order:
        question_ids = [q.id for q in questions]
        random.shuffle(question_ids)
        attempt.question_order = json.dumps(question_ids)
        db.session.commit()
    else:
        try:
            question_ids = json.loads(attempt.question_order)
        except Exception:
            question_ids = [q.id for q in questions]

    questions = TestQuestion.query.filter(
        TestQuestion.id.in_(question_ids)
    ).all()

    questions.sort(key=lambda q: question_ids.index(q.id))

    # ===============================
    # 8️⃣ Load Saved Answers
    # ===============================
    saved_answers = {}

    if attempt.saved_answers:
        try:
            saved_answers = json.loads(attempt.saved_answers)
        except Exception:
            saved_answers = {}

    # ===============================
    # 9️⃣ Server-Based Timer
    # ===============================
    if not attempt.start_time:
        attempt.start_time = datetime.utcnow()
        db.session.commit()

    elapsed = (datetime.utcnow() - attempt.start_time).total_seconds()
    remaining_seconds = (test.duration_minutes * 60) - int(elapsed)

    if remaining_seconds <= 0:
        attempt.status = "Rejected"
        attempt.score = 0
        attempt.end_time = datetime.utcnow()
        db.session.commit()

        flash("Time expired.", "danger")
        return redirect(url_for("student_dashboard"))

    # ===============================
    # 🔟 Render Test Page
    # ===============================
    return render_template(
        "student/online_test.html",
        questions=questions,
        test=test,
        app_id=app_id,
        saved_answers=saved_answers,
        remaining_seconds=remaining_seconds
    )


@app.route("/task-status/<task_id>")
def task_status(task_id):
    task = execute_code_task.AsyncResult(task_id)
    if task.state == "SUCCESS":
        return {"status": "done", "result": task.result}
    return {"status": task.state}

@csrf.exempt
@app.route("/student/test/run-code/<int:question_id>", methods=["POST"])
@login_required
@role_required("student")
@limiter.limit("10 per minute")
def run_code(question_id):

    question = TestQuestion.query.get_or_404(question_id)
    data = request.get_json(silent=True) or {}
    user_code = data.get("code", "").strip()
    language = data.get("language")

    # 🔐 Basic validation
    if not user_code:
        return {"error": "Code cannot be empty"}
    if len(user_code) > 10000:
        return {"error": "Code too long"}

    if language not in ["python", "c", "java"]:
        return {"error": "Unsupported language"}
    # 🔐 Check allowed languages per question
    allowed = (
        question.allowed_languages.split(",")
        if question.allowed_languages else []
    )

    if allowed and language not in allowed:
        return {"error": "Language not allowed for this question"}
    try:
        if not question.test_cases:
            return {"error": "No test cases defined"}

        test_cases = json.loads(question.test_cases)

    except:
        return {"error": "Invalid test cases"}
    task = execute_code_task.delay(language, user_code, test_cases)

    return {
        "task_id": task.id
    }

@app.route("/student/test/submit/<int:app_id>", methods=["POST"])
@login_required
@role_required("student")
def submit_test(app_id):

    application = Application.query.get_or_404(app_id)

    if application.student_id != current_user.id:
        abort(403)

    test = OnlineTest.query.filter_by(
        job_id=application.job_id
    ).first_or_404()

    # ===============================
    # 🔒 TRANSACTION LOCK (CRITICAL)
    # ===============================
    with db.session.begin():

        attempt = (
            TestAttempt.query
            .filter_by(application_id=app_id)
            .with_for_update()
            .first_or_404()
        )

        if attempt.status != "In Progress":
            flash("Test already submitted.", "warning")
            return redirect(url_for("student_dashboard"))

        # ================= STORE SNAPSHOT =================
        answers_only = {
            k: v for k, v in request.form.items()
            if k.startswith("q")
        }

        attempt.saved_answers = json.dumps(answers_only)

        questions = TestQuestion.query.filter_by(
            test_id=test.id
        ).all()

        score = 0
        coding_answers_combined = ""

        # ================= SCORING =================
        for q in questions:

            answer = answers_only.get(f"q{q.id}", "").strip()
            language = request.form.get(f"lang{q.id}", "python")

            # ---------- MCQ ----------
            if q.section == "MCQ":
                if answer == q.correct_option:
                    score += q.marks

            # ---------- CODING ----------
            elif q.section == "CODING":

                if not answer:
                    continue

                coding_answers_combined += answer

                try:
                    cases = json.loads(q.test_cases)
                except Exception:
                    continue

                passed = True

                for case in cases:
                    output, error = execute_multi_language(
                        language,
                        answer,
                        case.get("input")
                    )

                    if error or output.strip() != str(case.get("output")).strip():
                        passed = False
                        break

                if passed:
                    score += q.marks

        # ================= FINAL STATUS =================
        attempt.score = score
        attempt.end_time = datetime.utcnow()
        attempt.status = (
            "Qualified" if score >= test.pass_marks else "Rejected"
        )

        # ================= SIMILARITY CHECK =================
        previous_attempts = (
            TestAttempt.query
            .filter(
                TestAttempt.test_id == test.id,
                TestAttempt.id != attempt.id
            )
            .limit(50)
            .all()
        )

        highest_similarity = 0

        for prev in previous_attempts:

            if not prev.saved_answers:
                continue

            try:
                prev_data = json.loads(prev.saved_answers)
            except Exception:
                continue

            prev_code = "".join(
                v for k, v in prev_data.items()
                if k.startswith("q")
            )

            sim = calculate_similarity(prev_code, coding_answers_combined)
            highest_similarity = max(highest_similarity, sim)

        attempt.malpractice_percentage = highest_similarity

        # 🚨 Auto reject if plagiarism high
        if highest_similarity > 85:
            attempt.status = "Rejected"
            db.session.add(AuditLog(
                user_id=current_user.id,
                action=f"Auto rejected due to {highest_similarity}% coding similarity"
            ))

        # ================= ROUND CREATION =================
        existing_round = PlacementRound.query.filter_by(
            application_id=app_id,
            round_name="Aptitude"
        ).first()

        if not existing_round:
            db.session.add(PlacementRound(
                application_id=app_id,
                round_name="Aptitude",
                marks=score,
                max_marks=test.total_marks,
                status=attempt.status
            ))

        # ================= UPDATE APPLICATION =================
        application.status = (
            "Shortlisted"
            if attempt.status == "Qualified"
            else "Rejected"
        )

    flash("Test Submitted Successfully!", "success")
    return redirect(url_for("student_dashboard"))

@csrf.exempt
@app.route("/student/test/auto-submit/<int:app_id>", methods=["POST"])
@login_required
@role_required("student")
def auto_submit_test(app_id):

    with db.session.begin():

        attempt = (
            TestAttempt.query
            .filter_by(application_id=app_id)
            .with_for_update()
            .first_or_404()
        )

        if attempt.status != "In Progress":
            return {"status": "done"}

        application = Application.query.get_or_404(app_id)

        test = OnlineTest.query.filter_by(
            job_id=application.job_id
        ).first()

        if not test:
            return {"status": "error"}

        answers_only = {
            k: v for k, v in request.form.items()
            if k.startswith("q")
        }

        attempt.saved_answers = json.dumps(answers_only)
        attempt.end_time = datetime.utcnow()
        attempt.score = 0
        attempt.status = "Rejected"
        attempt.auto_submitted = True

        # Prevent duplicate round
        existing_round = PlacementRound.query.filter_by(
            application_id=app_id,
            round_name="Aptitude"
        ).first()

        if not existing_round:
            db.session.add(PlacementRound(
                application_id=app_id,
                round_name="Aptitude",
                marks=0,
                max_marks=test.total_marks,
                status="Rejected",
                remarks="Auto submitted (Time Expired)"
            ))

        application.status = "Rejected"

    return {"status": "submitted"}

@csrf.exempt
@app.route("/student/test/violation/<int:app_id>", methods=["POST"])
@login_required
@role_required("student")
def track_violation(app_id):

    attempt = TestAttempt.query.filter_by(application_id=app_id).first()
    if attempt:
        attempt.malpractice_count = (attempt.malpractice_count or 0) + 1
        db.session.commit()

    return {"status": "recorded"}

# ---------------- COMPANY DASHBOARD ----------------
@app.route("/company")
@login_required
@role_required("company")
def company_dashboard():

    # ===============================
    # 1️⃣ Get Company Jobs
    # ===============================
    jobs = Job.query.filter_by(company_id=current_user.id).all()
    # ===============================
    # 2️⃣ Get Company Tests
    # ===============================
    tests = OnlineTest.query.filter_by(company_id=current_user.id).all()
    # Map job_id -> test_id
    job_tests = {}
    test_job_ids = []

    for t in tests:
        job_tests[t.job_id] = t.id
        test_job_ids.append(t.job_id)

    # ===============================
    # 3️⃣ KPI Counts
    # ===============================
    company_counts = {
        "jobs": len(jobs),

        "applications": (
            Application.query
            .join(Job)
            .filter(Job.company_id == current_user.id)
            .count()
        ),

        "shortlisted": (
            Application.query
            .join(Job)
            .filter(
                Job.company_id == current_user.id,
                Application.status.in_(["Shortlisted", "Interview"])
            )
            .count()
        )
    }
    pending_technical = (
        Application.query
        .join(Job, Application.job_id == Job.id)
        .join(PlacementRound, PlacementRound.application_id == Application.id)
        .filter(
            Job.company_id == current_user.id,
            PlacementRound.round_name == "Aptitude",
            PlacementRound.status == "Qualified",
            Application.status == "Shortlisted"
        )
        .count()
    )
    # ===============================
    # 4️⃣ Top Performer Highlight
    # ===============================
    highlight_query = (
        db.session.query(
            User.name,
            Job.title,
            Application.package
        )
        .join(Application, Application.student_id == User.id)
        .join(Job, Application.job_id == Job.id)
        .filter(
            Job.company_id == current_user.id,
            Application.status == "Selected"
        )
        .order_by(Application.package.desc())
        .first()
    )

    highlight_data = None
    if highlight_query:
        highlight_data = {
            "student": highlight_query[0],
            "job": highlight_query[1],
            "package": highlight_query[2]
        }

    # ===============================
    # 5️⃣ Render Template
    # ===============================
    return render_template(
        "company/dashboard.html",
        jobs=jobs,
        company_counts=company_counts,
        pending_technical=pending_technical,
        company_highlight=highlight_data,
        job_tests=job_tests,
        test_job_ids=test_job_ids
    )


@app.route("/company/profile", methods=["GET", "POST"])
@login_required
@role_required("company")
def company_profile():
    if request.method == "POST":
        current_user.company_hr_name = request.form["hr_name"]
        current_user.company_website = request.form["website"]
        current_user.company_location = request.form["location"]
        current_user.company_description = request.form["description"]
        current_user.is_verified = False
        db.session.commit()
        flash("Company profile updated. Waiting for verification.", "info")
        return redirect(url_for("company_dashboard"))

    return render_template("company/profile.html", company=current_user)

@app.route("/company/job/new", methods=["GET", "POST"])
@login_required
@role_required("company")
def create_job():
    if request.method == "POST":
        min_cgpa = request.form.get("min_cgpa")
        last_date = request.form.get("last_date")
        db.session.add(Job(
            title=request.form["title"],
            description=request.form["description"],
            company_id=current_user.id,
            min_cgpa=float(min_cgpa) if min_cgpa else None,
            eligible_department=request.form.get("department"),
            last_date=datetime.strptime(last_date, "%Y-%m-%d").date() if last_date else None
        ))

        db.session.commit()
        flash("Job posted", "success")
        return redirect(url_for("company_dashboard"))
    return render_template("company/job_form.html")

@app.route("/company/applications/<int:job_id>")
@login_required
@role_required("company")
def company_applications(job_id):

    job = Job.query.get_or_404(job_id)
    # 🔒 Ensure job belongs to this company
    if job.company_id != current_user.id:
        abort(403)

    applications = (
        db.session.query(Application, User, StudentProfile, PlacementConsent)
        .join(User, Application.student_id == User.id)
        .outerjoin(StudentProfile, StudentProfile.student_id == User.id)
        .outerjoin(PlacementConsent, PlacementConsent.student_id == User.id)
        .filter(Application.job_id == job_id)
        .all()
    )
    return render_template(
        "company/applications.html",
        applications=applications,
        job=job
    )


@app.route("/company/application/<int:app_id>/update/<string:action>")
@login_required
@role_required("company")
def update_application_status(app_id, action):

    application = Application.query.get_or_404(app_id)
    if action == "shortlist":
        application.status = "Shortlisted"

    elif action == "reject":
        application.status = "Rejected"

    else:
        abort(400)

    db.session.add(AuditLog(
    user_id=current_user.id,
    action=f"Updated application {application.id} to {application.status}"
    ))

    db.session.commit()
    flash(f"Applicant {application.status}", "success")
    return redirect(request.referrer or url_for("company_dashboard"))

@app.route("/company/application/<int:app_id>/round", methods=["GET", "POST"])
@login_required
@role_required("company")
def conduct_round(app_id):

    application = Application.query.get_or_404(app_id)
    if request.method == "POST":
        round_name = request.form["round_name"]
        marks = int(request.form["marks"])
        max_marks = int(request.form["max_marks"])
        pass_marks = int(request.form["pass_marks"])

        status = "Qualified" if marks >= pass_marks else "Rejected"

        # =========================================
        # 🔒 VALIDATION 1: Aptitude before Technical
        # =========================================
        if round_name == "Technical":
            aptitude_round = PlacementRound.query.filter_by(
                application_id=app_id,
                round_name="Aptitude",
                status="Qualified"
            ).first()

            if not aptitude_round:
                flash("Student must qualify Aptitude before Technical Round.", "danger")
                return redirect(request.url)

        # =========================================
        # 🔒 VALIDATION 2: Technical before HR
        # =========================================
        if round_name == "HR":
            technical_round = PlacementRound.query.filter_by(
                application_id=app_id,
                round_name="Technical",
                status="Qualified"
            ).first()

            if not technical_round:
                flash("Student must qualify Technical Round before HR.", "danger")
                return redirect(request.url)

        # =========================================
        # 🚫 Prevent Duplicate Same Round
        # =========================================
        existing_round = PlacementRound.query.filter_by(
            application_id=app_id,
            round_name=round_name
        ).first()

        if existing_round:
            flash(f"{round_name} round already conducted.", "warning")
            return redirect(request.url)

        # =========================================
        # ✅ Create Round
        # =========================================
        new_round = PlacementRound(
            application_id=app_id,
            round_name=round_name,
            marks=marks,
            max_marks=max_marks,
            status=status,
            remarks=request.form.get("remarks")
        )
        db.session.add(new_round)

        # =========================================
        # 🎯 UPDATE APPLICATION STATUS
        # =========================================
        if round_name == "HR" and status == "Qualified":
            application.status = "Selected"
        elif status == "Qualified":
            application.status = "Interview"
        else:
            application.status = "Rejected"
        # =========================================
        # 🔔 Notify Student
        # =========================================
        db.session.add(Notification(
            user_id=application.student_id,
            role="student",
            title="Round Update",
            message=f"You are {status} in {round_name} round",
            link=url_for("student_application_view", app_id=application.id)
        ))
        # =========================================
        # 🔔 Notify Staff
        # =========================================
        staff_users = User.query.filter_by(role="staff").all()
        for staff in staff_users:
            db.session.add(Notification(
                user_id=staff.id,
                role="staff",
                title="Round Progress",
                message=f"Student moved to {round_name} round",
                link=url_for("staff_application_review", app_id=application.id)
            ))

        db.session.commit()
        flash("Round evaluation saved successfully.", "success")
        return redirect(url_for("company_dashboard"))

    # ================================
    # GET PART
    # ================================
    conducted_rounds = [
        r.round_name
        for r in PlacementRound.query.filter_by(application_id=app_id).all()
    ]

    return render_template(
        "company/round_form.html",
        application=application,
        conducted_rounds=conducted_rounds
    )

@app.route("/staff/companies")
@login_required
@role_required("staff")
def staff_companies():
    companies = User.query.filter_by(role="company").all()
    return render_template(
        "staff/companies.html",
        companies=companies
    )

@app.route("/staff/company/view/<int:company_id>")
@login_required
@role_required("staff")
def staff_view_company(company_id):
    company = User.query.filter_by(
        id=company_id,
        role="company"
    ).first_or_404()

    return render_template(
        "staff/company_profile.html",
        company=company
    )

def check_final_selection(application_id):
    rounds = PlacementRound.query.filter_by(
        application_id=application_id
    ).order_by(PlacementRound.conducted_at.asc()).all()

    if not rounds:
        return False
    for r in rounds:
        if r.status == "Rejected":
            return False
    last_round = rounds[-1]
    if last_round.round_name == "HR" and last_round.status == "Qualified":
        return True

    return False

@app.route("/company/tests")
@login_required
@role_required("company")
def company_test_overview():

    jobs = Job.query.filter_by(company_id=current_user.id).all()
    tests = OnlineTest.query.filter_by(
        company_id=current_user.id
    ).all()

    job_tests = {}
    for t in tests:
        job_tests[t.job_id] = t

    return render_template(
        "company/test_overview.html",
        jobs=jobs,
        job_tests=job_tests
    )


@app.route("/company/test/results/<int:test_id>")
@login_required
@role_required("company")
def company_test_results(test_id):

    test = OnlineTest.query.get_or_404(test_id)
    # Ensure test belongs to this company
    if test.company_id != current_user.id:
        abort(403)

    results = (
        db.session.query(
            User.name,
            StudentProfile.department,
            TestAttempt.score,
            TestAttempt.status
        )
        .join(Application, Application.student_id == User.id)
        .join(TestAttempt, TestAttempt.application_id == Application.id)
        .join(StudentProfile, StudentProfile.student_id == User.id)
        .filter(TestAttempt.test_id == test_id)   # ✅ Correct filter
        .order_by(TestAttempt.score.desc())
        .all()
    )

    return render_template(
        "company/test_results.html",
        results=results,
        test=test
    )


@app.route("/company/test/leaderboard/<int:test_id>")
@login_required
@role_required("company")
@cache.cached(timeout=60)
def company_test_leaderboard(test_id):

    test = OnlineTest.query.get_or_404(test_id)
    if test.company_id != current_user.id:
        abort(403)

    attempts = TestAttempt.query.filter_by(test_id=test_id).all()
    total_students = len(attempts)
    qualified = len([a for a in attempts if a.status == "Qualified"])
    rejected = len([a for a in attempts if a.status == "Rejected"])
    scores = [a.score for a in attempts if a.score is not None]
    avg_score = round(sum(scores) / len(scores), 2) if scores else 0
    highest_score = max(scores) if scores else 0
    mal_list = [a.malpractice_percentage or 0 for a in attempts]
    avg_malpractice = round(sum(mal_list) / total_students, 2) if total_students else 0


    # Ranking
    results = (
        db.session.query(
            User.name,
            StudentProfile.department,
            TestAttempt.score,
            TestAttempt.status,
            TestAttempt.malpractice_percentage
        )
        .join(Application, Application.student_id == User.id)
        .join(TestAttempt, TestAttempt.application_id == Application.id)
        .join(StudentProfile, StudentProfile.student_id == User.id)
        .filter(TestAttempt.test_id == test_id)
        .order_by(TestAttempt.score.desc())
        .all()
    )

    return render_template(
        "company/test_leaderboard.html",
        results=results,
        test=test,
        total_students=total_students,
        qualified=qualified,
        rejected=rejected,
        avg_score=avg_score,
        highest_score=highest_score,
        avg_malpractice=avg_malpractice
    )


from openpyxl import Workbook
from flask import send_file
import io

@app.route("/company/test/export/<int:test_id>")
@login_required
@role_required("company")
def export_test_results(test_id):

    # Get test
    test = OnlineTest.query.get_or_404(test_id)
    # Ensure test belongs to this company
    job = Job.query.get(test.job_id)
    if job.company_id != current_user.id:
        flash("Unauthorized access", "danger")
        return redirect(url_for("company_dashboard"))

    # Get only attempts for THIS test
    results = (
        db.session.query(
            User.name,
            StudentProfile.department,
            TestAttempt.score,
            TestAttempt.status
        )
        .join(Application, Application.student_id == User.id)
        .join(TestAttempt, TestAttempt.application_id == Application.id)
        .join(StudentProfile, StudentProfile.student_id == User.id)
        .filter(TestAttempt.test_id == test_id)
        .all()
    )
    # Sort safely (handle None scores)
    ranked = sorted(results, key=lambda x: x[2] if x[2] else 0, reverse=True)
    # Create Excel in memory
    wb = Workbook()
    ws = wb.active
    ws.title = "Test Results"
    ws.append(["Rank", "Student Name", "Department", "Score", "Status"])
    for i, r in enumerate(ranked, start=1):
        ws.append([
            i,
            r[0],
            r[1],
            r[2] if r[2] else 0,
            r[3]
        ])
    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    return send_file(
        output,
        as_attachment=True,
        download_name="test_results.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

# ---------------- STAFF ----------------
@app.route("/staff")
@login_required
@role_required("staff")
def staff_dashboard():

    total_students = User.query.filter_by(role="student").count()
    total_companies = User.query.filter_by(role="company").count()
    total_placed = Application.query.filter_by(status="Selected").count()

    return render_template(
        "staff/dashboard.html",
        total_students=total_students,
        total_companies=total_companies,
        total_placed=total_placed
    )

@app.route("/staff/test-overview")
@login_required
@role_required("staff")
def staff_test_overview_page():

    tests = (
        db.session.query(
            OnlineTest.id,
            OnlineTest.total_marks,
            User.name.label("company_name"),
            Job.title.label("job_title")
        )
        .join(User, OnlineTest.company_id == User.id)
        .join(Job, OnlineTest.job_id == Job.id)
        .all()
    )

    return render_template(
        "staff/test_overview_page.html",
        tests=tests
    )


@app.route("/staff/tests")
@login_required
@role_required("staff")
def staff_test_overview():

    tests = (
        db.session.query(OnlineTest, User.name, Job.title)
        .join(User, OnlineTest.company_id == User.id)
        .join(Job, OnlineTest.job_id == Job.id)
        .all()
    )

    return render_template(
        "staff/test_overview.html",
        tests=tests
    )

@app.route("/staff/test/leaderboard/<int:test_id>")
@login_required
@role_required("staff")
@cache.cached(timeout=60)
def staff_test_leaderboard(test_id):

    test = OnlineTest.query.get_or_404(test_id)
    attempts = TestAttempt.query.filter_by(test_id=test_id).all()
    total_students = len(attempts)
    qualified = len([a for a in attempts if a.status == "Qualified"])
    rejected = len([a for a in attempts if a.status == "Rejected"])
    scores = [a.score for a in attempts if a.score is not None]
    avg_score = round(sum(scores) / len(scores), 2) if scores else 0
    highest_score = max(scores) if scores else 0

    results = (
        db.session.query(
            User.name,
            StudentProfile.department,
            TestAttempt.score,
            TestAttempt.status,
            TestAttempt.malpractice_percentage
        )
        .join(Application, Application.student_id == User.id)
        .join(TestAttempt, TestAttempt.application_id == Application.id)
        .join(StudentProfile, StudentProfile.student_id == User.id)
        .filter(TestAttempt.test_id == test_id)
        .order_by(TestAttempt.score.desc())
        .all()
    )

    return render_template(
        "staff/test_leaderboard.html",
        results=results,
        test=test,
        total_students=total_students,
        qualified=qualified,
        rejected=rejected,
        avg_score=avg_score,
        highest_score=highest_score
    )

@app.route("/staff/verify-company/<int:company_id>")
@login_required
@role_required("staff")
def verify_company(company_id):
    company = User.query.get_or_404(company_id)
    company.is_verified = True
    db.session.add(AuditLog(
    user_id=current_user.id,
    action=f"Verified company ID {company.id}"
))

    db.session.commit()
    flash("Company verified", "success")
    return redirect(url_for("staff_dashboard"))

@app.route("/staff/statistics")
@login_required
@role_required("staff")
def staff_statistics():
    return render_template("staff/statistics.html")

@app.route("/staff/analytics")
@login_required
@role_required("staff")
@cache.cached(timeout=120)
def placement_analytics():

    # ---------------- Department-wise placement %
    dept_stats = (
        db.session.query(
            StudentProfile.department,
            db.func.count(Application.id).label("placed_count")
        )
        .join(Application, Application.student_id == StudentProfile.student_id)
        .filter(Application.status == "Selected")
        .group_by(StudentProfile.department)
        .all()
    )

    dept_totals = (
        db.session.query(
            StudentProfile.department,
            db.func.count(StudentProfile.student_id)
        )
        .group_by(StudentProfile.department)
        .all()
    )

    dept_total_map = dict(dept_totals)

    department_data = []
    for dept, placed in dept_stats:
        total = dept_total_map.get(dept, 1)
        percentage = round((placed / total) * 100, 2)
        department_data.append((dept, placed, total, percentage))
    # ---------------- Company-wise offers
    company_offers = (
        db.session.query(
            User.name,
            db.func.count(Application.id)
        )
        .join(Job, Job.company_id == User.id)
        .join(Application, Application.job_id == Job.id)
        .filter(Application.status == "Selected")
        .group_by(User.name)
        .all()
    )

    return render_template(
        "staff/analytics.html",
        department_data=department_data,
        company_offers=company_offers
    )


@app.route("/staff/toggle-offer-lock/<int:company_id>")
@login_required
@role_required("staff")
def toggle_offer_lock(company_id):
    company = User.query.get_or_404(company_id)
    company.offer_lock_enabled = not company.offer_lock_enabled
    db.session.commit()
    flash("Offer lock status updated", "success")
    return redirect(url_for("staff_dashboard"))


@app.route("/staff/announcement", methods=["GET", "POST"])
@login_required
@role_required("staff")
def staff_announcement():
    if request.method == "POST":
        db.session.add(Announcement(
            title=request.form["title"],
            message=request.form["message"]
        ))
        db.session.commit()
        flash("Announcement posted", "success")
        return redirect(url_for("staff_dashboard"))

    return render_template("staff/announcement_form.html")

@app.route("/staff/students/filter", methods=["GET", "POST"])
@login_required
@role_required("staff")
def student_filter():

    name = request.form.get("name")
    status = request.form.get("status")
    company = request.form.get("company")
    query = (
        db.session.query(User, StudentProfile, Application, Job)
        .join(StudentProfile, User.id == StudentProfile.student_id)
        .outerjoin(Application, Application.student_id == User.id)
        .outerjoin(Job, Application.job_id == Job.id)
        .filter(User.role == "student")
    )

    if name:
        query = query.filter(User.name.like(f"%{name}%"))

    if status:
        query = query.filter(Application.status == status)

    if company:
        query = query.filter(Job.company_id == int(company))

    results = query.distinct(User.id).all()
    companies = User.query.filter_by(role="company").all()

    return render_template(
        "staff/student_filter.html",
        students=results,
        companies=companies
    )

# ---------------- STAFF : VIEW ALL STUDENTS ----------------
@app.route("/staff/students")
@login_required
@role_required("staff")
def staff_students():
    students = (
        db.session.query(User, StudentProfile)
        .outerjoin(StudentProfile, User.id == StudentProfile.student_id)
        .filter(User.role == "student")
        .all()
    )

    return render_template(
        "staff/students.html",
        students=students
    )

@app.route("/staff/application/<int:app_id>")
@login_required
@role_required("staff")
def staff_application_review(app_id):
    application = Application.query.get_or_404(app_id)
    rounds = PlacementRound.query.filter_by(application_id=app_id).all()
    student = User.query.get(application.student_id)

    return render_template(
        "staff/application_review.html",
        application=application,
        rounds=rounds,
        student=student
    )


# ---------------- STAFF : VIEW STUDENT PROFILE (READ ONLY) ----------------
@app.route("/staff/student/<int:student_id>")
@login_required
@role_required("staff")
def staff_view_student(student_id):
    student = User.query.get_or_404(student_id)
    profile = StudentProfile.query.filter_by(student_id=student_id).first()
    consent = PlacementConsent.query.filter_by(student_id=student_id).first()

    return render_template(
        "staff/student_profile_view.html",
        student=student,
        profile=profile,
        consent=consent
    )

# ---------------- STAFF : GLOBAL PROFILE EDIT TOGGLE ----------------
@app.route("/staff/profile-edit-toggle/<string:action>")
@login_required
@role_required("staff")
def global_profile_edit_toggle(action):
    if action not in ["enable", "disable"]:
        abort(400)

    value = True if action == "enable" else False
    User.query.filter_by(role="student").update(
        {User.profile_edit_enabled: value}
    )
    db.session.commit()

    flash(
        f"Profile editing {'enabled' if value else 'disabled'} for ALL students",
        "success"
    )
    return redirect(url_for("staff_dashboard"))

# ---------------- STAFF : INDIVIDUAL PROFILE EDIT TOGGLE ----------------
@app.route("/staff/student/<int:student_id>/edit-toggle")
@login_required
@role_required("staff")
def student_profile_edit_toggle(student_id):
    student = User.query.get_or_404(student_id)
    student.profile_edit_enabled = not student.profile_edit_enabled
    db.session.commit()

    flash(
        f"Profile editing {'enabled' if student.profile_edit_enabled else 'disabled'} "
        f"for {student.name}",
        "info"
    )
    return redirect(url_for("staff_students"))


@app.route("/staff/compliance")
@login_required
@role_required("staff")
def compliance_dashboard():
    total_students = User.query.filter_by(role="student").count()
    placed_students = Application.query.filter_by(status="Selected").count()

    compliance = (
        round((placed_students / total_students) * 100, 2)
        if total_students else 0
    )

    return render_template(
        "staff/compliance.html",
        total_students=total_students,
        placed_students=placed_students,
        compliance=compliance
    )

@app.route("/staff/company/<int:company_id>")
@login_required
@role_required("staff")
def view_company_profile(company_id):
    company = User.query.filter_by(id=company_id, role="company").first_or_404()
    return render_template("staff/company_profile.html", company=company)

# ---------------- DASHBOARD COUNTS ----------------
@app.route("/stats/summary")
@cache.cached(timeout=60)
def stats_summary():

    students = User.query.filter_by(role="student").count()
    companies = User.query.filter_by(role="company", is_verified=True).count()
    placed = Application.query.filter_by(status="Selected").count()

    return {
        "students": students,
        "companies": companies,
        "placed": placed
    }

# ---------------- OFFER LETTER ----------------
@app.route("/offer-letter/<int:aid>")
@login_required
def offer_letter(aid):

    a = Application.query.get_or_404(aid)
    if a.student_id != current_user.id and current_user.role != "staff":
        abort(403)
    s = User.query.get(a.student_id)
    safe_name = secure_filename(s.name)
    file = f"Offer_Letter_{safe_name}.pdf"
    offer_folder = "uploads/offers"
    os.makedirs(offer_folder, exist_ok=True)
    path = os.path.join(offer_folder, file)

    c = canvas.Canvas(path, pagesize=A4)
    t = c.beginText(50, 800)
    t.textLine("OFFICIAL OFFER LETTER")
    t.textLine(f"Date: {datetime.utcnow().strftime('%d-%m-%Y')}")
    t.textLine(f"Dear {s.name},")
    t.textLine(f"We are pleased to offer you the role of {a.role}.")
    t.textLine(f"CTC: {a.package}")
    t.textLine(f"Location: {a.location}")
    t.textLine("HR Department")
    c.drawText(t)
    c.save()

    return send_from_directory("uploads/offers", file, as_attachment=True)


@app.route("/staff/export/placements")
@login_required
@role_required("staff")
def export_placements():

    placed = (
        db.session.query(User.name, Job.title, User.company_location)
        .join(Application, Application.student_id == User.id)
        .join(Job, Application.job_id == Job.id)
        .filter(Application.status == "Selected")
        .all()
    )

    return render_template(
        "staff/placement_export.html",
        placed=placed
    )

# ---------------- ERRORS ----------------
@app.errorhandler(403)
def e403(e): return render_template("errors/403.html"), 403

@app.errorhandler(404)
def e404(e): return render_template("errors/404.html"), 404

@app.errorhandler(Exception)
def handle_exception(e):
    db.session.rollback()
    logging.exception("Unhandled Exception Occurred")

    if app.debug:
        raise e
    return render_template("errors/500.html"), 500

# ---------------- RUN ----------------
if __name__ == "__main__":
    socketio.run(app, debug=True)