# =============================================================
# Setup
# =============================================================
from flask import Flask, render_template, render_template_string, request, redirect, jsonify, session, url_for, send_from_directory, abort, flash
from flask_sqlalchemy import SQLAlchemy
import json, os, datetime, threading, csv
from werkzeug.utils import secure_filename
from functools import wraps
from flask import session, flash, redirect, url_for
import time
from sqlalchemy import or_, func

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'current_student_id' not in session:
            flash('You must log in to perform this action.', 'warning')
            return redirect(url_for('student_login'))
        return f(*args, **kwargs)
    return decorated

# =============================================================
# Flask App Config & Secret
# =============================================================
app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'change-this-in-production-very-secret-key')

# =============================================================
# SQLAlchemy Database Config
# =============================================================
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///internship_portal.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)

# Predefined skills for registration and filtering UI
PREDEFINED_SKILLS = [
    'Python','JavaScript','Java','C++','SQL','React','Flask','Django','Node.js','AWS',
    'Docker','Kubernetes','Linux','Machine Learning','TensorFlow','Pandas','Data Analysis',
    'Unity','Cybersecurity','Blockchain'
]

# =============================================================
# Database Models
# =============================================================
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(100), nullable=False)
    education = db.Column(db.Text)
    skills = db.Column(db.Text)  # JSON string
    resume = db.Column(db.String(200))
    notifications_unread = db.Column(db.Integer, default=0)
    registered_at = db.Column(db.DateTime, default=datetime.datetime.utcnow)
    is_admin = db.Column(db.Boolean, default=False)
    is_superadmin = db.Column(db.Boolean, default=False)  # Only superadmins can accept/reject applications
    company_id = db.Column(db.Integer, db.ForeignKey('company.id'), nullable=True)

class Notification(db.Model):
    id = db.Column(db.String(50), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    message = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.datetime.utcnow)
    is_read = db.Column(db.Boolean, default=False)

class Internship(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    company = db.Column(db.String(100), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    skills = db.Column(db.Text)  # JSON string
    location = db.Column(db.String(50))
    duration = db.Column(db.String(50))
    openings = db.Column(db.Integer, default=1)
    created_at = db.Column(db.DateTime, default=datetime.datetime.utcnow)
    closed_at = db.Column(db.DateTime, nullable=True)

class Application(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    internship_id = db.Column(db.Integer, db.ForeignKey('internship.id'), nullable=False)
    applied_at = db.Column(db.DateTime, default=datetime.datetime.utcnow)
    status = db.Column(db.String(20), default='pending')  # pending, selected, rejected

class Blog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.datetime.utcnow)

class Company(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, unique=True)
    superadmin_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

# =============================================================
# FILES & STORAGE LOCATIONS
# =============================================================
BASE_DIR = os.path.dirname(__file__)
DATA_FILE = os.path.join(BASE_DIR, "data.json")
UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
ALLOWED_EXT = {"pdf", "doc", "docx", "txt"}

# CSV storage
CSV_DIR = BASE_DIR
INTERNSHIPS_CSV = os.path.join(CSV_DIR, "internships.csv")
APPLICATIONS_CSV = os.path.join(CSV_DIR, "applications.csv")

# In-memory containers (will be loaded from disk)
students = []
internships = []
blogs = []

# =============================================================
# CSV STORAGE & UTILITIES
# =============================================================
def ensure_csv_headers():
    """Create CSV files with headers if they do not exist."""
    if not os.path.exists(INTERNSHIPS_CSV):
        with open(INTERNSHIPS_CSV, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["id", "company", "title", "skills", "location", "duration", "openings", "created_at"])  # skills stored as JSON string
    if not os.path.exists(APPLICATIONS_CSV):
        with open(APPLICATIONS_CSV, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["id", "user_id", "internship_id", "applied_at", "status"]) 

def upsert_internships_from_csv():
    """Read internships from CSV and upsert into SQL."""
    if not os.path.exists(INTERNSHIPS_CSV):
        return
    with open(INTERNSHIPS_CSV, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if not row.get("title") or not row.get("company"):
                continue
            iid = row.get("id")
            internship = None
            if iid:
                try:
                    internship = db.session.get(Internship, int(iid))
                except Exception:
                    internship = None
            if not internship:
                internship = Internship()
            internship.company = row.get("company", "").strip()
            internship.title = row.get("title", "").strip()
            skills_str = row.get("skills", "")
            # Accept JSON string or comma-separated
            try:
                skills_list = json.loads(skills_str) if skills_str else []
            except Exception:
                skills_list = [s.strip() for s in skills_str.split(",") if s.strip()]
            internship.skills = json.dumps(skills_list)
            internship.location = row.get("location", "").strip()
            internship.duration = row.get("duration", "").strip()
            try:
                internship.openings = int(row.get("openings", 1) or 1)
            except Exception:
                internship.openings = 1
            created_raw = row.get("created_at") or datetime.datetime.now(datetime.timezone.utc).isoformat()
            try:
                internship.created_at = datetime.datetime.fromisoformat(created_raw)
            except Exception:
                internship.created_at = datetime.datetime.now(datetime.timezone.utc)
            db.session.add(internship)
        db.session.commit()

def append_internship_to_csv(internship: Internship):
    """Append a single internship row to CSV."""
    ensure_csv_headers()
    with open(INTERNSHIPS_CSV, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            internship.id,
            internship.company,
            internship.title,
            internship.skills,  # already JSON string
            internship.location or "",
            internship.duration or "",
            internship.openings or 1,
            (internship.created_at or datetime.datetime.now(datetime.timezone.utc)).isoformat()
        ])

def upsert_applications_from_csv():
    """Read applications CSV and upsert into SQL."""
    if not os.path.exists(APPLICATIONS_CSV):
        return
    with open(APPLICATIONS_CSV, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                app_id = int(row.get("id")) if row.get("id") else None
            except Exception:
                app_id = None
            try:
                user_id = int(row.get("user_id"))
                internship_id = int(row.get("internship_id"))
            except Exception:
                continue
            # If id exists, try to fetch; else create new
            app_obj = db.session.get(Application, app_id) if app_id else None
            if not app_obj:
                # Check for duplicate (user_id+internship_id)
                app_obj = Application.query.filter_by(user_id=user_id, internship_id=internship_id).first()
            if not app_obj:
                app_obj = Application(user_id=user_id, internship_id=internship_id)
            # Update fields
            applied_at_raw = row.get("applied_at") or datetime.datetime.now(datetime.timezone.utc).isoformat()
            try:
                app_obj.applied_at = datetime.datetime.fromisoformat(applied_at_raw)
            except Exception:
                app_obj.applied_at = datetime.datetime.now(datetime.timezone.utc)
            status = (row.get("status") or "pending").strip().lower()
            app_obj.status = status if status in {"pending","selected","rejected"} else "pending"
            db.session.add(app_obj)
        db.session.commit()

def append_application_to_csv(app_obj: Application):
    """Append a single application row to CSV."""
    ensure_csv_headers()
    with open(APPLICATIONS_CSV, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            app_obj.id,
            app_obj.user_id,
            app_obj.internship_id,
            (app_obj.applied_at or datetime.datetime.now(datetime.timezone.utc)).isoformat(),
            app_obj.status or "pending"
        ])

# =============================================================
# IN-MEMORY AND LEGACY PERSISTENCE
# =============================================================
def load_data():
    global students, internships, blogs
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
            students = d.get("students", [])
            internships = d.get("internships", [])
            blogs = d.get("blogs", [])

            # Convert string skills to list
            for s in students:
                if isinstance(s.get("skills"), str):
                    s["skills"] = [x.strip() for x in s["skills"].split(",") if x.strip()]
            for it in internships:
                if isinstance(it.get("skills"), str):
                    it["skills"] = [x.strip() for x in it["skills"].split(",") if x.strip()]

        except Exception as e:
            print("Failed to load data.json:", e)
            students, internships, blogs = [], [], []
    else:
        students, internships, blogs = [], [], []


def save_data():
    tmp = DATA_FILE + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"students": students, "internships": internships, "blogs": blogs}, f, ensure_ascii=False, indent=2)
        os.replace(tmp, DATA_FILE)
    except Exception as e:
        print("Failed to save data.json:", e)

_save_lock = threading.Lock()
def schedule_save():
    with _save_lock:
        save_data()

