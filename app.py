import os, re, sqlite3
from datetime import datetime
from flask import Flask, request, session, redirect, render_template_string
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__); app.secret_key = "sos-secret"
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sos.db")   # database file next to app.py
TYPES = ["Medical", "Fire", "Accident", "Safety"]

def q(sql, args=()):                    # run one SQL query: SELECT gives rows, INSERT gives new id
    con = sqlite3.connect(DB); con.row_factory = sqlite3.Row
    cur = con.execute(sql, args); con.commit()
    out = cur.fetchall() if sql.startswith("SELECT") else cur.lastrowid
    con.close(); return out

def init():                             # create the 4 tables
    for t in ["users(id INTEGER PRIMARY KEY, name TEXT, email TEXT UNIQUE, pw TEXT, role TEXT)",
              "contacts(id INTEGER PRIMARY KEY, uid INT, name TEXT, phone TEXT)",
              "alerts(id INTEGER PRIMARY KEY, uid INT, type TEXT, loc TEXT, ts TEXT, status TEXT)",
              "notif(id INTEGER PRIMARY KEY, aid INT, target TEXT, msg TEXT)"]:
        q("CREATE TABLE IF NOT EXISTS " + t)

def show(title, form="", head=None, rows=(), msg="", kind="ok", code=200):
    return render_template_string(PAGE, title=title, form=form, head=head, rows=rows, msg=msg, kind=kind), code

@app.before_request
def need_login():                       # every page except login/register needs a login
    if "uid" not in session and request.endpoint not in ("login", "register"):
        return redirect("/login")

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        f = request.form; name, email, pw = f.get("name", "").strip(), f.get("email", "").strip(), f.get("pw", "")
        if not name or not re.match(r"^[^@\s]+@[^@\s]+\.\w+$", email) or len(pw) < 6:
            return show("Register", REG, msg="Enter a name, valid email and password (min 6 chars).", kind="err", code=400)
        if q("SELECT id FROM users WHERE email=?", (email,)):
            return show("Register", REG, msg="Email already registered.", kind="err", code=409)
        role = "responder" if f.get("role") == "responder" else "user"
        q("INSERT INTO users(name,email,pw,role) VALUES(?,?,?,?)", (name, email, generate_password_hash(pw), role))
        return redirect("/login")
    return show("Register", REG)

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = q("SELECT * FROM users WHERE email=?", (request.form.get("email", ""),))
        if u and check_password_hash(u[0]["pw"], request.form.get("pw", "")):
            session.update(uid=u[0]["id"], name=u[0]["name"], role=u[0]["role"]); return redirect("/")
        return show("Login", LOGIN, msg="Invalid email or password.", kind="err", code=401)
    return show("Login", LOGIN)

@app.route("/logout")
def logout():
    session.clear(); return redirect("/login")

@app.route("/")                         # users see the SOS button, responders see all alerts
def home(msg="", kind="ok", code=200):
    if session["role"] == "user":
        return show("Welcome, " + session["name"], SOS_FORM, msg=msg, kind=kind, code=code)
    rows = []
    for a in q("SELECT a.*, u.name FROM alerts a JOIN users u ON u.id=a.uid ORDER BY a.id DESC"):
        links = []
        if a["status"] == "Sent": links.append(("Acknowledge", f"/status/{a['id']}/Acknowledged"))
        if a["status"] in ("Sent", "Acknowledged"): links.append(("Resolve", f"/status/{a['id']}/Resolved"))
        rows.append([a["id"], a["name"], a["type"], a["loc"], a["ts"], a["status"], links])
    return show("Responder Dashboard", head=["ID", "User", "Type", "Location", "Time", "Status", "Action"],
                rows=rows, msg=msg, kind=kind, code=code)

@app.route("/sos", methods=["POST"])    # MAIN FEATURE: send an SOS alert
def sos():
    typ, loc = request.form.get("type"), request.form.get("loc", "").strip()
    if typ not in TYPES: return home("Invalid emergency type.", "err", 400)
    if loc and not re.match(r"^-?\d{1,3}(\.\d+)?,\s*-?\d{1,3}(\.\d+)?$", loc):
        return home("Location must be like 12.9716,77.5946.", "err", 400)
    people = q("SELECT * FROM contacts WHERE uid=?", (session["uid"],))
    if not people: return home("Add at least one emergency contact first.", "err", 400)
    last = q("SELECT ts FROM alerts WHERE uid=? AND status='Sent' ORDER BY id DESC", (session["uid"],))
    if last and (datetime.now() - datetime.fromisoformat(last[0]["ts"])).seconds < 10:
        return home("An active alert was just sent. Please wait.", "err", 429)
    ts = datetime.now().isoformat(timespec="seconds")
    aid = q("INSERT INTO alerts(uid,type,loc,ts,status) VALUES(?,?,?,?,'Sent')", (session["uid"], typ, loc or "Unknown", ts))
    text = f"SOS! {session['name']} needs help ({typ}) at {loc or 'unknown location'} [{ts}]"
    for target in [p["name"] + " " + p["phone"] for p in people] + ["Control Room"]:
        q("INSERT INTO notif(aid,target,msg) VALUES(?,?,?)", (aid, target, text))     # simulated SMS
    return home(f"Alert #{aid} sent to {len(people)} contact(s) and the control room.")

