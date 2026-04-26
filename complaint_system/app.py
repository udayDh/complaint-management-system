from flask import Flask, render_template, request, redirect, session, url_for, flash, send_file, g, Response
from fpdf import FPDF
import sqlite3
import datetime
import io
import random
import csv
from functools import wraps  # ✅ add this import at top (with other imports)

def admin_required(view_func):
    @wraps(view_func)
    def wrapper(*args, **kwargs):
        if not session.get("is_admin"):
            flash("Please login as admin first!", "warning")
            return redirect(url_for("admin_login"))
        return view_func(*args, **kwargs)
    return wrapper

app = Flask(__name__)
app.secret_key = "secret123"


# =================================================
# DB (single clean handler)
# =================================================
DB_PATH = "database.db"

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON;")
    return g.db

@app.teardown_appcontext
def close_db(exception):
    db = g.pop("db", None)
    if db is not None:
        db.close()

def get_db_connection():
    conn = sqlite3.connect("database.db")
    conn.row_factory = sqlite3.Row
    return conn


# =================================================
# CAPTCHA (Alphanumeric - CAPITAL ONLY)
# =================================================
import string

def generate_captcha():
    characters = string.ascii_uppercase + string.digits
    captcha = ''.join(random.choices(characters, k=6))  # 6 character captcha
    session["captcha_text"] = captcha
    return captcha

def validate_captcha(user_input: str) -> bool:
    correct = session.get("captcha_text")

    if not correct:
        return False

    # ❗ Strict check: must match EXACTLY (case-sensitive)
    return user_input.strip() == correct.strip()

@app.route("/refresh_captcha")
def refresh_captcha():
    generate_captcha()
    # You can redirect back to where you want; simplest: go back
    return redirect(request.referrer or url_for("home"))


# =================================================
# VISITOR / HOME
# (ONLY ONE '/' route - no duplicates)
# =================================================
@app.route("/")
def home():
    if session.get("user_id"):
        return redirect(url_for("dashboard"))
    if session.get("is_admin"):
        return redirect(url_for("admin_dashboard"))
    return render_template("visitor.html")

# =================================================
# USER PROFILE
# =================================================
@app.route("/profile", methods=["GET", "POST"])
def profile():
    if "user_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cur = db.cursor()

    # GET USER DATA
    cur.execute("SELECT username, email, phone FROM users WHERE id=?", (session["user_id"],))
    user = cur.fetchone()

    if request.method == "POST":
        username = request.form.get("username")
        phone = request.form.get("phone")
        password = request.form.get("password")

        # UPDATE BASIC INFO
        cur.execute("""
            UPDATE users SET username=?, phone=? WHERE id=?
        """, (username, phone, session["user_id"]))

        # UPDATE PASSWORD (only if entered)
        if password:
            cur.execute("""
                UPDATE users SET password=? WHERE id=?
            """, (password, session["user_id"]))

        db.commit()
        flash("✅ Profile updated successfully!", "success")
        return redirect(url_for("profile"))

    return render_template("profile.html", user=user)


# =================================================
# REGISTER
# =================================================
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        captcha = generate_captcha()   # ✅ generate and send to HTML
        return render_template("register.html", captcha=captcha)

    # GET FORM DATA
    username = request.form.get("username", "").strip()
    email = request.form.get("email", "").strip()
    phone = request.form.get("phone", "").strip()
    password = request.form.get("password", "").strip()
    captcha_input = request.form.get("captcha", "").strip()

    # ✅ CAPTCHA VALIDATION
    if not validate_captcha(captcha_input):
        flash("❌ Invalid captcha. Please try again.", "danger")
        captcha = generate_captcha()
        return render_template("register.html", captcha=captcha)

    try:
        db = get_db()
        db.execute("""
            INSERT INTO users (username, email, phone, password)
            VALUES (?, ?, ?, ?)
        """, (username, email, phone, password))
        db.commit()

        flash("🎉 Registration successful! Please login.", "success")
        return redirect(url_for("login"))

    except sqlite3.IntegrityError:
        flash("⚠ Username or Email already exists!", "warning")

    # ✅ regenerate captcha if error
    captcha = generate_captcha()
    return render_template("register.html", captcha=captcha)