# =============================================================
# DATABASE INITIALIZATION & MIGRATION
# =============================================================
def init_db():
    global app
    """Initialize database and migrate data from JSON"""
    with app.app_context():
        db.create_all()
        
        # Check if data already exists
        if User.query.first() is None:
            migrate_from_json()

        ensure_csv_headers()
        # NEW Bootstrapping CSVs from data.json if empty
        for csv_path, data_key in [
            (INTERNSHIPS_CSV, 'internships'),
            (APPLICATIONS_CSV, 'applications')]:
            is_empty = False
            try:
                with open(csv_path, 'r', encoding='utf-8') as f:
                    lines = [row.strip() for row in f.readlines() if row.strip()]
                    # Must have more than a header to not be empty
                    if len(lines) <= 1:
                        is_empty = True
            except Exception:
                is_empty = True
            if is_empty:
                try:
                    with open(DATA_FILE, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                    if data.get(data_key):
                        # Write header
                        with open(csv_path, 'w', encoding='utf-8', newline='') as fw:
                            if csv_path == INTERNSHIPS_CSV:
                                writer = csv.writer(fw)
                                writer.writerow(["id","company","title","skills","location","duration","openings","created_at"])
                                for it in data[data_key]:
                                    writer.writerow([
                                        it.get('id', ''),
                                        it.get('company', ''),
                                        it.get('title', ''),
                                        json.dumps(it.get('skills', [])),
                                        it.get('location', ''),
                                        it.get('duration', ''),
                                        it.get('openings', 1),
                                        it.get('created_at', datetime.datetime.now(datetime.timezone.utc).isoformat())
                                    ])
                            elif csv_path == APPLICATIONS_CSV:
                                writer = csv.writer(fw)
                                writer.writerow(["id", "user_id", "internship_id", "applied_at", "status"])
                                for app in data[data_key]:
                                    writer.writerow([
                                        app.get('id', ''),
                                        app.get('user_id', ''),
                                        app.get('internship_id', ''),
                                        app.get('applied_at', datetime.datetime.now(datetime.timezone.utc).isoformat()),
                                        app.get('status', 'pending')
                                    ])
                except Exception as err:
                    print(f"Error bootstrapping CSV {csv_path} from JSON: {err}")
        try:
            upsert_internships_from_csv()
            upsert_applications_from_csv()
        except Exception as e:
            print(f"CSV sync on startup failed: {e}")

def migrate_from_json():
    """Migrate data from JSON file to SQL database"""
    try:
        with open(DATA_FILE, 'r') as f:
            data = json.load(f)
        
        # Migrate users
        for user_data in data.get('students', []):
            user = User(
                id=user_data['id'],
                name=user_data['name'],
                email=user_data['email'],
                password=user_data.get('password', 'default_password'),
                education=user_data.get('education', ''),
                skills=json.dumps(user_data.get('skills', [])),
                resume=user_data.get('resume'),
                notifications_unread=user_data.get('notifications_unread', 0),
                registered_at=datetime.datetime.fromisoformat(user_data.get('registered_at', datetime.datetime.now(datetime.timezone.utc).isoformat())),
                is_admin=user_data.get('email') == 'admin@edil.com'
            )
            db.session.add(user)
        
        # Migrate internships
        for internship_data in data.get('internships', []):
            internship = Internship(
                id=internship_data.get('id', len(data.get('internships', [])) + 1),
                company=internship_data['company'],
                title=internship_data['title'],
                skills=json.dumps(internship_data.get('skills', [])),
                location=internship_data.get('location', ''),
                duration=internship_data.get('duration', ''),
                openings=internship_data.get('openings', 1),
                created_at=datetime.datetime.fromisoformat(internship_data.get('created_at', datetime.datetime.now(datetime.timezone.utc).isoformat()))
            )
            db.session.add(internship)
        
        # Migrate blogs
        for blog_data in data.get('blogs', []):
            blog = Blog(
                title=blog_data['title'],
                body=blog_data['body'],
                created_at=datetime.datetime.fromisoformat(blog_data.get('created_at', datetime.datetime.now(datetime.timezone.utc).isoformat()))
            )
            db.session.add(blog)
        
        db.session.commit()
        print("Data migrated successfully from JSON to SQL database")
        
    except Exception as e:
        print(f"Error migrating data: {e}")
        db.session.rollback()

# =============================================================
# GENERAL HELPERS/UTILITY FUNCTIONS
# =============================================================
def student_by_id(sid):
    try:
        sid = int(sid)
    except:
        return None
    user = db.session.get(User, sid)
    if not user:
        return None
    # Convert to dict format for compatibility
    return {
        'id': user.id,
        'name': user.name,
        'email': user.email,
        'education': user.education or '',
        'skills': json.loads(user.skills) if user.skills else [],
        'resume': user.resume,
        'notifications_unread': user.notifications_unread,
        'registered_at': user.registered_at.isoformat() if user.registered_at else ''
    }

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXT

def all_known_skills():
    skills = set()
    for s in students:
        for sk in s.get("skills", []):
            skills.add(sk)
    for it in internships:
        for sk in it.get("skills", []):
            skills.add(sk)
    return sorted(skills)

def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()

def send_notification_to_student(sid, msg):
    st = student_by_id(sid)
    if not st:
        return False
    n = {"id": f"n{int(datetime.datetime.now(datetime.timezone.utc).timestamp()*1000)}", "msg": msg, "time": now_iso(), "read": False}
    st.setdefault("notifications", []).append(n)
    st["notifications_unread"] = st.get("notifications_unread", 0) + 1
    schedule_save()
    return True

def send_notification_to_student_db(user_id, message):
    """Send notification to a specific student using database"""
    notification = Notification(
        id=f"n{int(datetime.datetime.now().timestamp() * 1000)}",
        user_id=user_id,
        message=message
    )
    db.session.add(notification)
    
    # Update user's unread count
    user = db.session.get(User, user_id)
    if user:
        user.notifications_unread += 1

def calculate_profile_completion(student):
    """Calculate profile completion percentage"""
    completion = 0
    if student.get('name'): completion += 25
    if student.get('education'): completion += 25
    if student.get('skills') and len(student.get('skills', [])) > 0: completion += 25
    if student.get('resume'): completion += 25
    return completion

def get_student_recommendations(student):
    """Get recommended internships for a student based on skills"""
    st_skills = set([s.lower() for s in student.get("skills", [])])
    recommendations = []
    
    for idx, it in enumerate(internships):
        it_skills = set([s.lower() for s in it.get("skills", [])])
        overlap = st_skills & it_skills
        
        if overlap:
            match_score = int((len(overlap) / len(it_skills)) * 100) if it_skills else 0
            recommendations.append({
                "iid": idx,
                "company": it.get("company"),
                "title": it.get("title"),
                "match_score": match_score,
                "matched_skills": list(overlap),
                "openings": it.get("openings", 1)
            })
    
    return sorted(recommendations, key=lambda x: x["match_score"], reverse=True)

def get_selected_count_for_internship(internship_id: int) -> int:
    try:
        return Application.query.filter_by(internship_id=internship_id, status='selected').count()
    except Exception:
        return 0

# =============================================================
# CONTEXT PROCESSORS & TEMPLATE FILTERS
# =============================================================
@app.template_filter('json_to_list')
def json_to_list(value):
    """Converts a JSON string to a Python list."""
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return []
    return value

@app.template_filter('format_date')
def format_date(value, format="%Y-%m-%d"):
    """Formats a datetime object into a string."""
    if isinstance(value, str):
        try:
            return datetime.datetime.fromisoformat(value).strftime(format)
        except ValueError:
            return value
    return value.strftime(format)

# =============================================================
# MAIN FLASK ROUTES & ENDPOINTS
# =============================================================
@app.route('/uploads/<path:filename>')
def uploaded_file(filename):
    safe = os.path.basename(filename)
    path = os.path.join(UPLOAD_FOLDER, safe)
    if not os.path.exists(path):
        abort(404)
    return send_from_directory(UPLOAD_FOLDER, safe, as_attachment=True)

@app.route("/")
def home():
    """Show landing page first"""
    return render_template("common/landing.html")

# --- Student Dashboard ---
@app.route("/student/dashboard")
@login_required
def student_dashboard():
    """Modern student dashboard"""
    current_sid = session.get("current_student_id")
    
    # Get user from database
    current_user = db.session.get(User, current_sid)
    if not current_user:
        flash('Student not found', 'error')
        return redirect(url_for('student_login'))
    
    # Convert user to dict format for template compatibility
    student = {
        'id': current_user.id,
        'name': current_user.name,
        'email': current_user.email,
        'education': current_user.education or '',
        'skills': json.loads(current_user.skills) if current_user.skills else [],
        'resume': current_user.resume,
        'notifications_unread': current_user.notifications_unread,
        'registered_at': current_user.registered_at.isoformat() if current_user.registered_at else ''
    }
    
    # Calculate statistics from database
    applications_count = Application.query.filter_by(user_id=current_sid).count()
    accepted_count = Application.query.filter_by(user_id=current_sid, status='selected').count()
    pending_count = Application.query.filter_by(user_id=current_sid, status='pending').count()
    profile_completion = calculate_profile_completion(student)
    
    # Get student's applications from database
    my_applications = []
    applications = Application.query.filter_by(user_id=current_sid).all()
    for app in applications:
        internship = db.session.get(Internship, app.internship_id)
        if internship:
            if app.status == 'selected':
                status = 'accepted'
            elif app.status == 'rejected':
                status = 'rejected'
            else:
                status = 'pending'
            my_applications.append({
                'company': internship.company,
                'position': internship.title,
                'applied_date': app.applied_at.strftime('%Y-%m-%d') if app.applied_at else 'N/A',
                'status': status
            })
    
    # Get recommendations (simplified for now)
    recommended_internships = Internship.query.limit(3).all()
    recommended_list = []
    for internship in recommended_internships:
        recommended_list.append({
            'company': internship.company,
            'title': internship.title,
            'skills': json.loads(internship.skills) if internship.skills else []
        })
    
    return render_template('student/student_dashboard.html',
                         student=student,
                         applications_count=applications_count,
                         accepted_count=accepted_count,
                         pending_count=pending_count,
                         profile_completion=profile_completion,
                         my_applications=my_applications,
                         recommended_internships=recommended_list)

# --- Internship Listings ---
@app.route("/internships")
def internship_listings():
    # Identify current_user by session if present
    current_user = None
    current_sid = session.get("current_student_id")
    admin_id = session.get("current_admin_id")
    # Block admins/superadmins from this page
    if admin_id:
        from flask import abort
        user = db.session.get(User, admin_id)
        if user and (user.is_admin or user.is_superadmin):
            return redirect(url_for('company_dashboard'))
    if current_sid:
        current_user = db.session.get(User, current_sid)
    # Sync latest internships from CSV into SQL so display is always fresh
    try:
        upsert_internships_from_csv()
    except Exception as e:
        print(f"CSV sync (internships) failed: {e}")
    # Get search and filter parameters
    search_query = request.args.get('search', '').strip().lower()
    skill_filter = request.args.get('skill', '').strip().lower()
    location_filter = request.args.get('location', '').strip().lower()
    duration_filter = request.args.get('duration', '').strip().lower()
    sort_by = request.args.get('sort', 'recent')
    
    # Start with all internships from database
    query = Internship.query
    
    # Apply search filter
    if search_query:
        query = query.filter(
            db.or_(
                Internship.title.ilike(f'%{search_query}%'),
                Internship.company.ilike(f'%{search_query}%'),
                Internship.skills.ilike(f'%{search_query}%')
            )
        )
    
    # Apply location filter
    if location_filter:
        if location_filter == 'remote':
            query = query.filter(Internship.location.ilike('%remote%'))
        elif location_filter == 'onsite':
            query = query.filter(db.or_(
                Internship.location.ilike('%onsite%'),
                Internship.location.ilike('%on-site%')
            ))
        elif location_filter == 'hybrid':
            query = query.filter(Internship.location.ilike('%hybrid%'))
    
    # Apply duration filter
    if duration_filter:
        if duration_filter == '1-3':
            query = query.filter(db.or_(
                Internship.duration.ilike('%1%'),
                Internship.duration.ilike('%2%'),
                Internship.duration.ilike('%3%')
            ))
        elif duration_filter == '3-6':
            query = query.filter(db.or_(
                Internship.duration.ilike('%3%'),
                Internship.duration.ilike('%4%'),
                Internship.duration.ilike('%5%'),
                Internship.duration.ilike('%6%')
            ))
        elif duration_filter == '6+':
            query = query.filter(db.or_(
                Internship.duration.ilike('%7%'),
                Internship.duration.ilike('%8%'),
                Internship.duration.ilike('%9%'),
                Internship.duration.ilike('%10%'),
                Internship.duration.ilike('%11%'),
                Internship.duration.ilike('%12%'),
                Internship.duration.ilike('%year%')
            ))
    
    # Apply sorting - Default: Latest internships first (newest to oldest)
    if sort_by == 'recent':
        query = query.order_by(Internship.created_at.desc())
    elif sort_by == 'oldest':
        query = query.order_by(Internship.created_at.asc())
    elif sort_by == 'company':
        query = query.order_by(Internship.company)
    elif sort_by == 'title':
        query = query.order_by(Internship.title)
    else:
        # Default: Show latest added internships first
        query = query.order_by(Internship.created_at.desc())
    
    # Execute query once, then apply exact skill membership (not substring) on Python side
    base_list = query.all()
    if skill_filter:
        internships_list = [it for it in base_list if skill_filter in [s.lower() for s in (json.loads(it.skills or '[]'))]]
    else:
        internships_list = base_list
    filtered_internships = []
    open_internships = []
    closed_internships = []
    for idx, internship in enumerate(internships_list):
        internship_dict = {
            'id': internship.id,
            'company': internship.company,
            'title': internship.title,
            'skills': json.loads(internship.skills) if internship.skills else [],
            'location': internship.location or '',
            'duration': internship.duration or '',
            'openings': internship.openings,
            'created_at': internship.created_at.isoformat() if internship.created_at else '',
            'index': idx
        }
        # determine closed based on selected >= openings
        selected_count = get_selected_count_for_internship(internship.id)
        internship_dict['selected'] = selected_count
        is_closed = selected_count >= (internship.openings or 0)
        if is_closed:
            closed_internships.append(internship_dict)
        else:
            open_internships.append(internship_dict)
    
    # Uniqueness deduplication per bucket
    def dedupe_list(items):
        unique_keys = set()
        out = []
        for internship in items:
            skills_tuple = tuple(sorted([skill.lower() for skill in internship['skills']]))
            key = (internship['company'].strip().lower(), internship['title'].strip().lower(), skills_tuple)
            if key not in unique_keys:
                unique_keys.add(key)
                out.append(internship)
        return out

    open_unique = dedupe_list(open_internships)
    closed_unique = dedupe_list(closed_internships)

    # Build dynamic skills list from ALL internships in DB + predefined baseline
    try:
        all_rows = Internship.query.all()
        db_skills = set()
        for r in all_rows:
            try:
                for s in (json.loads(r.skills) if r.skills else []):
                    if s:
                        db_skills.add(s)
            except Exception:
                pass
        all_skills = sorted(set(PREDEFINED_SKILLS) | {s for s in db_skills})
    except Exception:
        all_skills = PREDEFINED_SKILLS

    return render_template('common/internship_listings.html', 
                         internships=open_unique,
                         closed_internships=closed_unique,
                         search_query=search_query,
                         skill_filter=skill_filter,
                         location_filter=location_filter,
                         duration_filter=duration_filter,
                         sort_by=sort_by,
                         all_skills=all_skills,
                         current_user=current_user)

# --- Notifications ---
@app.route("/notifications")  
@login_required
def notifications_page():
    """Modern notifications page"""
    current_sid = session.get("current_student_id")
    
    # Get user from database
    current_user = db.session.get(User, current_sid)
    if not current_user:
        flash('User not found', 'error')
        return redirect(url_for('student_login'))
    
    # Convert user to dict format for template compatibility
    current_student = {
        'id': current_user.id,
        'name': current_user.name,
        'email': current_user.email,
        'education': current_user.education or '',
        'skills': json.loads(current_user.skills) if current_user.skills else [],
        'resume': current_user.resume,
        'notifications_unread': current_user.notifications_unread,
        'registered_at': current_user.registered_at.isoformat() if current_user.registered_at else ''
    }
    
    return render_template('student/notifications.html', student=current_student)

# --- Settings ---
@app.route("/settings")
@login_required
def settings():
    """User settings page"""
    current_sid = session.get("current_student_id")
    
    # Get user from database
    current_user = db.session.get(User, current_sid)
    if not current_user:
        flash('User not found', 'error')
        return redirect(url_for('student_login'))
    
    # Convert user to dict format for template compatibility
    current_student = {
        'id': current_user.id,
        'name': current_user.name,
        'email': current_user.email,
        'education': current_user.education or '',
        'skills': json.loads(current_user.skills) if current_user.skills else [],
        'resume': current_user.resume,
        'notifications_unread': current_user.notifications_unread,
        'registered_at': current_user.registered_at.isoformat() if current_user.registered_at else ''
    }
    
    return render_template('student/settings.html', student=current_student)

@app.route("/settings/update", methods=["POST"])
@login_required
def settings_update():
    """Update user settings"""
    current_sid = session.get("current_student_id")
    
    current_user = db.session.get(User, current_sid)
    if not current_user:
        return jsonify({"status": "error", "message": "User not found"}), 404
    
    try:
        data = request.get_json()
        
        # Update user preferences
        if 'email_notifications' in data:
            # Store notification preferences (you can add a preferences field to User model)
            pass
        
        if 'profile_visibility' in data:
            # Store profile visibility settings
            pass
        
        db.session.commit()
        return jsonify({"status": "success", "message": "Settings updated successfully"})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500

# --- Help & Support ---
@app.route("/help")
def help_support():
    """Help and support page"""
    return render_template('common/help_support.html')

# --- Notifications Management ---
@app.route("/notifications/mark_read", methods=["POST"])
@login_required
def mark_notification_read():
    """Mark notification as read"""
    current_sid = session.get("current_student_id")
    
    try:
        data = request.get_json()
        notification_id = data.get('notification_id')
        
        notification = db.session.get(Notification, notification_id)
        if notification and notification.user_id == current_sid:
            notification.is_read = True
            # Update user's unread count
            user = db.session.get(User, current_sid)
            if user and user.notifications_unread > 0:
                user.notifications_unread -= 1
            
            db.session.commit()
            return jsonify({"status": "success"})
        else:
            return jsonify({"status": "error", "message": "Notification not found"}), 404
            
    except Exception as e:
        db.session.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route("/notifications/mark_all_read", methods=["POST"])
@login_required
def mark_all_notifications_read():
    """Mark all notifications as read"""
    current_sid = session.get("current_student_id")
    
    try:
        # Mark all user notifications as read
        Notification.query.filter_by(user_id=current_sid, is_read=False).update({'is_read': True})
        
        # Reset user's unread count
        user = db.session.get(User, current_sid)
        if user:
            user.notifications_unread = 0
        
        db.session.commit()
        return jsonify({"status": "success"})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500

# --- Profile Management ---
@app.route("/profile/skill/add", methods=["POST"])
@login_required
def add_skill():
    """Add skill to user profile"""
    current_sid = session.get("current_student_id")
    
    try:
        data = request.get_json()
        skill = data.get('skill', '').strip()
        
        if not skill:
            return jsonify({"status": "error", "message": "Skill cannot be empty"}), 400
        
        user = db.session.get(User, current_sid)
        if not user:
            return jsonify({"status": "error", "message": "User not found"}), 404
        
        # Get current skills
        current_skills = json.loads(user.skills) if user.skills else []
        
        # Add skill if not already present
        if skill.lower() not in [s.lower() for s in current_skills]:
            current_skills.append(skill)
            user.skills = json.dumps(current_skills)
            db.session.commit()
            return jsonify({"status": "success", "message": "Skill added successfully"})
        else:
            return jsonify({"status": "error", "message": "Skill already exists"}), 400
            
    except Exception as e:
        db.session.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route("/profile/skill/remove", methods=["POST"])
@login_required
def remove_skill():
    """Remove skill from user profile"""
    current_sid = session.get("current_student_id")
    
    try:
        data = request.get_json()
        skill = data.get('skill', '').strip()
        
        if not skill:
            return jsonify({"status": "error", "message": "Skill cannot be empty"}), 400
        
        user = db.session.get(User, current_sid)
        if not user:
            return jsonify({"status": "error", "message": "User not found"}), 404
        
        # Get current skills
        current_skills = json.loads(user.skills) if user.skills else []
        
        # Remove skill
        current_skills = [s for s in current_skills if s.lower() != skill.lower()]
        user.skills = json.dumps(current_skills)
        db.session.commit()
        
        return jsonify({"status": "success", "message": "Skill removed successfully"})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500

# --- User Profile ---
@app.route("/profile")
@login_required
def user_profile():
    """Modern user profile page"""
    current_sid = session.get("current_student_id")
    
    # Get user from database
    current_user = db.session.get(User, current_sid)
    if not current_user:
        flash('User not found', 'error')
        return redirect(url_for('student_login'))
    
    # Convert user to dict format for template compatibility
    current_student = {
        'id': current_user.id,
        'name': current_user.name,
        'email': current_user.email,
        'education': current_user.education or '',
        'skills': json.loads(current_user.skills) if current_user.skills else [],
        'resume': current_user.resume,
        'notifications_unread': current_user.notifications_unread,
        'registered_at': current_user.registered_at.isoformat() if current_user.registered_at else ''
    }
    
    # Calculate stats from database
    applications_count = Application.query.filter_by(user_id=current_sid).count()
    selected_count = Application.query.filter_by(user_id=current_sid, status='selected').count()
    rejected_count = Application.query.filter_by(user_id=current_sid, status='rejected').count()
    
    return render_template('student/user_profile.html',
                         student=current_student,
                         applications_count=applications_count,
                         selected_count=selected_count,
                         rejected_count=rejected_count)

@app.route("/profile/edit", methods=["POST"])
@login_required
def profile_edit():
    """Handle profile updates"""
    current_sid = session.get("current_student_id")
    
    student = student_by_id(current_sid)
    if not student:
        return jsonify({"ok": False}), 404
    
    # Update fields
    if 'firstName' in request.form and 'lastName' in request.form:
        student['name'] = f"{request.form['firstName']} {request.form['lastName']}"
    if 'email' in request.form:
        student['email'] = request.form['email'].strip()
    if 'education' in request.form:
        student['education'] = request.form['education'].strip()
    
    # Handle resume upload
    if 'resume' in request.files:
        f = request.files['resume']
        if f and f.filename and allowed_file(f.filename):
            fname = f"{current_sid}_" + secure_filename(f.filename)
            save_path = os.path.join(UPLOAD_FOLDER, fname)
            f.save(save_path)
            student['resume'] = fname
    
    schedule_save()
    flash('Profile updated successfully!', 'success')
    return redirect(url_for('user_profile'))

# --- Student Register ---
@app.route("/student/login", methods=["GET", "POST"])
def student_login():
    import hashlib
    if request.method == "POST":
        form_type = request.form.get("form_type", "login")
        if form_type == "register":
            # Registration logic
            name = request.form.get("name", "").strip()
            email = request.form.get("email", "").strip()
            password = request.form.get("password", "")
            education = request.form.get("education", "").strip()
            skills_list = request.form.getlist('skills')

            # Check if email already exists
            existing_user = User.query.filter_by(email=email).first()
            if existing_user:
                flash('Email already registered. Please use a different email or try logging in.', 'error')
                return render_template("student/student_login.html")

            resume_filename = None
            if 'resume' in request.files:
                f = request.files['resume']
                if f and f.filename and allowed_file(f.filename):
                    fname = secure_filename(f.filename)
                    save_path = os.path.join(UPLOAD_FOLDER, fname)
                    f.save(save_path)
                    resume_filename = fname
            try:
                new_user = User(
                    name=name,
                    email=email,
                    password=password,
                    education=education,
                    skills=json.dumps(skills_list),
                    resume=resume_filename,
                    notifications_unread=0,
                    registered_at=datetime.datetime.now(datetime.timezone.utc),
                    is_admin=False
                )
                db.session.add(new_user)
                db.session.commit()
                # Clear any admin session if present
                session.pop('current_admin_id', None)
                session['current_student_id'] = new_user.id
                # Flash message removed - silent registration
                return redirect(url_for('student_dashboard'))
            except Exception as e:
                db.session.rollback()
                flash(f'Registration failed: {str(e)}', 'error')
                return render_template('student/student_login.html', predefined_skills=PREDEFINED_SKILLS)
        else:
            # Login logic
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "").strip()
            password_hashed = hashlib.sha256(password.encode('utf-8')).hexdigest()
            user = User.query.filter_by(email=email).first()
            if user and user.password == password:
                if user.is_admin or user.is_superadmin:
                    flash("Invalid credentials. Please try again.", "error")
                    return render_template('student/student_login.html')
                # Clear any admin session if present
                session.pop('current_admin_id', None)
                session['current_student_id'] = user.id
                # Flash message removed - silent login
                log_path = os.path.join(BASE_DIR, "student_logins.csv")
                with open(log_path, "a", newline='', encoding='utf-8') as f:
                    writer = csv.writer(f)
                    writer.writerow([email, password_hashed, datetime.datetime.now(datetime.timezone.utc).isoformat()])
                return redirect(url_for('student_dashboard'))
            else:
                # Flash message removed - duplicate invalid credentials
                # Flash message removed - duplicate invalid credentials
                pass
    # Build dynamic skill options: union of predefined + skills present in internships
    try:
        all_rows = Internship.query.all()
        db_skills = set()
        for r in all_rows:
            try:
                for s in (json.loads(r.skills) if r.skills else []):
                    if s:
                        db_skills.add(s)
            except Exception:
                pass
        dynamic_skills = sorted(set(PREDEFINED_SKILLS) | {s for s in db_skills})
    except Exception:
        dynamic_skills = PREDEFINED_SKILLS
    return render_template('student/student_login.html', predefined_skills=dynamic_skills)

