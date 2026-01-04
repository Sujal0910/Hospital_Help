import os
import json
import sqlite3
import hashlib
from dotenv import load_dotenv  # Fixed: Import dotenv to load .env file
from flask import Flask, request, redirect, url_for, session, render_template, jsonify, flash
from openai import OpenAI

# 1. Load environment variables first
load_dotenv()

app = Flask(__name__)
app.secret_key = "a_very_secret_and_complex_key_for_hospital_app"
DATABASE_NAME = "hospital.db"

# 2. Setup OpenAI Client
client = OpenAI(
    api_key=os.getenv("OPENROUTER_API_KEY"),
    base_url="https://openrouter.ai/api/v1",
    default_headers={
        "HTTP-Referer": "http://localhost:5000",
        "X-Title": "AI Diagnostic Support System"
    }
)

# --- Database Functions ---

def get_db_connection():
    conn = sqlite3.connect(DATABASE_NAME)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    """Initializes the database with required tables."""
    conn = get_db_connection()
    cursor = conn.cursor()

    # Create Users Table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL
        );
    """)

    # Create Patients Table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS patients (
            id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            gender TEXT CHECK(gender IN ('Male','Female','Other')),
            age INTEGER,
            medical_history TEXT,                
            allergies TEXT,                      
            family_history TEXT,                 
            lifestyle TEXT,
            blood_group TEXT,
            blacklisted INTEGER NOT NULL DEFAULT 1,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
    """)
    
    # Create Visits Table (You referenced this in fetch_patient_history but didn't create it!)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS visits (
            visit_no INTEGER PRIMARY KEY,
            patient_name TEXT,
            visit_type TEXT,
            tests_done TEXT,
            diagnosis TEXT,
            prescription TEXT,
            medicines TEXT
        );
    """)

    conn.commit()
    conn.close()
    print("Database initialized successfully.")

def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()

def authenticate_user(username, password):
    conn = get_db_connection()
    user = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    conn.close()

    if user and user['password_hash'] == hash_password(password):
        return dict(user)
    return None

def fetch_doctor_dashboard_data(doctor_id):
    conn = get_db_connection()
    
    doctor = conn.execute(
        "SELECT name FROM users WHERE id = ?", 
        (doctor_id,)
    ).fetchone()

    patients = conn.execute(
        "SELECT id, name, age, gender, blood_group FROM patients WHERE user_id = ?",
        (doctor_id,)
    ).fetchall()
    
    conn.close()

    return {
        "doctor_name": doctor["name"] if doctor else "",
        "patients": [dict(p) for p in patients]
    }

def fetch_patient_history(patient_name):
    conn = get_db_connection()
    patient_info = {
        'name': patient_name,
        'doctor_name': 'Dr. Alice Smith',
        'department': 'Cardiology'
    }
    # Note: Ensure the 'visits' table exists if you want to use this
    try:
        visits = conn.execute("""
            SELECT visit_no, visit_type, tests_done, diagnosis, prescription, medicines
            FROM visits WHERE patient_name = ?
            ORDER BY visit_no DESC
        """, (patient_name,)).fetchall()
        patient_info['visits'] = [dict(v) for v in visits]
    except sqlite3.OperationalError:
        patient_info['visits'] = []
        
    conn.close()
    return patient_info

# --- Routes ---

@app.route("/", methods=["GET"])
def home():
    return render_template("home.html")

@app.route("/home.html")
def redirect_to_home():
    return redirect(url_for('home'))

@app.route("/register.html", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        new_username = request.form.get("username")
        new_password = request.form.get("password")
        new_name = request.form.get("name")

        if not new_username or not new_password or not new_name:
            return render_template("register.html", error="All fields are required.")

        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO users (name, username, password_hash)
                VALUES (?, ?, ?)
                """,
                (new_name, new_username, hash_password(new_password))
            )
            conn.commit()
            return redirect(url_for("login"))

        except sqlite3.IntegrityError:
            return render_template("register.html", error="Username already exists.")
        
        finally:
            conn.close()

    return render_template("register.html")