# =================================================
# LOGIN
# =================================================
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        captcha = generate_captcha()   # ✅ FIX
        return render_template("login.html", captcha=captcha)  # ✅ FIX

    username = request.form.get("username", "").strip()
    password = request.form.get("password", "").strip()
    captcha_input = request.form.get("captcha", "").strip()

    # ✅ CAPTCHA VALIDATION
    if not validate_captcha(captcha_input):
        flash("❌ Invalid CAPTCHA. Use CAPITAL letters.", "danger")
        captcha = generate_captcha()   # ✅ FIX
        return render_template("login.html", captcha=captcha)  # ✅ FIX

    db = get_db()
    user = db.execute(
        "SELECT * FROM users WHERE username=? AND password=?",
        (username, password)
    ).fetchone()

    if user:
        is_blocked = user["is_blocked"] if "is_blocked" in user.keys() else 0
        if int(is_blocked) == 1:
            flash("🚫 Your account has been blocked by Admin.", "danger")
            captcha = generate_captcha()   # ✅ FIX
            return render_template("login.html", captcha=captcha)  # ✅ FIX

        session.clear()
        session["user_id"] = user["id"]
        session["username"] = user["username"]
        flash(f"✅ Welcome back, {user['username']}!", "success")
        return redirect(url_for("dashboard"))

    flash("❌ Invalid username or password!", "danger")
    captcha = generate_captcha()   # ✅ FIX
    return render_template("login.html", captcha=captcha)  # ✅ FIX

# =================================================
# DASHBOARD
# =================================================
@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cur = db.cursor()

    # GET USER DETAILS
    cur.execute("SELECT username, email FROM users WHERE id=?", (session["user_id"],))
    user = cur.fetchone()

    # stats
    cur.execute("SELECT COUNT(*) FROM complaints") 
    total_complaints = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM complaints WHERE user_id=?", (session["user_id"],))
    my_complaints = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM complaints WHERE status='Pending' AND user_id=?", (session["user_id"],))
    pending_complaints = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM complaints WHERE status='Resolved' AND user_id=?", (session["user_id"],))
    resolved_complaints = cur.fetchone()[0]

    # pagination
    page = request.args.get("page", 1, type=int)
    per_page = 10
    offset = (page - 1) * per_page

    cur.execute("SELECT COUNT(*) FROM complaints WHERE user_id=?", (session["user_id"],))
    total_rows = cur.fetchone()[0]

    total_pages = (total_rows + per_page - 1) // per_page

    # complaints list with limit 10
    cur.execute("""
        SELECT id, complaint_no, title, description, department, status, created_at
        FROM complaints
        WHERE user_id=?
        ORDER BY id DESC
        LIMIT ? OFFSET ?
    """, (session["user_id"], per_page, offset))

    complaints = cur.fetchall()

    return render_template(
        "dashboard.html",
        user=user,
        total_complaints=total_complaints,
        my_complaints=my_complaints,
        pending_complaints=pending_complaints,
        resolved_complaints=resolved_complaints,
        complaints=complaints,
        page=page,
        total_pages=total_pages
    )

# =================================================
# LOGOUT
# =================================================
@app.route("/logout")
def logout():
    session.clear()
    flash("👋 Logged out successfully!", "success")
    return redirect(url_for("home"))

# =================================================
# REGISTER COMPLAINT (CAPTCHA ADDED)
# =================================================
@app.route("/register_complaint", methods=["GET", "POST"])
def register_complaint():
    if "user_id" not in session:
        flash("⚠ Please login first.", "warning")
        return redirect(url_for("login"))

    db = get_db()

    # ✅ Get departments added by admin
    departments = db.execute(
        "SELECT name FROM departments ORDER BY name"
    ).fetchall()

    # ✅ GET REQUEST
    if request.method == "GET":
        captcha = generate_captcha()
        return render_template(
            "register_complaint.html",
            captcha=captcha,
            departments=departments
        )

    # ✅ POST REQUEST
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    department = request.form.get("department", "").strip()
    captcha_input = request.form.get("captcha", "").strip()

    if not title or not description or not department:
        flash("⚠ Please fill all fields.", "warning")
        captcha = generate_captcha()
        return render_template(
            "register_complaint.html",
            captcha=captcha,
            departments=departments
        )

    if not validate_captcha(captcha_input):
        flash("❌ Invalid CAPTCHA! Use CAPITAL letters only.", "danger")
        captcha = generate_captcha()
        return render_template(
            "register_complaint.html",
            captcha=captcha,
            departments=departments
        )

    cur = db.cursor()

    try:
        cur.execute("""
            INSERT INTO complaints (user_id, title, description, department, status)
            VALUES (?, ?, ?, ?, 'Pending')
        """, (session["user_id"], title, description, department))

        new_id = cur.lastrowid
        complaint_no = f"CMP{new_id:05d}"

        cur.execute("UPDATE complaints SET complaint_no=? WHERE id=?", (complaint_no, new_id))
        db.commit()

    except Exception as e:
        db.rollback()
        flash(f"❌ Database Error: {e}", "danger")
        captcha = generate_captcha()
        return render_template(
            "register_complaint.html",
            captcha=captcha,
            departments=departments
        )

    flash(f"✅ Complaint registered successfully! Complaint No: {complaint_no}", "success")
    return redirect(url_for("dashboard"))