# --- Admin Auth ---
@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    import hashlib
    next_url = request.args.get('next') or request.form.get('next') or ''
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '').strip()
        password_hashed = hashlib.sha256(password.encode('utf-8')).hexdigest()
        user = User.query.filter_by(email=email).first()
        # Accept either plaintext (legacy) or sha256 hashed passwords
        is_pw_ok = False
        if user:
            try:
                is_pw_ok = (user.password == password) or (user.password == password_hashed)
            except Exception:
                is_pw_ok = False
        if user and is_pw_ok and (user.is_admin or user.is_superadmin):
            session['current_admin_id'] = user.id
            flash('Admin login successful!', 'success')
            # Redirect to next target if provided and allowed
            if next_url in ('company', 'company_register', '/company/register'):
                return redirect(url_for('company_register'))
            return redirect(url_for('admin_dashboard'))
        else:
            flash('Invalid credentials. Please try again.', 'error')
    return render_template('admin/admin_login.html', next_url=next_url)

def admin_login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if 'current_admin_id' not in session:
            flash('Please login as admin.', 'warning')
            return redirect(url_for('admin_login'))
        return f(*args, **kwargs)
    return wrapper

@app.route('/admin/dashboard')
@admin_login_required
def admin_dashboard():
    admin_user = db.session.get(User, session.get('current_admin_id'))
    total_companies = Company.query.count()
    pending_applications = Application.query.filter_by(status='pending').count()
    return render_template('admin/admin_dashboard.html',
                           total_companies=total_companies,
                           pending_applications=pending_applications,
                           is_superadmin=bool(admin_user.is_superadmin) if admin_user else False,
                           hide_nav_chrome=True)

@app.route('/admin/export/company_internships.csv')
@admin_login_required
def export_company_internships_csv():
    import io
    import csv as pycsv
    from datetime import datetime
    si = io.StringIO()
    writer = pycsv.writer(si)
    writer.writerow([
        'company','title','date_posted','openings','pending','accepted','rejected','total_applications',
        'fill_rate','acceptance_rate','rejection_rate','pending_rate','is_closed','days_since_posted','days_open','time_to_close_days'
    ])
    rows = Internship.query.all()
    for it in rows:
        today = datetime.utcnow()
        pending = Application.query.filter_by(internship_id=it.id, status='pending').count()
        accepted = Application.query.filter_by(internship_id=it.id, status='selected').count()
        rejected = Application.query.filter_by(internship_id=it.id, status='rejected').count()
        total = pending + accepted + rejected
        openings = (it.openings or 0)
        fill_rate = round((accepted / openings), 4) if openings else 0
        acceptance_rate = round((accepted / total), 4) if total else 0
        rejection_rate = round((rejected / total), 4) if total else 0
        pending_rate = round((pending / total), 4) if total else 0
        time_to_close_days = ''
        if it.closed_at and it.created_at:
            delta = it.closed_at - it.created_at
            time_to_close_days = delta.days
        is_closed = 1 if (accepted >= openings and openings > 0) or it.closed_at else 0
        days_since_posted = (today - it.created_at).days if it.created_at else ''
        days_open = ((it.closed_at or today) - it.created_at).days if it.created_at else ''
        writer.writerow([
            it.company,
            it.title,
            (it.created_at.isoformat() if it.created_at else ''),
            openings,
            pending,
            accepted,
            rejected,
            total,
            fill_rate,
            acceptance_rate,
            rejection_rate,
            pending_rate,
            is_closed,
            days_since_posted,
            days_open,
            time_to_close_days
        ])
    out = si.getvalue()
    from flask import Response
    return Response(out, mimetype='text/csv', headers={'Content-Disposition': 'attachment; filename=company_internships.csv'})