@app.route("/login.html", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")

        user = authenticate_user(username, password)

        if not user:
            return render_template("login.html", error="Invalid username or password.")
        
        session["user_id"] = user["id"]
        session["username"] = user["username"]
        session["doctor_name"] = user["name"]

        return redirect(url_for("doctor_home"))

    return render_template("login.html")

@app.route("/doctorhome.html")
def doctor_home():
    if "user_id" not in session:
        return redirect(url_for("login"))

    doctor_id = session["user_id"]
    dashboard_data = fetch_doctor_dashboard_data(doctor_id)

    return render_template(
        "doctorhome.html",
        doctor={"name": dashboard_data["doctor_name"]},
        patients=dashboard_data["patients"]
    )

@app.route("/add", methods=["GET", "POST"])
def add_patient():
    if "user_id" not in session:
        return "Doctor login required", 401

    if request.method == "GET":
        return render_template("add_patient.html")
    
    doctor_id = session["user_id"]
    name = request.form.get("name")
    gender = request.form.get("gender")
    age = request.form.get("age")
    medical_history = request.form.get("medical_history", "")
    allergies = request.form.get("allergies", "")
    family_history = request.form.get("family_history", "")
    lifestyle = request.form.get("lifestyle", "")
    blood_group = request.form.get("blood_group", "")

    if not name or not age:
        return "Name and age required", 400

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO patients 
        (name, gender, age, medical_history, allergies, 
         family_history, lifestyle, blood_group, user_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        name, gender, age, medical_history,
        allergies, family_history, lifestyle, blood_group, doctor_id,
    ))
    conn.commit()
    conn.close()

    flash("Patient added successfully ✅", "success")
    return redirect(url_for("doctor_home"))

@app.route("/ai_assistant/<int:patient_id>")
def ai_assistant(patient_id):
    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db_connection()
    patient = conn.execute("""
        SELECT name, age, gender, medical_history, 
               allergies, family_history, lifestyle, blood_group
        FROM patients 
        WHERE id = ? AND user_id = ?
    """, (patient_id, session["user_id"])).fetchone()
    conn.close()

    if not patient:
        return "Patient not found or unauthorized", 404

    session["ai_patient_context"] = f"""
Patient Profile:
Name: {patient['name']}
Age: {patient['age']}
Gender: {patient['gender']}
Blood Group: {patient['blood_group']}
Medical History: {patient['medical_history']}
Allergies: {patient['allergies']}
Family History: {patient['family_history']}
Lifestyle: {patient['lifestyle']}
"""
    session["ai_chat_history"] = []

    return render_template("ai_assistant_chat.html", patient=patient)

@app.route("/ai_chat", methods=["POST"])
def ai_chat():
    if "user_id" not in session:
        return jsonify({"reply": "Session expired. Please login again."}), 401

    user_message = request.json.get("message", "").strip()
    if not user_message:
        return jsonify({"reply": "Please enter a question."}), 400

    patient_context = session.get("ai_patient_context", "")
    chat_history = session.get("ai_chat_history", [])

    system_prompt = f"""
SYSTEM ROLE:
You are an AI-powered Clinical Decision Support System (CDSS).
You assist licensed clinicians by providing conservative, structured, and explainable clinical insights.
You do NOT replace medical professionals.
--------------------------------
PATIENT DATA
--------------------------------
{patient_context}
--------------------------------
(Rest of your system instructions...)
"""

    messages = [{"role": "system", "content": system_prompt}]
    messages.extend(chat_history)
    messages.append({"role": "user", "content": user_message})

    try:
        response = client.chat.completions.create(
            model="openai/gpt-4o-mini",
            messages=messages,
            temperature=0.3,
            max_tokens=400
        )
        ai_reply = response.choices[0].message.content
    except Exception as e:
        print(f"AI Error: {e}") # Debug print
        ai_reply = "AI assistant is currently unavailable."

    chat_history.append({"role": "user", "content": user_message})
    chat_history.append({"role": "assistant", "content": ai_reply})
    session["ai_chat_history"] = chat_history

    return jsonify({"reply": ai_reply})

@app.route("/patient/view/<int:patient_id>")
def view_patient(patient_id):
    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db_connection()
    patient = conn.execute("""
        SELECT * FROM patients WHERE id = ? AND user_id = ?
    """, (patient_id, session["user_id"])).fetchone()
    conn.close()

    if not patient:
        return "Patient not found or unauthorized", 404

    return render_template("view_patient.html", patient=patient)

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for('home'))

@app.route("/_list_endpoints")
def _list_endpoints():
    return "<br>".join(sorted(rule.endpoint for rule in app.url_map.iter_rules()))

# --- Auto-Initialize Database on Start ---
# This ensures the DB exists even if run via Gunicorn
with app.app_context():
    init_db()

if __name__ == "__main__":
    app.run(debug=True)