# =================================================
# TRACK COMPLAINT
# =================================================
@app.route("/track_complaint", methods=["GET", "POST"])
def track_complaint():
    if "user_id" not in session:
        flash("Please login first", "warning")
        return redirect(url_for("login"))

    db = get_db()
    cur = db.cursor()

    cur.execute("""
        SELECT id, complaint_no, title, department, status, created_at
        FROM complaints
        WHERE user_id=?
        ORDER BY id DESC
        LIMIT 8
    """, (session["user_id"],))
    recent = cur.fetchall()

    # PRG pattern
    if request.method == "POST":
        complaint_no = request.form.get("complaint_no", "").strip().upper()
        if not complaint_no:
            flash("Please enter a Complaint Number!", "warning")
            return redirect(url_for("track_complaint"))
        return redirect(url_for("track_complaint", complaint_no=complaint_no))

    complaint_no = request.args.get("complaint_no", "").strip().upper()
    found = None
    if complaint_no:
        cur.execute("""
            SELECT *
            FROM complaints
            WHERE complaint_no=? AND user_id=?
        """, (complaint_no, session["user_id"]))
        found = cur.fetchone()
        if not found:
            flash("Complaint not found for this Complaint Number!", "danger")

    return render_template("track_complaint.html", found=found, recent=recent, complaint_no=complaint_no)


# =================================================
# VIEW COMPLAINT
# =================================================
@app.route("/view_complaint/<int:complaint_id>")
def view_complaint(complaint_id):
    if "user_id" not in session:
        flash("Please login first", "warning")
        return redirect(url_for("login"))

    db = get_db()
    complaint = db.execute(
        "SELECT * FROM complaints WHERE id=? AND user_id=?",
        (complaint_id, session["user_id"])
    ).fetchone()

    if not complaint:
        flash("Complaint not found!", "danger")
        return redirect(url_for("dashboard"))

    return render_template("view_complaint.html", complaint=complaint)


@app.route('/edit_complaint/<int:complaint_id>', methods=['GET', 'POST'])
def edit_complaint(complaint_id):
    if 'user_id' not in session:
        flash("Please login first", "warning")
        return redirect(url_for('login'))

    conn = get_db_connection()

    # Fetch complaint (only for logged-in user)
    complaint = conn.execute("""
        SELECT id, complaint_no, title, description, department, status
        FROM complaints
        WHERE id = ? AND user_id = ?
    """, (complaint_id, session['user_id'])).fetchone()

    if not complaint:
        conn.close()
        flash("Complaint not found!", "danger")
        return redirect(url_for('track_complaint'))

    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        department = request.form.get('department', '').strip()
        description = request.form.get('description', '').strip()

        if not title or not description:
            conn.close()
            flash("Title and Description are required!", "warning")
            return redirect(url_for('edit_complaint', complaint_id=complaint_id))

        conn.execute("""
            UPDATE complaints
            SET title = ?, department = ?, description = ?
            WHERE id = ? AND user_id = ?
        """, (title, department, description, complaint_id, session['user_id']))

        conn.commit()
        conn.close()

        flash("✅ Complaint updated successfully!", "success")
        return redirect(url_for('track_complaint'))

    conn.close()
    return render_template("edit_complaint.html", complaint=complaint)

@app.route("/delete_complaint/<int:complaint_id>", methods=["POST"])
def delete_complaint(complaint_id):
    if "user_id" not in session:
        flash("Please login first", "warning")
        return redirect(url_for("login"))

    conn = get_db_connection()

    # Delete only if complaint belongs to this user
    conn.execute(
        "DELETE FROM complaints WHERE id = ? AND user_id = ?",
        (complaint_id, session["user_id"])
    )
    conn.commit()
    conn.close()

    flash("🗑️ Complaint deleted successfully!", "success")
    return redirect(url_for("track_complaint"))