@app.route('/admin/export/students.csv')
@admin_login_required
def export_students_csv():
    import io
    import csv as pycsv
    from datetime import datetime
    si = io.StringIO()
    writer = pycsv.writer(si)
    writer.writerow([
        'name','email','applications_total','pending','accepted','rejected','num_skills',
        'conversion_rate','companies_applied','last_applied_at','has_resume','days_since_registered'
    ])
    students_q = User.query.filter_by(is_admin=False, is_superadmin=False).all()
    for u in students_q:
        total = Application.query.filter_by(user_id=u.id).count()
        accepted = Application.query.filter_by(user_id=u.id, status='selected').count()
        rejected = Application.query.filter_by(user_id=u.id, status='rejected').count()
        pending = Application.query.filter_by(user_id=u.id, status='pending').count()
        try:
            num_skills = len(json.loads(u.skills) if u.skills else [])
        except Exception:
            num_skills = 0
        # Distinct companies applied
        company_names = set()
        last_applied = None
        for app in Application.query.filter_by(user_id=u.id).all():
            it = db.session.get(Internship, app.internship_id)
            if it and it.company:
                company_names.add(it.company)
            if app.applied_at and (last_applied is None or app.applied_at > last_applied):
                last_applied = app.applied_at
        companies_applied = len(company_names)
        conversion_rate = round((accepted / total), 4) if total else 0
        has_resume = 1 if (u.resume and len(u.resume.strip())>0) else 0
        today = datetime.utcnow()
        days_since_registered = (today - u.registered_at).days if u.registered_at else ''
        writer.writerow([
            u.name, u.email, total, pending, accepted, rejected, num_skills,
            conversion_rate, companies_applied, (last_applied.isoformat() if last_applied else ''), has_resume, days_since_registered
        ])
    out = si.getvalue()
    from flask import Response
    return Response(out, mimetype='text/csv', headers={'Content-Disposition': 'attachment; filename=students.csv'})

# removed earlier duplicate is_duplicate_internship; canonical version is defined later in file

def logout_company():
    session.pop('current_admin_id', None)
    flash('Company logged out successfully.', 'success')
    return redirect('/company/register')
app.add_url_rule('/company/logout', view_func=logout_company, methods=['POST', 'GET'])

@app.route('/company/register', methods=['GET', 'POST'])
def company_register():
    import hashlib
    error = None
    active_tab = 'login'
    if request.method == 'POST':
        form_type = request.form.get('form_type', 'login')
        if form_type == 'register':
            # handle registration—NO session created!
            cname = request.form.get('company_name', '').strip()
            admin_name = request.form.get('admin_name', '').strip()
            email = request.form.get('email', '').strip().lower()
            password = request.form.get('password', '').strip()
            password2 = request.form.get('password2', '').strip()
            if User.query.filter_by(email=email).first():
                error = 'Email already registered, please login.'
            elif not cname or not admin_name or not email or not password:
                error = 'Please fill all fields.'
            elif password != password2:
                error = 'Passwords do not match.'
            elif Company.query.filter_by(name=cname).first():
                error = 'Company name already registered.'
            else:
                password_hashed = hashlib.sha256(password.encode('utf-8')).hexdigest()
                try:
                    new_user = User(
                        name=admin_name,
                        email=email,
                        password=password_hashed,
                        is_admin=True,
                        is_superadmin=True
                    )
                    db.session.add(new_user)
                    db.session.flush()
                    company = Company(name=cname, superadmin_id=new_user.id)
                    db.session.add(company)
                    db.session.flush()
                    # Link the creator to the company
                    new_user.company_id = company.id
                    db.session.commit()
                    # Flash message removed - silent registration
                    active_tab = 'login'
                except Exception as e:
                    db.session.rollback()
                    error = 'Could not register company/admin: ' + str(e)
        else:
            # handle login—Session key is created ONLY on valid login
            email = request.form.get('email', '').strip().lower()
            password = request.form.get('password', '').strip()
            password_hashed = hashlib.sha256(password.encode('utf-8')).hexdigest()
            attempted_user = User.query.filter_by(email=email).first()
            if attempted_user and attempted_user.password == password_hashed and attempted_user.is_superadmin:
                # Clear any student session if present
                session.pop('current_student_id', None)
                if 'current_admin_id' in session:
                    session.pop('current_admin_id')
                session['current_admin_id'] = attempted_user.id
                flash('Logged in successfully!', 'success')
                return redirect('/company/dashboard')
            else:
                error = 'Invalid company admin credentials.'
    # Always show login/register HTML for GET or failed POST
    return render_template('company/company_register.html', error=error, active_tab=active_tab)

@app.route('/company/dashboard')
@admin_login_required
def company_dashboard():
    if 'current_admin_id' not in session:
        return redirect('/company/register')
    admin_id = session['current_admin_id']
    user = db.session.get(User, admin_id)
    # Find this user's company
    company = None
    if user and user.company_id:
        company = db.session.get(Company, user.company_id)
    elif user:
        company = Company.query.filter((Company.superadmin_id==user.id)|(Company.name.ilike(f"%{user.name.split()[0]}%"))).first()
    if not company:
        flash("No company found.", 'danger')
        return redirect('/company/register')
    admins = User.query.filter_by(company_id=company.id).all()
    internships = Internship.query.filter_by(company=company.name).all()
    return render_template(
        'company/company_dashboard.html',
        company=company,
        admins=admins,
        internships=internships,
        total_openings=sum([(i.openings or 0) for i in internships]),
        total_internships=len(internships),
        total_admins=len(admins),
        # Explicit flags for base.html
        is_admin_portal=True,
        is_superadmin=bool(user.is_superadmin),
        current_user=user,
        current_company=company,
        hide_nav_chrome=False if user.is_superadmin else True
    )

# --- Apply Endpoints ---
@app.route("/apply", methods=["POST"])
def apply_form():
    try:
        sid = int(request.form.get("sid", ""))
        iid = int(request.form.get("iid", ""))
    except:
        return redirect(url_for('student_login'))
    
    s = student_by_id(sid)
    if s and 0 <= iid < len(internships):
        it = internships[iid]
        it.setdefault("app_ids", [])
        if s["id"] not in it["app_ids"]:
            it.setdefault("apps", []).append(s)
            it["app_ids"].append(s["id"])
            schedule_save()
            flash(f'Successfully applied to {it["title"]} at {it["company"]}!', 'success')
    
    return redirect(url_for('student_login'))

@app.route("/apply_ajax", methods=["POST"])
@login_required
def apply_ajax():
    data = request.get_json() or {}
    internship_id = data.get("internship_id")
    user_id = session.get("current_student_id")
    user = db.session.get(User, user_id)
    if user.is_admin:
        return jsonify({"status": "forbidden", "message": "Admins cannot apply for internships."}), 200
    if not internship_id:
        return jsonify({"status": "error", "message": "Missing internship ID"}), 400
    db_internship = db.session.get(Internship, int(internship_id))
    if not db_internship:
        return jsonify({"status": "error", "message": "Internship not found"}), 404
    # prevent applications to closed internships
    selected_count = get_selected_count_for_internship(db_internship.id)
    if selected_count >= (db_internship.openings or 0):
        return jsonify({"status": "closed", "message": "This internship is closed."}), 200
    already = Application.query.filter_by(user_id=user.id, internship_id=internship_id).first()
    if already:
        return jsonify({"status": "already", "message": "already applied"}), 200
    app_rec = Application(user_id=user.id, internship_id=internship_id, applied_at=datetime.datetime.now(datetime.timezone.utc), status='pending')
    db.session.add(app_rec)
    db.session.commit()
    append_application_to_csv(app_rec)
    send_notification_to_student_db(user.id, f"Your application for '{db_internship.title}' at {db_internship.company} has been submitted successfully.")
    db.session.commit()
    return jsonify({"status": "ok", "message": "applied"}), 200

# --- Login/Logout Endpoints ---
@app.route("/logout_student", methods=["POST"])
def logout_student():
    session.pop('current_student_id', None)
    flash('You have been logged out successfully.', 'success')
    return redirect(url_for('student_login'))

# --- Allocation ---
@app.route("/allocate/<int:iid>", methods=["GET", "POST"])
def allocate(iid):
    if iid < 0 or iid >= len(internships):
        flash('Internship not found', 'error')
        return redirect(url_for('student_login'))

    it = internships[iid]
    req_skills = set(it.get("skills", []))
    scored = sorted(it.get("apps", []), key=lambda s: len(req_skills & set(s.get("skills", []))), reverse=True)
    selected = scored[:it.get("openings", 1)]
    rejected = scored[it.get("openings", 1):]

    # Persist selection
    it['selected_ids'] = [int(s['id']) for s in selected]
    it['selected_ids'] = list(dict.fromkeys(it.get('selected_ids', [])))

    # Send notifications
    for s in selected:
        send_notification_to_student(s["id"], f"Congratulations! You have been ACCEPTED for '{it['title']}' at {it['company']}.")
    
    for s in rejected:
        send_notification_to_student(s["id"], f"Thank you for your interest in '{it['title']}' at {it['company']}. Unfortunately, you were not selected this time.")

    schedule_save()

    if request.method == "POST":
        feedback_data = request.form.get("feedback", "").strip()
        student_name = request.form.get("student_name")
        if feedback_data and student_name:
            it.setdefault("feedbacks", []).append({"student": student_name, "feedback": feedback_data, "time": now_iso()})
            schedule_save()
            flash('Feedback submitted successfully', 'success')
        return redirect(url_for("allocate", iid=iid))

    total_selected = len(selected)
    total_rejected = len(rejected)
    total_applied = len(it.get('apps', []))
    total_not_applied = max(total_applied - total_selected - total_rejected, 0)

    return render_template_string("""
<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>Allocation Results</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/css/bootstrap.min.css" rel="stylesheet">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.1/font/bootstrap-icons.css">
</head>
<body class="bg-light">
<div class="container py-4">
  <div class="d-flex justify-content-between align-items-center mb-4">
    <h3>Allocation Results for "{{ it['title'] }}"</h3>
    <a href="{{ url_for('internship_listings') }}" class="btn btn-outline-primary">
      <i class="bi bi-arrow-left me-2"></i>Back
    </a>
  </div>
  
  <div class="row">
    <div class="col-md-6 mb-4">
      <div class="card">
        <div class="card-body">
          <h5 class="card-title">Distribution Chart</h5>
          <canvas id="allocationChart"></canvas>
        </div>
      </div>
    </div>
    
    <div class="col-md-6 mb-4">
      <div class="card">
        <div class="card-body">
          <h5 class="card-title mb-3">Selected Students ({{ total_selected }})</h5>
          {% if selected %}
            <ul class="list-group">
              {% for s in selected %}
                <li class="list-group-item d-flex justify-content-between align-items-center">
                  <div>
                    <strong>{{ s['name'] }}</strong>
                    <br><small class="text-muted">{{ s['skills']|join(', ') }}</small>
                  </div>
                  <span class="badge bg-success rounded-pill">Selected</span>
                </li>
              {% endfor %}
            </ul>
          {% else %}
            <p class="text-muted">No students selected yet.</p>
          {% endif %}
        </div>
      </div>
    </div>
  </div>

  <div class="row">
    <div class="col-12">
      <div class="card">
        <div class="card-body">
          <h5 class="card-title mb-3">Rejected Students ({{ total_rejected }})</h5>
          {% if rejected %}
            <div class="accordion" id="rejectedAccordion">
              {% for s in rejected %}
                <div class="accordion-item">
                  <h2 class="accordion-header" id="heading{{ loop.index }}">
                    <button class="accordion-button collapsed" type="button" data-bs-toggle="collapse" 
                            data-bs-target="#collapse{{ loop.index }}">
                      {{ s['name'] }} - {{ s.get('education', 'N/A') }}
                    </button>
                  </h2>
                  <div id="collapse{{ loop.index }}" class="accordion-collapse collapse" 
                       data-bs-parent="#rejectedAccordion">
                    <div class="accordion-body">
                      <p><strong>Skills:</strong> {{ s['skills']|join(', ') }}</p>
                      <form method="post" class="mt-3">
                        <input type="hidden" name="student_name" value="{{ s['name'] }}">
                        <div class="mb-3">
                          <label class="form-label">Provide Feedback</label>
                          <textarea name="feedback" class="form-control" rows="3" 
                                    placeholder="Share constructive feedback to help the student improve..." required></textarea>
                        </div>
                        <button class="btn btn-primary btn-sm">
                          <i class="bi bi-send me-2"></i>Submit Feedback
                        </button>
                      </form>
                    </div>
                  </div>
                </div>
              {% endfor %}
            </div>
          {% else %}
            <p class="text-muted">No rejected students.</p>
          {% endif %}
        </div>
      </div>
    </div>
  </div>

  {% if it.get("feedbacks") %}
    <div class="row mt-4">
      <div class="col-12">
        <div class="card">
          <div class="card-body">
            <h5 class="card-title mb-3">Submitted Feedbacks</h5>
            <ul class="list-group">
              {% for fb in it['feedbacks'] %}
                <li class="list-group-item">
                  <strong>{{ fb['student'] }}</strong>
                  <p class="mb-1 mt-2">{{ fb['feedback'] }}</p>
                  <small class="text-muted">{{ fb.get('time', '')[:10] }}</small>
                </li>
              {% endfor %}
            </ul>
          </div>
        </div>
      </div>
    </div>
  {% endif %}
</div>

<script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/js/bootstrap.bundle.min.js"></script>
<script>
var ctx = document.getElementById('allocationChart').getContext('2d');
new Chart(ctx, {
    type: 'doughnut',
    data: {
        labels: ['Selected', 'Rejected', 'Not Applied'],
        datasets: [{
            data: [{{ total_selected }}, {{ total_rejected }}, {{ total_not_applied }}],
            backgroundColor: ['#198754','#dc3545','#6c757d']
        }]
    },
    options: { 
        responsive: true,
        plugins: {
            legend: {
                position: 'bottom'
            }
        }
    }
});
</script>
</body>
</html>
""", it=it, selected=selected, rejected=rejected, total_selected=total_selected, 
     total_rejected=total_rejected, total_not_applied=total_not_applied)