@app.route("/contacts", methods=["GET", "POST"])
def contacts():
    msg, kind, code = "", "ok", 200
    if request.method == "POST":
        name, phone = request.form.get("name", "").strip(), request.form.get("phone", "").strip()
        if not name or not re.match(r"^\+?\d{10,13}$", phone):
            msg, kind, code = "Enter a name and a valid phone (10-13 digits).", "err", 400
        else:
            q("INSERT INTO contacts(uid,name,phone) VALUES(?,?,?)", (session["uid"], name, phone)); msg = "Contact added."
    rows = [[c["name"], c["phone"], [("Delete", f"/contacts/del/{c['id']}")]]
            for c in q("SELECT * FROM contacts WHERE uid=?", (session["uid"],))]
    return show("Emergency Contacts", CONTACT_FORM, ["Name", "Phone", ""], rows, msg, kind, code)

@app.route("/contacts/del/<int:cid>")
def del_contact(cid):
    q("DELETE FROM contacts WHERE id=? AND uid=?", (cid, session["uid"])); return redirect("/contacts")

@app.route("/history")
def history():
    rows = [[a["id"], a["type"], a["loc"], a["ts"], a["status"], [("Cancel", f"/cancel/{a['id']}")] if a["status"] == "Sent" else ""]
            for a in q("SELECT * FROM alerts WHERE uid=? ORDER BY id DESC", (session["uid"],))]
    return show("My Alert History", head=["ID", "Type", "Location", "Time", "Status", ""], rows=rows)

@app.route("/cancel/<int:aid>")
def cancel(aid):
    q("UPDATE alerts SET status='Cancelled' WHERE id=? AND uid=? AND status='Sent'", (aid, session["uid"])); return redirect("/history")

@app.route("/status/<int:aid>/<s>")      # responder: Acknowledged / Resolved
def status(aid, s):
    if session["role"] != "responder": return show("403", msg="Responders only.", kind="err", code=403)
    if s not in ("Acknowledged", "Resolved"): return show("400", msg="Bad status.", kind="err", code=400)
    q("UPDATE alerts SET status=? WHERE id=? AND status IN ('Sent','Acknowledged')", (s, aid)); return redirect("/")

# ---------------- Page design (HTML) ----------------
PAGE = """<!doctype html><title>Emergency SOS</title><style>
body{font-family:Arial;max-width:760px;margin:20px auto}nav{background:#b71c1c;padding:10px;color:#fff}
nav a{color:#fff;margin-right:14px}.err{background:#ffebee;color:#b71c1c;padding:8px}.ok{background:#e8f5e9;color:#1b5e20;padding:8px}
table{border-collapse:collapse;width:100%}td,th{border:1px solid #ccc;padding:6px}
.sos{background:#d32f2f;color:#fff;font-size:22px;padding:18px 40px;border:0;border-radius:50px}</style>
<nav><b>Emergency SOS</b> {% if session.uid %}<a href="/">Home</a><a href="/contacts">Contacts</a>
<a href="/history">History</a><a href="/logout">Logout ({{session.name}})</a>{% endif %}</nav>
{% if msg %}<div class="{{kind}}">{{msg}}</div>{% endif %}<h2>{{title}}</h2>{{form|safe}}
{% if head %}<table><tr>{% for h in head %}<th>{{h}}</th>{% endfor %}</tr>{% for r in rows %}<tr>
{% for c in r %}<td>{% if c is iterable and c is not string %}{% for t, u in c %}<a href="{{u}}">{{t}}</a> {% endfor %}{% else %}{{c}}{% endif %}</td>
{% endfor %}</tr>{% endfor %}</table>{% endif %}"""
REG = """<form method=post>Name <input name=name><br>Email <input name=email><br>Password <input type=password name=pw><br>
Role <select name=role><option>user<option>responder</select><br><button>Register</button></form><a href=/login>Login</a>"""
LOGIN = """<form method=post>Email <input name=email><br>Password <input type=password name=pw><br>
<button>Login</button></form><a href=/register>Register</a>"""
CONTACT_FORM = "<form method=post>Name <input name=name> Phone <input name=phone> <button>Add</button></form>"
SOS_FORM = ("<form method=post action=/sos>Type <select name=type>" + "".join(f"<option>{t}" for t in TYPES) +
            "</select> Location (lat,lng) <input name=loc placeholder='12.9716,77.5946'><br><br><button class=sos>SOS</button></form>")

if __name__ == "__main__":
    init(); app.run(debug=False)