# =================================================
# REPORT + PDF
# =================================================
@app.route("/report", methods=["GET"])
def report():
    if "user_id" not in session:
        flash("Please login first", "warning")
        return redirect(url_for("login"))

    user_id = session["user_id"]

    # Read filters
    complaint_no = request.args.get("complaint_no", "").strip().upper()
    from_date = request.args.get("from_date", "").strip()
    to_date = request.args.get("to_date", "").strip()
    status = request.args.get("status", "").strip()

    searched = False
    found = None
    not_found_msg = None

    db = get_db()
    cur = db.cursor()

    # Build WHERE conditions (IMPORTANT: Always filter by logged-in user)
    where = ["user_id = ?"]
    params = [user_id]

    # Date filters (uses DATE(created_at) so it works with timestamp strings)
    if from_date:
        where.append("DATE(created_at) >= DATE(?)")
        params.append(from_date)
    if to_date:
        where.append("DATE(created_at) <= DATE(?)")
        params.append(to_date)

    if status:
        where.append("status = ?")
        params.append(status)

    # Search by Complaint No (exact match)
    if complaint_no:
        searched = True
        where_for_table = where + ["UPPER(complaint_no) = ?"]
        params_for_table = params + [complaint_no]

        # Find complaint details (only logged-in user)
        cur.execute(
            f"SELECT * FROM complaints WHERE user_id=? AND UPPER(complaint_no)=?",
            (user_id, complaint_no),
        )
        row = cur.fetchone()
        if row:
            found = dict(row)  # ✅ Convert Row -> dict so template can use .get() safely
        else:
            not_found_msg = "Complaint not found for this number (or it is not your complaint)."

        # Table list becomes filtered by complaint_no too
        cur.execute(
            f"""
            SELECT id, complaint_no, title, department, status, created_at
            FROM complaints
            WHERE {" AND ".join(where_for_table)}
            ORDER BY id DESC
            """,
            params_for_table,
        )
        rows = cur.fetchall()

    else:
        # No complaint search: show ALL complaints for that user (with filters)
        cur.execute(
            f"""
            SELECT id, complaint_no, title, department, status, created_at
            FROM complaints
            WHERE {" AND ".join(where)}
            ORDER BY id DESC
            """,
            params,
        )
        rows = cur.fetchall()

    complaints = [dict(r) for r in rows]

    # Summary counts (based on table results currently shown)
    total_count = len(complaints)
    pending_count = sum(1 for c in complaints if (c.get("status", "").lower() == "pending"))
    resolved_count = sum(1 for c in complaints if (c.get("status", "").lower() == "resolved"))

    # ✅ Download URL that keeps current filters/search
    download_url = url_for(
        "download_report",
        complaint_no=complaint_no,
        from_date=from_date,
        to_date=to_date,
        status=status
    )

    db.close()

    return render_template(
        "report.html",
        complaints=complaints,
        total_count=total_count,
        pending_count=pending_count,
        resolved_count=resolved_count,
        complaint_no=complaint_no,
        from_date=from_date,
        to_date=to_date,
        status=status,
        searched=searched,
        found=found,
        not_found_msg=not_found_msg,
        download_url=download_url
    )
    