# --- Students / Companies Listing ---
@app.route("/students")
def list_students():
    return render_template_string("""
<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Students</title>
<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/css/bootstrap.min.css" rel="stylesheet">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.1/font/bootstrap-icons.css">
</head>
<body class="bg-light p-4">
  <div class="container">
    <div class="d-flex justify-content-between align-items-center mb-4">
      <h3>All Students</h3>
      <a href="{{ url_for('internship_listings') }}" class="btn btn-outline-primary">
        <i class="bi bi-arrow-left me-2"></i>Back
      </a>
    </div>
    
    <div class="card">
      <div class="card-body">
        <div class="table-responsive">
          <table class="table table-hover">
            <thead>
              <tr>
                <th>ID</th>
                <th>Name</th>
                <th>Email</th>
                <th>Education</th>
                <th>Skills</th>
                <th>Resume</th>
              </tr>
            </thead>
            <tbody>
            {% for s in students %}
              <tr>
                <td>{{ s['id'] }}</td>
                <td>{{ s['name'] }}</td>
                <td>{{ s.get('email', 'N/A') }}</td>
                <td>{{ s.get('education','N/A') }}</td>
                <td>
                  {% for skill in s.get('skills', [])[:3] %}
                    <span class="badge bg-primary me-1">{{ skill }}</span>
                  {% endfor %}
                  {% if s.get('skills')|length > 3 %}
                    <span class="badge bg-secondary">+{{ s.get('skills')|length - 3 }}</span>
                  {% endif %}
                </td>
                <td>
                  {% if s.get('resume') %}
                    <a href="/uploads/{{ s.get('resume') }}" target="_blank" class="btn btn-sm btn-outline-primary">
                      <i class="bi bi-download"></i>
                    </a>
                  {% else %}
                    <span class="text-muted">-</span>
                  {% endif %}
                </td>
              </tr>
            {% endfor %}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</body></html>
""", students=students)

@app.route("/companies")
def companies_list():
    return render_template_string("""
<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Companies</title>
<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/css/bootstrap.min.css" rel="stylesheet">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.1/font/bootstrap-icons.css">
</head>
<body class="bg-light p-4">
  <div class="container">
    <div class="d-flex justify-content-between align-items-center mb-4">
      <h3>Companies & Internships</h3>
      <div>
        <a href="{{ url_for('company_register') }}" class="btn btn-primary me-2">
          <i class="bi bi-plus-circle me-2"></i>Add Internship
        </a>
        <a href="{{ url_for('internship_listings') }}" class="btn btn-outline-primary">
          <i class="bi bi-arrow-left me-2"></i>Back
        </a>
      </div>
    </div>
    
    <div class="row">
      {% for it in internships %}
        <div class="col-md-6 mb-4">
          <div class="card h-100">
            <div class="card-body">
              <h5 class="card-title">{{ it['company'] }}</h5>
              <h6 class="card-subtitle mb-3 text-muted">{{ it['title'] }}</h6>
              <p><strong>Skills Required:</strong></p>
              <div class="mb-3">
                {% for skill in it['skills'] %}
                  <span class="badge bg-light text-dark me-1">{{ skill }}</span>
                {% endfor %}
              </div>
              <div class="row text-center">
                <div class="col-4">
                  <strong>{{ it.get('openings', 1) }}</strong>
                  <p class="small text-muted mb-0">Openings</p>
                </div>
                <div class="col-4">
                  <strong>{{ it.get('apps')|length }}</strong>
                  <p class="small text-muted mb-0">Applicants</p>
                </div>
                <div class="col-4">
                  <strong>{{ it.get('selected_ids', [])|length }}</strong>
                  <p class="small text-muted mb-0">Selected</p>
                </div>
              </div>
            </div>
          </div>
        </div>
      {% endfor %}
    </div>
  </div>
</body></html>
""", internships=internships)

# --- Blog Routes ---
@app.route("/blog")
def blog_list():
    return render_template_string("""
<!doctype html><html><head><meta charset="utf-8"><title>Blog</title>
<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/css/bootstrap.min.css" rel="stylesheet">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.1/font/bootstrap-icons.css">
</head>
<body class="bg-light p-4">
  <div class="container">
    <div class="d-flex justify-content-between align-items-center mb-4">
      <h3>Blog</h3>
      <div>
        <a href="/blog/new" class="btn btn-primary me-2">
          <i class="bi bi-plus-circle me-2"></i>New Post
        </a>
        <a href="{{ url_for('internship_listings') }}" class="btn btn-outline-primary">
          <i class="bi bi-arrow-left me-2"></i>Back
        </a>
      </div>
    </div>
    
    <div class="row">
      {% for b in blogs %}
        <div class="col-md-6 mb-4">
          <div class="card h-100">
            <div class="card-body">
              <h5 class="card-title">{{ b['title'] }}</h5>
              <p class="card-text text-muted small mb-3">
                By {{ b.get('author','Unknown') }} on {{ b.get('time','')[:10] }}
              </p>
              <p class="card-text">{{ b['body'][:200] }}{% if b['body']|length > 200 %}...{% endif %}</p>
              <a href="/blog/view/{{ loop.index0 }}" class="btn btn-sm btn-outline-primary">
                Read More <i class="bi bi-arrow-right ms-1"></i>
              </a>
            </div>
          </div>
        </div>
      {% else %}
        <div class="col-12">
          <div class="alert alert-info">No blog posts yet. Be the first to create one!</div>
        </div>
      {% endfor %}
    </div>
  </div>
</body></html>
""", blogs=blogs)

@app.route("/blog/new", methods=["GET","POST"])
def blog_new():
    if request.method == "POST":
        title = request.form.get("title","Untitled").strip()
        body = request.form.get("body","").strip()
        author = request.form.get("author","Anonymous").strip()
        
        blogs.insert(0, {
            "title": title,
            "body": body,
            "author": author,
            "time": now_iso()
        })
        schedule_save()
        flash('Blog post published successfully!', 'success')
        return redirect("/blog")
    
    return render_template_string("""
<!doctype html><html><head><meta charset="utf-8"><title>New Blog Post</title>
<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/css/bootstrap.min.css" rel="stylesheet"></head>
<body class="bg-light p-4">
  <div class="container">
    <div class="card">
      <div class="card-body">
        <h3 class="card-title mb-4">Create New Blog Post</h3>
        <form method="post">
          <div class="mb-3">
            <label class="form-label">Title</label>
            <input name="title" class="form-control" placeholder="Enter post title" required>
          </div>
          <div class="mb-3">
            <label class="form-label">Author</label>
            <input name="author" class="form-control" placeholder="Your name" required>
          </div>
          <div class="mb-3">
            <label class="form-label">Content</label>
            <textarea name="body" rows="10" class="form-control" placeholder="Write your post..." required></textarea>
          </div>
          <button class="btn btn-primary">Publish</button>
          <a href="/blog" class="btn btn-outline-secondary">Cancel</a>
        </form>
      </div>
    </div>
  </div>
</body></html>
""")

@app.route("/blog/view/<int:bid>")
def blog_view(bid):
    if bid < 0 or bid >= len(blogs):
        flash('Blog post not found', 'error')
        return redirect("/blog")
    
    b = blogs[bid]
    return render_template_string("""
<!doctype html><html><head><meta charset="utf-8"><title>{{ b['title'] }}</title>
<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/css/bootstrap.min.css" rel="stylesheet">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.1/font/bootstrap-icons.css">
</head>
<body class="bg-light p-4">
  <div class="container">
    <div class="card">
      <div class="card-body">
        <h2 class="card-title">{{ b['title'] }}</h2>
        <p class="text-muted mb-4">By {{ b.get('author','Unknown') }} on {{ b.get('time','')[:10] }}</p>
        <div class="blog-content" style="white-space: pre-wrap;">{{ b['body'] }}</div>
        <hr class="my-4">
        <a href="/blog" class="btn btn-outline-primary">
          <i class="bi bi-arrow-left me-2"></i>Back to Blog
        </a>
      </div>
    </div>
  </div>
</body></html>
""", b=b)

# --- Skill Suggestions ---
@app.route("/skill_suggest")
def skill_suggest():
    q = (request.args.get("q") or "").strip().lower()
    if not q:
        return jsonify({"suggestions": []})
    
    all_sk = all_known_skills()
    suggestions = [s for s in all_sk if q in s.lower()][:25]
    return jsonify({"suggestions": suggestions})

# --- Notifications API ---
@app.route("/api/notifications/list")
def api_notifications_list():
    sid = session.get("current_student_id")
    if not sid:
        return jsonify({"notifications": []})
    notifications = Notification.query.filter_by(user_id=sid).order_by(Notification.created_at.desc()).all()
    notifs = [{"id": n.id, "message": n.message, "is_read": n.is_read} for n in notifications]
    return jsonify({"notifications": notifs})

@app.route("/api/notifications/unread_count")
def api_notifications_unread_count():
    sid = session.get("current_student_id")
    if not sid:
        return jsonify({"unread": 0})
    user = db.session.get(User, sid)
    if not user:
        return jsonify({"unread": 0})
    return jsonify({"unread": user.notifications_unread})

@app.route("/api/notifications/toggle_read", methods=["POST"])
def api_notifications_toggle_read():
    data = request.get_json() or {}
    nid = data.get("id")
    sid = session.get("current_student_id")
    if not sid or not nid:
        return jsonify({"ok": False}), 400
    notification = db.session.get(Notification, nid)
    if not notification or notification.user_id != sid:
        return jsonify({"ok": False}), 404
    notification.is_read = not notification.is_read
    user = db.session.get(User, sid)
    if user:
        user.notifications_unread = Notification.query.filter_by(user_id=sid, is_read=False).count()
    db.session.commit()
    return jsonify({"ok": True})

@app.route("/api/notifications/delete", methods=["POST"])
def api_notifications_delete():
    data = request.get_json() or {}
    nid = data.get("id")
    sid = session.get("current_student_id")
    if not sid or not nid:
        return jsonify({"ok": False}), 400
    notification = db.session.get(Notification, nid)
    if not notification or notification.user_id != sid:
        return jsonify({"ok": False}), 404
    db.session.delete(notification)
    user = db.session.get(User, sid)
    if user:
        user.notifications_unread = Notification.query.filter_by(user_id=sid, is_read=False).count()
    db.session.commit()
    return jsonify({"ok": True})

@app.route("/api/notifications/mark_all", methods=["POST"])
def api_notifications_mark_all():
    sid = session.get("current_student_id")
    if not sid:
        return jsonify({"ok": False}), 400
    Notification.query.filter_by(user_id=sid, is_read=False).update({Notification.is_read: True})
    user = db.session.get(User, sid)
    if user:
        user.notifications_unread = 0
    db.session.commit()
    return jsonify({"ok": True})

# --- Admin-only Application Management ---
@app.route('/admin/applications', methods=['GET', 'POST'])
@admin_login_required
def admin_applications():
    user_id = session.get('current_admin_id')
    user = db.session.get(User, user_id) if user_id else None
    if not user or not user.is_superadmin:
        flash('Access denied: Only superadmins can manage applications.', 'error')
        return redirect(url_for('admin_login'))
    if request.method == 'POST':
        app_id = request.form.get('app_id')
        action = request.form.get('action')  # 'accept' or 'reject'
        application = db.session.get(Application, int(app_id))
        if application:
            if action == 'accept':
                application.status = 'selected'
                # Notify student of acceptance
                try:
                    internship = db.session.get(Internship, application.internship_id)
                    if internship:
                        send_notification_to_student_db(
                            application.user_id,
                            f"Congratulations! Your application for '{internship.title}' at {internship.company} has been ACCEPTED."
                        )
                except Exception:
                    pass
                db.session.commit()
                # Enforce openings cap and auto-reject remaining pending when cap reached
                internship = db.session.get(Internship, application.internship_id)
                if internship:
                    selected_count = Application.query.filter_by(internship_id=internship.id, status='selected').count()
                    if selected_count >= (internship.openings or 0):
                        Application.query.filter_by(internship_id=internship.id, status='pending').update({Application.status: 'rejected'})
                        db.session.commit()
            elif action == 'reject':
                application.status = 'rejected'
                # Notify student of rejection
                try:
                    internship = db.session.get(Internship, application.internship_id)
                    if internship:
                        send_notification_to_student_db(
                            application.user_id,
                            f"We appreciate your interest. Your application for '{internship.title}' at {internship.company} was REJECTED."
                        )
                except Exception:
                    pass
            db.session.commit()
            flash(f'Application has been {action}ed.', 'success')
    pending_apps = Application.query.all()
    app_data = []
    for app in pending_apps:
        student = db.session.get(User, app.user_id)
        internship = db.session.get(Internship, app.internship_id)
        app_data.append({
            'id': app.id,
            'student': student.name if student else '',
            'email': student.email if student else '',
            'internship': internship.title if internship else '',
            'company': internship.company if internship else '',
            'applied_at': app.applied_at,
            'status': app.status
        })
    return render_template('admin/admin_applications.html', applications=app_data)