@app.route("/download_report")
def download_report():
    """
    Download PDF for ONLY logged-in user, with same filters as report page.
    Keeps your logic separate from UI.
    """
    if "user_id" not in session:
        flash("Please login first", "warning")
        return redirect(url_for("login"))

    user_id = session["user_id"]

    complaint_no = request.args.get("complaint_no", "").strip().upper()
    from_date = request.args.get("from_date", "").strip()
    to_date = request.args.get("to_date", "").strip()
    status = request.args.get("status", "").strip()

    db = get_db()
    cur = db.cursor()

    # ✅ Get user details
    cur.execute("SELECT username, email, phone FROM users WHERE id=?", (user_id,))
    user = cur.fetchone()

    where = ["user_id = ?"]
    params = [user_id]

    if from_date:
        where.append("DATE(created_at) >= DATE(?)")
        params.append(from_date)
    if to_date:
        where.append("DATE(created_at) <= DATE(?)")
        params.append(to_date)
    if status:
        where.append("status = ?")
        params.append(status)
    if complaint_no:
        where.append("UPPER(complaint_no) = ?")
        params.append(complaint_no)

    cur.execute(
        f"""
        SELECT complaint_no, title, description, department, status, created_at
        FROM complaints
        WHERE {" AND ".join(where)}
        ORDER BY id DESC
        """,
        params,
    )

    rows = cur.fetchall()
    db.close()

    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()

    pdf.set_font("Arial", "B", 14)
    pdf.cell(0, 10, "Complaints Report", ln=True)

    pdf.ln(2)

    # ✅ User Information
    pdf.set_font("Arial", "B", 12)
    pdf.cell(0, 8, "User Information", ln=True)

    pdf.set_font("Arial", "", 11)
    pdf.cell(0, 7, f"User ID: {user_id}", ln=True)

    if user:
        user = dict(user)
        pdf.cell(0, 7, f"Username: {user.get('username', '')}", ln=True)
        pdf.cell(0, 7, f"Email: {user.get('email', '')}", ln=True)
        pdf.cell(0, 7, f"Phone: {user.get('phone', '')}", ln=True)

    if from_date or to_date or status or complaint_no:
        pdf.ln(2)
        pdf.set_font("Arial", "B", 11)
        pdf.cell(0, 8, "Filters:", ln=True)

        pdf.set_font("Arial", "", 11)
        pdf.cell(0, 6, f"Complaint No: {complaint_no or 'All'}", ln=True)
        pdf.cell(0, 6, f"From: {from_date or 'Any'}  To: {to_date or 'Any'}", ln=True)
        pdf.cell(0, 6, f"Status: {status or 'All'}", ln=True)

    pdf.ln(6)

    # ✅ Complaint Table
    pdf.set_font("Arial", "B", 9)
    pdf.cell(30, 8, "Complaint", 1)
    pdf.cell(45, 8, "Title", 1)
    pdf.cell(45, 8, "Description", 1)
    pdf.cell(30, 8, "Dept", 1)
    pdf.cell(25, 8, "Status", 1)
    pdf.cell(20, 8, "Date", 1)
    pdf.ln()

    pdf.set_font("Arial", "", 8)

    for r in rows:
        r = dict(r)

        pdf.cell(30, 8, str(r.get("complaint_no", ""))[:12], 1)
        pdf.cell(45, 8, str(r.get("title", ""))[:22], 1)
        pdf.cell(45, 8, str(r.get("description", ""))[:24], 1)
        pdf.cell(30, 8, str(r.get("department", ""))[:12], 1)
        pdf.cell(25, 8, str(r.get("status", ""))[:10], 1)
        pdf.cell(20, 8, str(r.get("created_at", ""))[:10], 1)
        pdf.ln()

    out = pdf.output(dest="S").encode("latin-1")

    username = ""
    if user:
        user = dict(user)
        username = user.get("username", "user")

    return send_file(
        io.BytesIO(out),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"{username}_complaints_report.pdf",
)


@app.route("/download_complaint/<int:complaint_id>")
def download_complaint(complaint_id):
    # generate PDF for ONLY this logged-in user complaint
    pass
    
# =================================================
# VIEW CONTACT MESSAGES 
#  =================================================
@app.route('/view_messages')
def view_messages():
    # Allow both user and admin (but must be logged in)
    if 'user_id' not in session and not session.get('is_admin'):
        flash("Please login first!", "warning")
        return redirect(url_for('login'))

    conn = get_db_connection()

    messages = conn.execute("""
        SELECT id, name, email, subject, message, created_at
        FROM contact_messages
        ORDER BY created_at DESC
    """).fetchall()

    conn.close()

    return render_template("view_messages.html", messages=messages)

# =================================================
# CONTACT + ABOUT
# =================================================
@app.route("/contact_us", methods=["GET", "POST"])
def contact_us():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        subject = request.form.get("subject", "").strip()
        message = request.form.get("message", "").strip()

        db = get_db()
        db.execute("""
            INSERT INTO contact_messages (name, email, subject, message)
            VALUES (?, ?, ?, ?)
        """, (name, email, subject, message))
        db.commit()

        flash("Message sent successfully!", "success")
        return redirect(url_for("contact_us"))

    return render_template("contact_us.html")


@app.route("/about")
def about_us():
    return render_template("about.html")