# =============================================================
# AI Dashboard
# =============================================================
@app.route("/ai_dashboard")
def ai_dashboard():
    top_k = 5
    internship_matches = []
    
    for idx, it in enumerate(internships):
        req = set(it.get("skills", []))
        scores = []
        
        for s in students:
            s_sk = set(s.get("skills", []))
            overlap = len(req & s_sk)
            if overlap > 0:
                scores.append({
                    "student_id": s["id"],
                    "student_name": s["name"],
                    "overlap": overlap,
                    "skills": list(req & s_sk)
                })
        
        scores_sorted = sorted(scores, key=lambda x: x["overlap"], reverse=True)[:top_k]
        internship_matches.append({
            "iid": idx,
            "company": it.get("company"),
            "title": it.get("title"),
            "top": scores_sorted
        })
    
    totals = {"students": len(students), "internships": len(internships)}
    
    return render_template_string("""
<!doctype html><html><head><meta charset="utf-8"><title>AI Matching Dashboard</title>
<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/css/bootstrap.min.css" rel="stylesheet">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.1/font/bootstrap-icons.css">
</head>
<body class="bg-light p-4">
  <div class="container">
    <div class="d-flex justify-content-between align-items-center mb-4">
      <div>
        <h3>AI Matching Dashboard</h3>
        <p class="text-muted">Skill-based intelligent matching between students and internships</p>
      </div>
      <a href="{{ url_for('internship_listings') }}" class="btn btn-outline-primary">
        <i class="bi bi-arrow-left me-2"></i>Back
      </a>
    </div>
    
    <div class="row mb-4">
      <div class="col-md-6">
        <div class="card">
          <div class="card-body text-center">
            <h2 class="display-4">{{ totals.students }}</h2>
            <p class="text-muted mb-0">Total Students</p>
          </div>
        </div>
      </div>
      <div class="col-md-6">
        <div class="card">
          <div class="card-body text-center">
            <h2 class="display-4">{{ totals.internships }}</h2>
            <p class="text-muted mb-0">Active Internships</p>
          </div>
        </div>
      </div>
    </div>

    {% for im in internship_matches %}
      <div class="card mb-3">
        <div class="card-body">
          <h5 class="card-title">{{ im.title }} — {{ im.company }}</h5>
          {% if im.top %}
            <div class="table-responsive">
              <table class="table table-sm mb-0">
                <thead>
                  <tr>
                    <th>Student</th>
                    <th>Match Score</th>
                    <th>Matched Skills</th>
                  </tr>
                </thead>
                <tbody>
                  {% for t in im.top %}
                    <tr>
                      <td><strong>{{ t.student_name }}</strong></td>
                      <td><span class="badge bg-primary">{{ t.overlap }} skills</span></td>
                      <td>{{ t.skills|join(', ') }}</td>
                    </tr>
                  {% endfor %}
                </tbody>
              </table>
            </div>
          {% else %}
            <p class="text-muted mb-0">No matching students found</p>
          {% endif %}
        </div>
      </div>
    {% endfor %}
  </div>
</body></html>
""", internship_matches=internship_matches, totals=totals)

# =============================================================
# Recommendations
# =============================================================
@app.route("/recommendations")
def recommendations():
    if 'current_student_id' not in session:
        flash('Please login to view recommendations', 'warning')
        return redirect(url_for('student_login'))
    
    st = student_by_id(session['current_student_id'])
    if not st:
        flash('Student not found', 'error')
        return redirect(url_for('student_login'))

    recs = get_student_recommendations(st)
    
    return render_template_string("""
<!doctype html><html><head><meta charset="utf-8"><title>Recommendations</title>
<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/css/bootstrap.min.css" rel="stylesheet">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.1/font/bootstrap-icons.css">
</head>
<body class="bg-light p-4">
  <div class="container">
    <div class="d-flex justify-content-between align-items-center mb-4">
      <h3>Recommended Internships</h3>
      <a href="{{ url_for('internship_listings') }}" class="btn btn-outline-primary">
        <i class="bi bi-arrow-left me-2"></i>Back
      </a>
    </div>
    
    {% if recs %}
      <div class="row">
        {% for r in recs %}
          <div class="col-md-6 mb-4">
            <div class="card h-100">
              <div class="card-body">
                <h5 class="card-title">{{ r.title }}</h5>
                <h6 class="card-subtitle mb-3 text-muted">{{ r.company }}</h6>
                <p><strong>Matched Skills:</strong> {{ r.matched_skills|join(', ') }}</p>
                <div class="d-flex justify-content-between align-items-center">
                  <span class="badge bg-success">{{ r.match_score }}% match</span>
                  <form method="post" action="/apply">
                    <input type="hidden" name="sid" value="{{ current_user.id }}">
                    <input type="hidden" name="iid" value="{{ r.iid }}">
                    <button class="btn btn-sm btn-primary">
                      <i class="bi bi-send me-1"></i>Apply
                    </button>
                  </form>
                </div>
              </div>
            </div>
          </div>
        {% endfor %}
      </div>
    {% else %}
      <div class="alert alert-info">No recommendations found for your current skills.</div>
    {% endif %}
  </div>
</body></html>
""", recs=recs)

# --- Browse Internships ---
@app.route('/browse')
def browse_internships():
    """Browse-only internships, no dashboard or user-specific content"""
    from flask import g
    # sync internships
    try:
        upsert_internships_from_csv()
    except Exception as e:
        print(f"CSV sync (internships) failed: {e}")
    # All internships
    internships_list = Internship.query.order_by(Internship.created_at.desc()).all()
    filtered_internships = []
    for idx, internship in enumerate(internships_list):
        try:
            skills = json.loads(internship.skills) if internship.skills else []
        except:
            skills = []
        internship_dict = {
            'id': internship.id,
            'company': internship.company,
            'title': internship.title,
            'skills': skills,
            'location': internship.location or '',
            'duration': internship.duration or '',
            'openings': internship.openings,
            'created_at': internship.created_at.isoformat() if internship.created_at else '',
            'index': idx
        }
        filtered_internships.append(internship_dict)
    return render_template('common/browse_internships.html', internships=filtered_internships, current_user=None)

# =============================================================
# ENTRY POINT
# =============================================================
# Ensure data is loaded at startup
load_data()

def clean_internships_csv_and_json():
    # clean_internships()  # This function is undefined or not needed, just remove call
    pass

def start_dedup_thread():
    def periodic_clean():
        while True:
            try:
                clean_internships_csv_and_json()
            except Exception as e:
                print(f"[Internship deduplication error]: {e}")
            time.sleep(60)  # Run deduplication every 60 seconds
    t = threading.Thread(target=periodic_clean, daemon=True)
    t.start()

# Start maintenance clean thread at app startup
start_dedup_thread()  # Call right after your imports and before app.run or app instantiation.

# --- DB-level internship dedupe ---

def dedupe_internships_db():
    with app.app_context():
        try:
            rows = Internship.query.order_by(Internship.id.asc()).all()
            seen = set()
            deleted = 0
            for row in rows:
                key = (row.company.strip().lower(), row.title.strip().lower())
                if key in seen:
                    db.session.delete(row)
                    deleted += 1
                else:
                    seen.add(key)
            if deleted:
                db.session.commit()
                print(f"[DB Dedupe] Deleted {deleted} duplicate internships from SQL DB.")
        except Exception as e:
            db.session.rollback()
            print(f"[DB Dedupe] Error: {e}")


def start_db_dedup_thread():
    def periodic_db_clean():
        while True:
            try:
                dedupe_internships_db()
            except Exception as e:
                print(f"[DB Dedupe Thread] Error: {e}")
            time.sleep(60)
    t = threading.Thread(target=periodic_db_clean, daemon=True)
    t.start()

# Start DB dedupe thread on startup
start_db_dedup_thread()

# Update duplicate check to only use DB and CSV (no JSON)

def is_duplicate_internship(company, title, skills=None):
    cmp = company.strip().lower()
    ttl = title.strip().lower()
    db_q = Internship.query.filter(db.func.lower(Internship.company) == cmp, db.func.lower(Internship.title) == ttl)
    if db_q.first():
        return True, "SQL Database"
    try:
        with open(INTERNSHIPS_CSV, 'r', encoding='utf-8') as f:
            r = csv.DictReader(f)
            for row in r:
                if (row.get('company', '').strip().lower() == cmp and row.get('title', '').strip().lower() == ttl):
                    return True, "internships.csv"
    except Exception:
        pass
    return False, ""

# After adding an internship, enforce DB dedupe immediately
# Inside company_register POST success path, right after append_internship_to_csv(new_it):
#     dedupe_internships_db()

# --- Entry point ---
# Moved the entry-point block to the end of the file so all routes are registered before starting the server

def student_access_only(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        uid = session.get('current_student_id')
        user = db.session.get(User, uid) if uid else None
        if user and (user.is_admin or user.is_superadmin):
            flash('Admins cannot access the student portal.', 'error')
            return redirect(url_for('admin_dashboard'))
        return f(*args, **kwargs)
    return wrapper

def admin_access_only(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        aid = session.get('current_admin_id')
        user = db.session.get(User, aid) if aid else None
        if user and not (user.is_admin or user.is_superadmin):
            flash('Students cannot access the admin portal.', 'error')
            return redirect(url_for('student_dashboard'))
        return f(*args, **kwargs)
    return wrapper

# Wrap all student portal endpoints
def wrap_as_student_only():
    app.view_functions['student_dashboard'] = student_access_only(app.view_functions['student_dashboard'])
    app.view_functions['user_profile'] = student_access_only(app.view_functions['user_profile'])
    app.view_functions['recommendations'] = student_access_only(app.view_functions['recommendations'])
    # Add more student view endpoints as needed here

# Wrap all admin portal endpoints
def wrap_as_admin_only():
    app.view_functions['admin_dashboard'] = admin_access_only(app.view_functions['admin_dashboard'])
    app.view_functions['admin_applications'] = admin_access_only(app.view_functions['admin_applications'])
    app.view_functions['company_register'] = admin_access_only(app.view_functions['company_register'])
    # Add more admin view endpoints as needed here

wrap_as_student_only()
wrap_as_admin_only()

def create_or_ensure_root_admin():
    import hashlib
    root_email = 'root@admin.com'
    root_password = hashlib.sha256('rootadmin'.encode('utf-8')).hexdigest()
    root = User.query.filter_by(email=root_email).first()
    if not root:
        root = User(
            name='Root Admin',
            email=root_email,
            password=root_password,
            is_admin=True,
            is_superadmin=True
        )
        db.session.add(root)
        db.session.commit()
    else:
        # Always ensure root admin privileges and correct password
        update_needed = False
        if not root.is_admin:
            root.is_admin = True
            update_needed = True
        if not root.is_superadmin:
            root.is_superadmin = True
            update_needed = True
        if root.password != root_password:
            root.password = root_password
            update_needed = True
        if update_needed:
            db.session.commit()

def ensure_company_for_superadmin(user):
    if not user or not user.is_superadmin:
        return
    c = Company.query.filter_by(superadmin_id=user.id).first()
    if not c:
        temp_name = user.name + "'s Company" if user.email != 'root@admin.com' else 'Root Company'
        if Company.query.filter_by(name=temp_name).first():
            temp_name += ' (temp)'
        company = Company(name=temp_name, superadmin_id=user.id)
        db.session.add(company)
        db.session.commit()

# Execute on app startup
with app.app_context():
    create_or_ensure_root_admin()
    db.create_all() # to ensure Company
    root = User.query.filter_by(email='root@admin.com').first()
    if root:
        ensure_company_for_superadmin(root)

@app.route('/admin/manage_users', methods=['GET', 'POST'])
@admin_login_required
def manage_users():
    aid = session.get('current_admin_id')
    user = db.session.get(User, aid) if aid else None
    if not user or not user.is_superadmin:
        flash('Only a superadmin can manage users.', 'error')
        return redirect(url_for('admin_dashboard'))

    # Resolve current company for this superadmin
    company = None
    if user.company_id:
        company = db.session.get(Company, user.company_id)
    else:
        company = Company.query.filter((Company.superadmin_id==user.id)|(Company.name.ilike(f"%{user.name.split()[0]}%"))).first()
    if not company:
        flash('No company found for this admin.', 'danger')
        return redirect(url_for('admin_dashboard'))

    if request.method == 'POST':
        action = request.form.get('change')
        # Create a new admin/superadmin under this company
        if action == 'create_user':
            import hashlib
            name = (request.form.get('name') or '').strip()
            email = (request.form.get('email') or '').strip().lower()
            password = (request.form.get('password') or '').strip()
            role = (request.form.get('role') or 'admin').strip()  # 'admin' or 'superadmin'
            if not name or not email or not password:
                flash('Name, Email and Password are required.', 'danger')
                return redirect(url_for('manage_users'))
            if User.query.filter_by(email=email).first():
                flash('Email already exists.', 'danger')
                return redirect(url_for('manage_users'))
            try:
                pwd_h = hashlib.sha256(password.encode('utf-8')).hexdigest()
                new_admin = User(
                    name=name,
                    email=email,
                    password=pwd_h,
                    is_admin=True,
                    is_superadmin=(role == 'superadmin'),
                    company_id=company.id
                )
                db.session.add(new_admin)
                db.session.commit()
                flash(f"{role.capitalize()} created successfully.", 'success')
            except Exception as e:
                db.session.rollback()
                flash(f'Failed to create user: {e}', 'danger')
            return redirect(url_for('manage_users'))

        # Toggle permissions for an existing user in the same company
        uid = request.form.get('user_id')
        if uid:
            uid = int(uid)
            target = db.session.get(User, uid)
            if not target or target.company_id != company.id:
                flash('User not found in your company.', 'danger')
                return redirect(url_for('manage_users'))
            if target.id == user.id:
                flash('Cannot modify your own superadmin status.', 'danger')
                return redirect(url_for('manage_users'))
            if action == 'toggle_admin':
                target.is_admin = not target.is_admin
            if action == 'toggle_superadmin':
                target.is_superadmin = not target.is_superadmin
            db.session.commit()
            flash(f'Permissions updated for {target.email}', 'success')
        return redirect(url_for('manage_users'))

    # List only users from this company (excluding current superadmin)
    company_users = User.query.filter(User.company_id == company.id, User.id != user.id).all()
    return render_template('admin/manage_users.html', users=company_users)

# Duplicate route definitions for '/company/dashboard' removed to avoid conflicts

# --- DEBUG MINIMAL ROUTES ---
# removed debug test route '/zzztest' as irrelevant

# Removed minimal debug handler for '/company/dashboard' that returned plain text

@app.context_processor
def inject_portal_context():
    current_user = None
    company = None
    is_admin_portal = False
    is_superadmin = False
    try:
        if 'current_student_id' in session:
            current_user = db.session.get(User, session['current_student_id'])
        if 'current_admin_id' in session:
            admin = db.session.get(User, session['current_admin_id'])
            if admin:
                is_admin_portal = True
                is_superadmin = bool(admin.is_superadmin)
                current_user = admin
                # find company name
                if admin.company_id:
                    company = db.session.get(Company, admin.company_id)
                else:
                    company = Company.query.filter((Company.superadmin_id==admin.id)|(Company.name.ilike(f"%{admin.name.split()[0]}%"))).first()
    except Exception:
        pass
    return {
        'current_user': current_user,
        'current_company': company,
        'is_admin_portal': is_admin_portal,
        'is_superadmin': is_superadmin
    }

@app.route('/company/requests')
def company_requests():
    if 'current_admin_id' not in session:
        return redirect('/company/register')
    admin_id = session['current_admin_id']
    admin = db.session.get(User, admin_id)
    # Resolve company
    company = None
    if admin and admin.company_id:
        company = db.session.get(Company, admin.company_id)
    elif admin:
        company = Company.query.filter((Company.superadmin_id==admin.id)|(Company.name.ilike(f"%{admin.name.split()[0]}%"))).first()
    if not company:
        flash('No company found for this admin.', 'danger')
        return redirect('/company/register')
    # Build requests counts
    company_internships = Internship.query.filter_by(company=company.name).all()
    rows = []
    for it in company_internships:
        cnt = Application.query.filter_by(internship_id=it.id).count()
        rows.append({'title': it.title, 'openings': it.openings, 'requests': cnt, 'created_at': it.created_at})
    return render_template('company/company_requests.html', company=company, rows=rows)

def seed_default_company_and_internships():
    """Seed a default company with 4 internships if none exist, for filtering tests."""
    with app.app_context():
        try:
            if Internship.query.count() > 0:
                return
            # Ensure a superadmin owner exists (root)
            owner = User.query.filter_by(email='root@admin.com').first()
            if not owner:
                import hashlib
                root_pwd = hashlib.sha256('rootadmin'.encode('utf-8')).hexdigest()
                owner = User(name='Root Admin', email='root@admin.com', password=root_pwd, is_admin=True, is_superadmin=True)
                db.session.add(owner)
                db.session.flush()
            # Create default company
            demo_company = Company.query.filter_by(name='Demo Corp').first()
            if not demo_company:
                demo_company = Company(name='Demo Corp', superadmin_id=owner.id)
                db.session.add(demo_company)
                db.session.flush()
            # Link owner to company if not linked
            if not owner.company_id:
                owner.company_id = demo_company.id
            # Create 4 default internships
            default_internships = [
                {
                    'title': 'Backend Developer Intern',
                    'skills': ['Python', 'Flask', 'SQL'],
                    'location': 'Remote',
                    'duration': '3 months',
                    'openings': 2
                },
                {
                    'title': 'Frontend Developer Intern',
                    'skills': ['JavaScript', 'React', 'CSS'],
                    'location': 'Onsite',
                    'duration': '6 months',
                    'openings': 3
                },
                {
                    'title': 'Data Analyst Intern',
                    'skills': ['Python', 'Pandas', 'SQL'],
                    'location': 'Hybrid',
                    'duration': '1-3 months',
                    'openings': 1
                },
                {
                    'title': 'Cloud Ops Intern',
                    'skills': ['AWS', 'Linux', 'Scripting'],
                    'location': 'Remote',
                    'duration': '3-6 months',
                    'openings': 2
                }
            ]
            for it in default_internships:
                row = Internship(
                    company=demo_company.name,
                    title=it['title'],
                    skills=json.dumps(it['skills']),
                    location=it['location'],
                    duration=it['duration'],
                    openings=it['openings'],
                    created_at=datetime.datetime.now(datetime.timezone.utc)
                )
                db.session.add(row)
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            print(f"[Startup] seed_default_company_and_internships error: {e}")

def seed_anna_ameya_single_internships():
    """Ensure Anna Corp and Ameya Corp each have 1 default internship for testing."""
    with app.app_context():
        try:
            anna_c = Company.query.filter_by(name='Anna Corp').first()
            ameya_c = Company.query.filter_by(name='Ameya Corp').first()
            if anna_c:
                exists = Internship.query.filter_by(company=anna_c.name).first()
                if not exists:
                    row = Internship(
                        company=anna_c.name,
                        title='QA Automation Intern',
                        skills=json.dumps(['Python','Selenium','CI/CD']),
                        location='Remote',
                        duration='3 months',
                        openings=1,
                        created_at=datetime.datetime.now(datetime.timezone.utc)
                    )
                    db.session.add(row)
                    db.session.commit()
                    try:
                        append_internship_to_csv(row)
                    except Exception:
                        pass
            if ameya_c:
                exists = Internship.query.filter_by(company=ameya_c.name).first()
                if not exists:
                    row = Internship(
                        company=ameya_c.name,
                        title='Support Engineer Intern',
                        skills=json.dumps(['Linux','Networking','Scripting']),
                        location='Onsite',
                        duration='2 months',
                        openings=1,
                        created_at=datetime.datetime.now(datetime.timezone.utc)
                    )
                    db.session.add(row)
                    db.session.commit()
                    try:
                        append_internship_to_csv(row)
                    except Exception:
                        pass
        except Exception as e:
            db.session.rollback()
            print(f"[Startup] seed_anna_ameya_single_internships error: {e}")

def ensure_default_students():
    """Ensure two default student accounts exist: nayan@nayan.com (nayan), sam@sam.com (sam)."""
    with app.app_context():
        try:
            defaults = [
                { 'name': 'Nayan', 'email': 'nayan@nayan.com', 'password': 'nayan' },
                { 'name': 'Sam', 'email': 'sam@sam.com', 'password': 'sam' }
            ]
            for d in defaults:
                u = User.query.filter_by(email=d['email']).first()
                if not u:
                    u = User(
                        name=d['name'],
                        email=d['email'],
                        password=d['password'],
                        is_admin=False,
                        is_superadmin=False,
                        registered_at=datetime.datetime.now(datetime.timezone.utc),
                        notifications_unread=0
                    )
                    db.session.add(u)
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            print(f"[Seed] ensure_default_students error: {e}")

def cleanup_students_keep_defaults():
    """Remove all non-admin, non-superadmin users except default students and test2 for clean stats."""
    with app.app_context():
        try:
            whitelist = {'nayan@nayan.com', 'sam@sam.com', 'test2@test.com'}
            others = User.query.filter(
                (User.is_admin == False) & (User.is_superadmin == False) & (~User.email.in_(list(whitelist)))
            ).all()
            # Delete their applications first
            for u in others:
                Application.query.filter_by(user_id=u.id).delete()
                db.session.delete(u)
            db.session.commit()
            print(f"[Cleanup] Removed {len(others)} non-default student users.")
        except Exception as e:
            db.session.rollback()
            print(f"[Cleanup] Error while pruning students: {e}")

@app.route('/admin/cleanup_students', methods=['POST'])
@admin_login_required
def admin_cleanup_students():
    """Superadmin-only: prune students to defaults (Nayan, Sam, test2)."""
    aid = session.get('current_admin_id')
    user = db.session.get(User, aid) if aid else None
    if not user or not user.is_superadmin:
        flash('Only a superadmin can clean up students.', 'error')
        return redirect(url_for('admin_dashboard'))
    cleanup_students_keep_defaults()
    flash('Non-default student accounts removed (kept Nayan, Sam, test2).', 'success')
    return redirect(url_for('admin_dashboard'))

def adjust_default_student_dates():
    """Give Nayan and Sam distinct historical registration dates for analytics."""
    with app.app_context():
        try:
            nayan = User.query.filter_by(email='nayan@nayan.com').first()
            sam = User.query.filter_by(email='sam@sam.com').first()
            # Set stable different dates
            if nayan:
                nayan.registered_at = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=120)
            if sam:
                sam.registered_at = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=45)
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            print(f"[Seed] adjust_default_student_dates error: {e}")

def seed_past_internships_and_applications():
    """Create randomized past internships and attach varied applications for default students.
    Ensures some internships appear as 'closed' and dates vary to create up/down graphs."""
    with app.app_context():
        try:
            import random
            companies = ['Demo Corp', 'Anna Corp', 'Ameya Corp']
            specs = [
                ('Backend Apprentice', ['Python','Flask'], 'Remote', '3 months'),
                ('Frontend Trainee', ['JavaScript','React'], 'Onsite', '6 months'),
                ('Data Ops Intern', ['SQL','Pandas'], 'Hybrid', '2 months')
            ]
            created_rows = []
            for idx, cname in enumerate(companies):
                title = f"{specs[idx%len(specs)][0]} ({cname[:4]})"
                exists = Internship.query.filter_by(company=cname, title=title).first()
                if not exists:
                    age_days = random.randint(45, 240)
                    created_at = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=age_days)
                    close_gap = random.randint(7, 40)
                    openings = random.randint(1, 4)
                    row = Internship(
                        company=cname,
                        title=title,
                        skills=json.dumps(specs[idx%len(specs)][1]),
                        location=specs[idx%len(specs)][2],
                        duration=specs[idx%len(specs)][3],
                        openings=openings,
                        created_at=created_at,
                        closed_at=created_at + datetime.timedelta(days=close_gap)
                    )
                    db.session.add(row)
                    db.session.commit()
                    try:
                        append_internship_to_csv(row)
                    except Exception:
                        pass
                    created_rows.append(row)
                else:
                    created_rows.append(exists)

            nayan = User.query.filter_by(email='nayan@nayan.com').first()
            sam = User.query.filter_by(email='sam@sam.com').first()
            test2 = User.query.filter_by(email='test2@test.com').first()
            for it in created_rows:
                choices = ['selected','rejected','pending']
                # Nayan
                if nayan and not Application.query.filter_by(user_id=nayan.id, internship_id=it.id).first():
                    db.session.add(Application(
                        user_id=nayan.id,
                        internship_id=it.id,
                        applied_at=it.created_at + datetime.timedelta(days=random.randint(3,10)),
                        status=random.choice(choices)
                    ))
                # Sam
                if sam and not Application.query.filter_by(user_id=sam.id, internship_id=it.id).first():
                    db.session.add(Application(
                        user_id=sam.id,
                        internship_id=it.id,
                        applied_at=it.created_at + datetime.timedelta(days=random.randint(8,18)),
                        status=random.choice(choices)
                    ))
                db.session.commit()
                # Ensure at least one selected
                selected_count = Application.query.filter_by(internship_id=it.id, status='selected').count()
                if selected_count == 0 and nayan:
                    a = Application.query.filter_by(user_id=nayan.id, internship_id=it.id).first()
                    if a:
                        a.status = 'selected'
                        db.session.commit()
                        selected_count = 1
                # Optionally close by filling with test2
                if test2 and selected_count < (it.openings or 0):
                    to_add = (it.openings or 0) - selected_count
                    for _ in range(to_add):
                        ex = Application.query.filter_by(user_id=test2.id, internship_id=it.id).first()
                        if ex:
                            ex.status = 'selected'
                        else:
                            db.session.add(Application(
                                user_id=test2.id,
                                internship_id=it.id,
                                applied_at=it.created_at + datetime.timedelta(days=random.randint(5,20)),
                                status='selected'
                            ))
                    db.session.commit()
        except Exception as e:
            db.session.rollback()
            print(f"[Seed] seed_past_internships_and_applications error: {e}")