# =================================================
# ADMIN LOGIN (no email/sms)
# =================================================
@app.route("/admin_login", methods=["GET", "POST"])
def admin_login():
    if session.get("is_admin"):
        return redirect(url_for("admin_dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()

        ADMIN_USERNAME = "admin"
        ADMIN_PASSWORD = "admin123"

        if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
            session.clear()
            session["is_admin"] = True
            session["admin_username"] = username
            flash("Admin login successful!", "success")
            return redirect(url_for("admin_dashboard"))

        flash("Invalid admin username or password!", "danger")
        return redirect(url_for("admin_login"))

    return render_template("admin_login.html")


@app.route("/admin_dashboard")
def admin_dashboard():
    if not session.get("is_admin"):
        flash("Please login as admin first!", "warning")
        return redirect(url_for("admin_login"))

    department = request.args.get("department", "").strip()
    status = request.args.get("status", "").strip()
    q = request.args.get("q", "").strip()

    # ✅ safe sort (same behavior as your logic)
    sort = request.args.get("sort", "latest").strip().lower()
    if sort not in ("latest", "oldest"):
        sort = "latest"

    # ✅ pagination (optional feature, won’t break anything)
    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 10, type=int)
    if per_page not in (10, 20, 50, 100):
        per_page = 10
    offset = (page - 1) * per_page

    db = get_db()
    cur = db.cursor()

    try:
        # ======================
        # STATS (same queries)
        # ======================
        cur.execute("SELECT COUNT(*) FROM complaints")
        total_complaints = cur.fetchone()[0]

        cur.execute("SELECT COUNT(*) FROM complaints WHERE status='Pending'")
        pending = cur.fetchone()[0]

        cur.execute("SELECT COUNT(*) FROM complaints WHERE status='Resolved'")
        resolved = cur.fetchone()[0]

        cur.execute("SELECT COUNT(*) FROM users")
        total_users = cur.fetchone()[0]

        # ======================
        # DEPARTMENT DROPDOWN
        # ======================
        cur.execute("""
            SELECT DISTINCT department
            FROM complaints
            WHERE department IS NOT NULL AND TRIM(department) != ''
            ORDER BY department
        """)
        departments = [row[0] for row in cur.fetchall()]

        # ======================
        # FILTER LOGIC (same)
        # ======================
        where = []
        params = []

        if department:
            where.append("c.department = ?")
            params.append(department)

        if status:
            where.append("c.status = ?")
            params.append(status)

        if q:
            # ✅ improved search: title OR complaint id OR user id OR username/email
            where.append("""
                (c.title LIKE ? OR CAST(c.user_id AS TEXT) LIKE ? OR CAST(c.id AS TEXT) LIKE ?
                 OR u.username LIKE ? OR u.email LIKE ?)
            """)
            params.extend([f"%{q}%", f"%{q}%", f"%{q}%", f"%{q}%", f"%{q}%"])

        where_sql = (" WHERE " + " AND ".join(where)) if where else ""

        # ✅ same sort meaning
        order_sql = " ORDER BY c.created_at DESC" if sort == "latest" else " ORDER BY c.created_at ASC"

        # ======================
        # TOTAL rows for pagination
        # ======================
        cur.execute(f"""
            SELECT COUNT(*)
            FROM complaints c
            LEFT JOIN users u ON u.id = c.user_id
            {where_sql}
        """, params)
        total_rows = cur.fetchone()[0]
        total_pages = (total_rows + per_page - 1) // per_page

        # ======================
        # COMPLAINT LIST (same + username)
        # ======================
        cur.execute(f"""
            SELECT c.id, c.title, c.department, c.status, c.user_id, c.created_at,
                   u.username AS user_name
            FROM complaints c
            LEFT JOIN users u ON u.id = c.user_id
            {where_sql}
            {order_sql}
            LIMIT ? OFFSET ?
        """, params + [per_page, offset])

        complaints = cur.fetchall()

        return render_template(
            "admin_dashboard.html",
            total_complaints=total_complaints,
            pending=pending,
            resolved=resolved,
            total_users=total_users,
            complaints=complaints,
            departments=departments,
            selected_department=department,
            selected_status=status,
            q=q,
            sort=sort,

            # ✅ new values (won’t break old template if not used)
            page=page,
            per_page=per_page,
            total_pages=total_pages,
            total_rows=total_rows
        )

    finally:
        db.close()
        
@app.route("/admin_complaints")
@admin_required
def admin_complaints():
    department = request.args.get("department", "").strip()
    status = request.args.get("status", "").strip()
    q = request.args.get("q", "").strip()
    sort = request.args.get("sort", "latest").strip()

    db = get_db()
    cur = db.cursor()

    # departments dropdown
    cur.execute("""
        SELECT DISTINCT department
        FROM complaints
        WHERE department IS NOT NULL AND TRIM(department) != ''
        ORDER BY department
    """)
    departments = [row[0] for row in cur.fetchall()]

    where = []
    params = []

    if department:
        where.append("department = ?")
        params.append(department)

    if status:
        where.append("status = ?")
        params.append(status)

    if q:
        where.append("(title LIKE ? OR CAST(user_id AS TEXT) LIKE ? OR CAST(id AS TEXT) LIKE ?)")
        params.extend([f"%{q}%", f"%{q}%", f"%{q}%"])

    where_sql = (" WHERE " + " AND ".join(where)) if where else ""
    order_sql = " ORDER BY created_at DESC" if sort == "latest" else " ORDER BY created_at ASC"

    cur.execute(f"""
        SELECT id, title, department, status, user_id, created_at
        FROM complaints
        {where_sql}
        {order_sql}
    """, params)

    complaints = cur.fetchall()
    db.close()

    return render_template(
        "admin_complaints.html",
        complaints=complaints,
        departments=departments,
        selected_department=department,
        selected_status=status,
        q=q,
        sort=sort
    )


@app.route("/admin/complaints/<int:cid>/resolve", methods=["POST"])
@admin_required
def admin_resolve_complaint(cid):
    db = get_db()
    cur = db.cursor()
    cur.execute("UPDATE complaints SET status='Resolved' WHERE id=?", (cid,))
    db.commit()
    db.close()

    flash("Complaint marked as Resolved!", "success")
    return redirect(request.referrer or url_for("admin_complaints"))

@app.route("/admin/complaints/<int:cid>/delete", methods=["POST"])
@admin_required
def admin_delete_complaint(cid):
    db = get_db()
    cur = db.cursor()
    cur.execute("DELETE FROM complaints WHERE id=?", (cid,))
    db.commit()
    db.close()

    flash("Complaint deleted!", "danger")
    return redirect(request.referrer or url_for("admin_complaints"))


# ----------------------------
# Admin Users Page
# ----------------------------
@app.route("/admin_users")
@admin_required
def admin_users():
    q = request.args.get("q", "").strip()

    db = get_db()
    cur = db.cursor()

    if q:
        cur.execute("""
            SELECT id, username, email, phone, is_blocked
            FROM users
            WHERE username LIKE ? OR email LIKE ? OR phone LIKE ?
            ORDER BY id DESC
        """, (f"%{q}%", f"%{q}%", f"%{q}%"))
    else:
        cur.execute("""
            SELECT id, username, email, phone, is_blocked
            FROM users
            ORDER BY id DESC
        """)

    users = cur.fetchall()
    db.close()

    return render_template("admin_users.html", users=users, q=q)

@app.route("/admin/users/<int:uid>/toggle_block", methods=["POST"])
@admin_required
def admin_toggle_block(uid):
    db = get_db()
    cur = db.cursor()

    cur.execute("SELECT is_blocked FROM users WHERE id=?", (uid,))
    row = cur.fetchone()

    if not row:
        db.close()
        flash("User not found!", "danger")
        return redirect(url_for("admin_users"))

    new_val = 0 if int(row["is_blocked"]) == 1 else 1
    cur.execute("UPDATE users SET is_blocked=? WHERE id=?", (new_val, uid))

    db.commit()
    db.close()

    flash("User status updated!", "success")
    return redirect(request.referrer or url_for("admin_users"))

# ----------------------------
# Delete User
# ----------------------------
@app.route("/admin/users/<int:uid>/delete", methods=["POST"])
@admin_required
def admin_delete_user(uid):
    db = get_db()
    cur = db.cursor()

    # Prevent deleting admin users
    cur.execute("SELECT is_admin FROM users WHERE id=?", (uid,))
    row = cur.fetchone()

    if row:
        is_admin_val = row[0] if isinstance(row, (tuple, list)) else row["is_admin"]

        if int(is_admin_val) == 1:
            db.close()
            flash("You cannot delete an admin user!", "danger")
            return redirect(url_for("admin_users"))

    try:
        # Delete complaint history first
        cur.execute("""
            DELETE FROM complaint_history
            WHERE complaint_id IN (
                SELECT id FROM complaints WHERE user_id=?
            )
        """, (uid,))

        # Delete user complaints
        cur.execute("DELETE FROM complaints WHERE user_id=?", (uid,))

        # Delete user feedback
        cur.execute("DELETE FROM feedback WHERE user_id=?", (uid,))

        # Delete user
        cur.execute("DELETE FROM users WHERE id=?", (uid,))

        db.commit()
        flash("User and related data deleted successfully!", "danger")

    except Exception as e:
        db.rollback()
        flash(f"Error deleting user: {e}", "danger")

    finally:
        db.close()

    return redirect(request.referrer or url_for("admin_users"))

@app.route("/admin_departments")
@admin_required
def admin_departments():
    db = get_db()
    cur = db.cursor()
    cur.execute("SELECT id, name FROM departments ORDER BY name")
    departments = cur.fetchall()
    db.close()
    return render_template("admin_departments.html", departments=departments)

@app.route("/admin_departments/add", methods=["POST"])
@admin_required
def admin_departments_add():
    name = request.form.get("name", "").strip()
    if not name:
        flash("Department name is required!", "warning")
        return redirect(url_for("admin_departments"))

    db = get_db()
    cur = db.cursor()
    try:
        cur.execute("INSERT INTO departments(name) VALUES(?)", (name,))
        db.commit()
        flash("Department added!", "success")
    except:
        flash("Department already exists!", "danger")
    finally:
        db.close()

    return redirect(url_for("admin_departments"))

@app.route("/admin_departments/<int:did>/delete", methods=["POST"])
@admin_required
def admin_departments_delete(did):
    db = get_db()
    cur = db.cursor()
    cur.execute("DELETE FROM departments WHERE id=?", (did,))
    db.commit()
    db.close()
    flash("Department deleted!", "danger")
    return redirect(url_for("admin_departments"))

# =================================================
# ADMIN CONTACT MESSAGES    
# =================================================
    
@app.route("/admin_messages")
@admin_required
def admin_messages():
    db = get_db()
    cur = db.cursor()

    cur.execute("""
        SELECT id, name, email, subject, message, created_at
        FROM contact_messages
        ORDER BY id DESC
    """)
    messages = cur.fetchall()

    print("MESSAGES:", messages)  # 🔥 DEBUG

    db.close()

    return render_template("admin_messages.html", messages=messages)

@app.route("/admin/messages/<int:mid>/delete", methods=["POST"])
@admin_required
def admin_delete_message(mid):
    db = get_db()
    cur = db.cursor()
    cur.execute("DELETE FROM contact_messages WHERE id=?", (mid,))
    db.commit()
    db.close()

    flash("Message deleted!", "danger")
    return redirect(url_for("admin_messages"))



@app.route("/admin/solve/<int:complaint_id>")
def solve_complaint(complaint_id):
    if not session.get("is_admin"):
        return redirect(url_for("admin_login"))

    db = get_db()
    db.execute("UPDATE complaints SET status='Resolved' WHERE id=?", (complaint_id,))
    db.commit()

    flash("Complaint marked as Resolved!", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/delete/<int:cid>")
def admin_delete(cid):
    if not session.get("is_admin"):
        return redirect(url_for("admin_login"))

    db = get_db()
    db.execute("DELETE FROM complaints WHERE id=?", (cid,))
    db.commit()

    flash("Complaint deleted!", "success")
    return redirect(url_for("admin_dashboard"))

@app.route('/admin_complaint/<int:complaint_id>')
def admin_view_complaint(complaint_id):
    conn = get_db_connection()

    complaint = conn.execute("""
        SELECT c.*, u.username 
        FROM complaints c
        JOIN users u ON c.user_id = u.id
        WHERE c.id = ?
    """, (complaint_id,)).fetchone()

    conn.close()

    if not complaint:
        flash("Complaint not found!", "danger")
        return redirect(url_for('admin_complaints'))

    return render_template("admin_view_complaint.html", complaint=complaint)

@app.route("/admin_logout")
def admin_logout():
    session.clear()
    flash("Logged out successfully!", "success")
    return redirect(url_for("admin_login"))

# =================================================
# ADMIN FEEDBACK MANAGEMENT (NEW - NO LOGIC CHANGE)
# =================================================
@app.route("/admin_feedback")
@admin_required
def admin_feedback():
    db = get_db()
    cur = db.cursor()

    cur.execute("""
        SELECT id, user_id, name, message, rating, created_at
        FROM feedback
        ORDER BY id DESC
    """)
    feedbacks = cur.fetchall()
    db.close()

    return render_template("admin_feedback.html", feedbacks=feedbacks)


@app.route("/admin/feedback/<int:fid>/delete", methods=["POST"])
@admin_required
def admin_delete_feedback(fid):
    db = get_db()
    cur = db.cursor()

    cur.execute("DELETE FROM feedback WHERE id=?", (fid,))
    db.commit()
    db.close()

    flash("Feedback deleted!", "danger")
    return redirect(url_for("admin_feedback"))

# =================================================
# USER FEEDBACK (NEW - DOES NOT CHANGE OLD LOGIC)
# =================================================
@app.route("/feedback", methods=["GET", "POST"])
def feedback():
    if "user_id" not in session:
        flash("Please login first!", "warning")
        return redirect(url_for("login"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        message = request.form.get("message", "").strip()
        rating = request.form.get("rating", "").strip()

        if not name or not message or not rating:
            flash("All fields are required!", "warning")
            return redirect(url_for("feedback"))

        db = get_db()
        db.execute("""
            INSERT INTO feedback (user_id, name, message, rating)
            VALUES (?, ?, ?, ?)
        """, (session["user_id"], name, message, rating))
        db.commit()

        flash("✅ Feedback submitted successfully!", "success")
        return redirect(url_for("feedback"))

    return render_template("feedback.html")
# =================================================
# RUN
# =================================================
if __name__ == "__main__":
    app.run(debug=True)