def reset_sql_and_csv():
    """Clear Applications, Notifications, Internships, Companies and reset CSV files; prune superadmins."""
    with app.app_context():
        try:
            # Clear SQL tables (order matters due to FKs)
            Notification.query.delete()
            Application.query.delete()
            Internship.query.delete()
            Company.query.delete()
            # Remove any superadmins except root, anna, ameya
            whitelist = {'root@admin.com', 'anna@anna.com', 'ameya@ameya.com'}
            others = User.query.filter(User.is_superadmin == True, ~User.email.in_(list(whitelist))).all()
            for u in others:
                db.session.delete(u)
            # Reset notifications_unread for all remaining users
            for u in User.query.all():
                u.notifications_unread = 0
            db.session.commit()

            # Reset CSV files to headers only
            ensure_csv_headers()
            with open(INTERNSHIPS_CSV, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(["id", "company", "title", "skills", "location", "duration", "openings", "created_at"])
            with open(APPLICATIONS_CSV, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(["id", "user_id", "internship_id", "applied_at", "status"])

            print('[Reset] SQL and CSV cleared.')
        except Exception as e:
            db.session.rollback()
            print(f"[Reset] Error while clearing SQL/CSV: {e}")

def ensure_fixed_superadmins_and_companies():
    """Ensure root, Anna, and Ameya superadmins exist and are linked to their companies."""
    with app.app_context():
        import hashlib
        # Root
        root = User.query.filter_by(email='root@admin.com').first()
        if not root:
            root = User(name='Root Admin', email='root@admin.com', password=hashlib.sha256('rootadmin'.encode('utf-8')).hexdigest(), is_admin=True, is_superadmin=True)
            db.session.add(root)
            db.session.flush()
        # Anna
        anna = User.query.filter_by(email='anna@anna.com').first()
        if not anna:
            anna = User(name='Anna Admin', email='anna@anna.com', password=hashlib.sha256('anna'.encode('utf-8')).hexdigest(), is_admin=True, is_superadmin=True)
            db.session.add(anna)
            db.session.flush()
        # Ameya
        ameya = User.query.filter_by(email='ameya@ameya.com').first()
        if not ameya:
            ameya = User(name='Ameya Admin', email='ameya@ameya.com', password=hashlib.sha256('ameya'.encode('utf-8')).hexdigest(), is_admin=True, is_superadmin=True)
            db.session.add(ameya)
            db.session.flush()

        # Companies
        demo = Company.query.filter_by(name='Demo Corp').first()
        if not demo:
            demo = Company(name='Demo Corp', superadmin_id=root.id)
            db.session.add(demo)
            db.session.flush()
        anna_c = Company.query.filter_by(name='Anna Corp').first()
        if not anna_c:
            anna_c = Company(name='Anna Corp', superadmin_id=anna.id)
            db.session.add(anna_c)
            db.session.flush()
        ameya_c = Company.query.filter_by(name='Ameya Corp').first()
        if not ameya_c:
            ameya_c = Company(name='Ameya Corp', superadmin_id=ameya.id)
            db.session.add(ameya_c)
            db.session.flush()

        # Link users to companies
        if not root.company_id:
            root.company_id = demo.id
        if not anna.company_id:
            anna.company_id = anna_c.id
        if not ameya.company_id:
            ameya.company_id = ameya_c.id

        db.session.commit()

@app.route('/admin/reset_data', methods=['POST'])
@admin_login_required
def admin_reset_data():
    """Superadmin-only: Clear SQL + CSV and seed default dataset."""
    aid = session.get('current_admin_id')
    user = db.session.get(User, aid) if aid else None
    if not user or not user.is_superadmin:
        flash('Only a superadmin can reset data.', 'error')
        return redirect(url_for('admin_dashboard'))
    reset_sql_and_csv()
    ensure_fixed_superadmins_and_companies()
    seed_default_company_and_internships()
    seed_anna_ameya_single_internships()
    ensure_default_students()
    flash('Database and CSV reset. Seeded Demo Corp + fixed superadmins.', 'success')
    return redirect(url_for('home'))

# Try to add closed_at column if missing (SQLite)
with app.app_context():
    try:
        from sqlalchemy import inspect
        insp = inspect(db.engine)
        cols = [c['name'] for c in insp.get_columns('internship')]
        if 'closed_at' not in cols:
            with db.engine.connect() as con:
                con.execute(db.text('ALTER TABLE internship ADD COLUMN closed_at TIMESTAMP'))
    except Exception as _e:
        pass

# Call at startup
with app.app_context():
    try:
        ensure_fixed_superadmins_and_companies()
        ensure_default_students()
        seed_default_company_and_internships()
        # Ensure Anna/Ameya each have a default internship so their skills appear immediately
        seed_anna_ameya_single_internships()
        # Historical enrichment for analytics
        adjust_default_student_dates()
        seed_past_internships_and_applications()
    except Exception as e:
        print(f"[Startup] seeding/ensure error: {e}")

@app.route('/company/internships')
def company_internships_page():
    if 'current_admin_id' not in session:
        return redirect('/company/register')
    admin_id = session['current_admin_id']
    admin = db.session.get(User, admin_id)
    # Resolve company
    company = None
    if admin and admin.company_id:
        company = db.session.get(Company, admin.company_id)
    elif admin:
        company = Company.query.filter((Company.superadmin_id==admin.id)|(Company.name.ilike(f"%{admin.name.split()[0]}%"))).first()
    if not company:
        flash('No company found for this admin.', 'danger')
        return redirect('/company/register')
    internships = Internship.query.filter_by(company=company.name).all()
    # Dynamic skills: union of predefined + skills present in all internships
    try:
        all_rows = Internship.query.all()
        db_skills = set()
        for r in all_rows:
            try:
                for s in (json.loads(r.skills) if r.skills else []):
                    if s:
                        db_skills.add(s)
            except Exception:
                pass
        dynamic_skills = sorted(set(PREDEFINED_SKILLS) | {s for s in db_skills})
    except Exception:
        dynamic_skills = PREDEFINED_SKILLS
    return render_template('company/company_internships.html', company=company, internships=internships, predefined_skills=dynamic_skills)

@app.route('/company/internships/create', methods=['POST'])
@admin_login_required
def company_internship_create():
    admin_id = session.get('current_admin_id')
    user = db.session.get(User, admin_id) if admin_id else None
    # Resolve company
    company = None
    if user and user.company_id:
        company = db.session.get(Company, user.company_id)
    elif user:
        company = Company.query.filter((Company.superadmin_id==user.id)|(Company.name.ilike(f"%{user.name.split()[0]}%"))).first()
    if not company:
        flash('No company found for this admin.', 'danger')
        return redirect('/company/register')
    # Read form
    title = (request.form.get('title') or '').strip()
    # Gather skills from multi-select dropdown
    checkbox_skills = request.form.getlist('skills')
    location = (request.form.get('location') or '').strip()
    duration = (request.form.get('duration') or '').strip()
    try:
        openings = int(request.form.get('openings') or 1)
    except Exception:
        openings = 1
    if not title:
        flash('Title is required.', 'danger')
        return redirect(url_for('company_internships_page'))
    # Normalize skills
    skills_list = [s for s in checkbox_skills if s]
    # Create in DB
    new_it = Internship(
        company=company.name,
        title=title,
        skills=json.dumps(skills_list),
        location=location,
        duration=duration,
        openings=openings,
        created_at=datetime.datetime.now(datetime.timezone.utc)
    )
    db.session.add(new_it)
    db.session.commit()
    # Append to CSV for consistency
    try:
        append_internship_to_csv(new_it)
    except Exception as e:
        print(f"append_internship_to_csv failed: {e}")
    flash('Internship created successfully.', 'success')
    return redirect(url_for('company_internships_page'))

@app.route('/company/internships/<int:internship_id>', methods=['GET', 'POST'])
@admin_login_required
def company_internship_detail(internship_id):
    admin_id = session.get('current_admin_id')
    user = db.session.get(User, admin_id) if admin_id else None
    # Resolve company
    company = None
    if user and user.company_id:
        company = db.session.get(Company, user.company_id)
    elif user:
        company = Company.query.filter((Company.superadmin_id==user.id)|(Company.name.ilike(f"%{user.name.split()[0]}%"))).first()
    if not company:
        flash('No company found for this admin.', 'danger')
        return redirect('/company/register')
    internship = db.session.get(Internship, internship_id)
    if not internship or internship.company != company.name:
        abort(404)
    # Handle actions
    if request.method == 'POST':
        action = request.form.get('action')
        app_id = request.form.get('app_id')
        application = db.session.get(Application, int(app_id)) if app_id else None
        if not application or application.internship_id != internship.id:
            flash('Invalid application.', 'danger')
            return redirect(url_for('company_internship_detail', internship_id=internship.id))
        if action == 'accept':
            # enforce cap: if already filled, block and auto-reject remaining pending
            current_selected = Application.query.filter_by(internship_id=internship.id, status='selected').count()
            if current_selected >= (internship.openings or 0):
                Application.query.filter_by(internship_id=internship.id, status='pending').update({Application.status: 'rejected'})
                db.session.commit()
                flash('Openings already filled. Remaining pending applications auto-rejected.', 'warning')
                return redirect(url_for('company_internship_detail', internship_id=internship.id))
            application.status = 'selected'
            # Notify the student about acceptance
            try:
                send_notification_to_student_db(
                    application.user_id,
                    f"Congratulations! Your application for '{internship.title}' at {internship.company} has been ACCEPTED."
                )
            except Exception:
                pass
            db.session.commit()
            # Enforce openings cap and auto-reject remaining pending when cap reached
            selected_count = Application.query.filter_by(internship_id=internship.id, status='selected').count()
            if selected_count >= (internship.openings or 0):
                if not internship.closed_at:
                    internship.closed_at = datetime.datetime.now(datetime.timezone.utc)
                Application.query.filter_by(internship_id=internship.id, status='pending').update({Application.status: 'rejected'})
                db.session.commit()
            flash('Application accepted.', 'success')
        elif action == 'reject':
            application.status = 'rejected'
            # Notify the student about rejection
            try:
                send_notification_to_student_db(
                    application.user_id,
                    f"We appreciate your interest. Your application for '{internship.title}' at {internship.company} was REJECTED."
                )
            except Exception:
                pass
            db.session.commit()
            flash('Application rejected.', 'success')
        return redirect(url_for('company_internship_detail', internship_id=internship.id))
    # Build pending/received apps
    apps = Application.query.filter_by(internship_id=internship.id).order_by(Application.applied_at.desc()).all()
    app_rows = []
    for a in apps:
        stu = db.session.get(User, a.user_id)
        app_rows.append({
            'id': a.id,
            'student_name': stu.name if stu else 'Unknown',
            'email': stu.email if stu else '',
            'applied_at': a.applied_at,
            'status': a.status
        })
    selected_count = sum(1 for x in apps if x.status == 'selected')
    return render_template('company/company_internship_detail.html', company=company, internship=internship, applications=app_rows, selected_count=selected_count)

# --- Entry point (moved to end to ensure all routes are registered) ---
if __name__ == "__main__":
    print("=== Flask Endpoint Map ===")
    for rule in app.url_map.iter_rules():
        print(f"{rule.endpoint}: {rule}")
    print("==========================")
    init_db()
    app.run(debug=True)