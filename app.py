import re, sqlite3, time
from datetime import datetime
from flask import Flask, request, session, redirect, render_template_string, g
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = "sos-secret"
DB = "sos.db"
PHONE = re.compile(r"^\+?\d{10,13}$")
TYPES = ["Medical", "Fire", "Accident", "Safety"]

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB); g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close(e=None):
    d = g.pop("db", None)
    if d: d.close()

def init():
    c = sqlite3.connect(DB)
    c.executescript("""
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT, email TEXT UNIQUE, pw TEXT, role TEXT);
    CREATE TABLE IF NOT EXISTS contacts(id INTEGER PRIMARY KEY, uid INT, name TEXT, phone TEXT);
    CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY, uid INT, type TEXT, loc TEXT, ts TEXT, status TEXT);
    CREATE TABLE IF NOT EXISTS notif(id INTEGER PRIMARY KEY, aid INT, target TEXT, msg TEXT);""")
    c.commit(); c.close()

PAGE = """<!doctype html><title>Emergency SOS</title><style>
body{font-family:Arial;max-width:760px;margin:20px auto;color:#222}nav{background:#b71c1c;padding:10px;color:#fff}
nav a{color:#fff;margin-right:14px}.err{background:#ffebee;color:#b71c1c;padding:8px;margin:8px 0}
.ok{background:#e8f5e9;color:#1b5e20;padding:8px;margin:8px 0}table{border-collapse:collapse;width:100%}
td,th{border:1px solid #ccc;padding:6px}input,select{padding:6px;margin:3px}
.sos{background:#d32f2f;color:#fff;font-size:22px;padding:18px 40px;border:0;border-radius:50px}
button{padding:6px 12px}</style>
<nav><b>Emergency SOS</b> &nbsp; {% if session.uid %}<a href="/">Home</a><a href="/contacts">Contacts</a>
<a href="/history">History</a><a href="/logout">Logout ({{session.name}})</a>{% endif %}</nav>
{% if msg %}<div class="{{kind}}">{{msg}}</div>{% endif %}{{body|safe}}"""

def page(body, msg=None, kind="ok", code=200):
    return render_template_string(PAGE, body=body, msg=msg, kind=kind), code

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        n, e, p, r = (request.form.get(k, "").strip() for k in ("name", "email", "pw", "role"))
        if not n or not re.match(r"^[^@\s]+@[^@\s]+\.\w+$", e) or len(p) < 6:
            return page(REG, "Enter a name, valid email and password (min 6 chars).", "err", 400)
        try:
            db().execute("INSERT INTO users(name,email,pw,role) VALUES(?,?,?,?)",
                         (n, e, generate_password_hash(p), "responder" if r == "responder" else "user"))
            db().commit()
        except sqlite3.IntegrityError:
            return page(REG, "Email already registered.", "err", 409)
        return redirect("/login")
    return page(REG)
REG = """<h2>Register</h2><form method=post>Name <input name=name><br>Email <input name=email><br>
Password <input type=password name=pw><br>Role <select name=role><option>user<option>responder</select><br>
<button>Register</button></form><a href=/login>Login</a>"""

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = db().execute("SELECT * FROM users WHERE email=?", (request.form.get("email", ""),)).fetchone()
        if u and check_password_hash(u["pw"], request.form.get("pw", "")):
            session.update(uid=u["id"], name=u["name"], role=u["role"]); return redirect("/")
        return page(LOG, "Invalid email or password.", "err", 401)
    return page(LOG)
LOG = """<h2>Login</h2><form method=post>Email <input name=email><br>Password <input type=password name=pw><br>
<button>Login</button></form><a href=/register>Register</a>"""

@app.route("/logout")
def logout():
    session.clear(); return redirect("/login")

def need_login():
    return None if "uid" in session else redirect("/login")

def notify(aid, target, msg, tries=3):
    for i in range(tries):                      # retry so no alert is lost
        try:
            db().execute("INSERT INTO notif(aid,target,msg) VALUES(?,?,?)", (aid, target, msg)); return True
        except sqlite3.Error:
            time.sleep(0.1)
    return False

@app.route("/")
def home(msg=None, kind="ok", code=200):
    r = need_login()
    if r: return r
    if session["role"] == "responder": return responder(msg, kind, code)
    body = f"""<h2>Welcome, {session['name']}</h2><form method=post action=/sos>
    Type <select name=type>{''.join(f'<option>{t}' for t in TYPES)}</select>
    Location (lat,lng) <input name=loc placeholder="12.9716,77.5946"><br><br>
    <button class=sos>SOS</button></form>"""
    return page(body, msg, kind, code)

@app.route("/sos", methods=["POST"])
def sos():
    r = need_login()
    if r: return r
    uid, loc, typ = session["uid"], request.form.get("loc", "").strip(), request.form.get("type")
    if typ not in TYPES: return home("Invalid emergency type.", "err", 400)
    if loc and not re.match(r"^-?\d{1,3}(\.\d+)?,\s*-?\d{1,3}(\.\d+)?$", loc):
        return home("Location must be like 12.9716,77.5946.", "err", 400)
    cs = db().execute("SELECT * FROM contacts WHERE uid=?", (uid,)).fetchall()
    if not cs: return home("Add at least one emergency contact first.", "err", 400)
    last = db().execute("SELECT ts FROM alerts WHERE uid=? AND status='Sent' ORDER BY id DESC", (uid,)).fetchone()
    if last and (datetime.now() - datetime.fromisoformat(last["ts"])).seconds < 10:
        return home("An active alert was just sent. Please wait.", "err", 429)
    ts = datetime.now().isoformat(timespec="seconds")
    cur = db().execute("INSERT INTO alerts(uid,type,loc,ts,status) VALUES(?,?,?,?,'Sent')",
                       (uid, typ, loc or "Unknown", ts))
    aid = cur.lastrowid
    text = f"SOS! {session['name']} needs help ({typ}) at {loc or 'unknown location'} [{ts}]"
    for c in cs: notify(aid, f"{c['name']} {c['phone']}", text)
    notify(aid, "Control Room", text)
    db().commit()
    return home(f"Alert #{aid} sent to {len(cs)} contact(s) and the control room.")

@app.route("/contacts", methods=["GET", "POST"])
def contacts():
    r = need_login()
    if r: return r
    msg, kind, code = None, "ok", 200
    if request.method == "POST":
        n, p = request.form.get("name", "").strip(), request.form.get("phone", "").strip()
        if not n or not PHONE.match(p): msg, kind, code = "Enter a name and a valid phone (10-13 digits).", "err", 400
        else:
            db().execute("INSERT INTO contacts(uid,name,phone) VALUES(?,?,?)", (session["uid"], n, p)); db().commit()
            msg = "Contact added."
    rows = db().execute("SELECT * FROM contacts WHERE uid=?", (session["uid"],)).fetchall()
    tr = "".join(f"<tr><td>{c['name']}</td><td>{c['phone']}</td><td><a href=/contacts/del/{c['id']}>Delete</a></td></tr>" for c in rows)
    body = f"""<h2>Emergency Contacts</h2><form method=post>Name <input name=name> Phone <input name=phone>
    <button>Add</button></form><table><tr><th>Name<th>Phone<th></tr>{tr}</table>"""
    return page(body, msg, kind, code)

@app.route("/contacts/del/<int:cid>")
def del_contact(cid):
    r = need_login()
    if r: return r
    db().execute("DELETE FROM contacts WHERE id=? AND uid=?", (cid, session["uid"])); db().commit()
    return redirect("/contacts")

@app.route("/history")
def history():
    r = need_login()
    if r: return r
    rows = db().execute("SELECT * FROM alerts WHERE uid=? ORDER BY id DESC", (session["uid"],)).fetchall()
    tr = "".join(f"<tr><td>{a['id']}</td><td>{a['type']}</td><td>{a['loc']}</td><td>{a['ts']}</td><td>{a['status']}</td>"
                 f"<td>{'<a href=/cancel/%d>Cancel</a>' % a['id'] if a['status']=='Sent' else ''}</td></tr>" for a in rows)
    return page(f"<h2>My Alert History</h2><table><tr><th>ID<th>Type<th>Location<th>Time<th>Status<th></tr>{tr}</table>")

@app.route("/cancel/<int:aid>")
def cancel(aid):
    r = need_login()
    if r: return r
    db().execute("UPDATE alerts SET status='Cancelled' WHERE id=? AND uid=? AND status='Sent'", (aid, session["uid"]))
    db().commit(); return redirect("/history")

def responder(msg=None, kind="ok", code=200):
    rows = db().execute("SELECT a.*, u.name FROM alerts a JOIN users u ON u.id=a.uid ORDER BY a.id DESC").fetchall()
    tr = "".join(f"<tr><td>{a['id']}</td><td>{a['name']}</td><td>{a['type']}</td><td>{a['loc']}</td><td>{a['ts']}</td>"
                 f"<td>{a['status']}</td><td>" + (f"<a href=/status/{a['id']}/Acknowledged>Acknowledge</a> " if a['status']=='Sent' else "")
                 + (f"<a href=/status/{a['id']}/Resolved>Resolve</a>" if a['status'] in ('Sent', 'Acknowledged') else "") + "</td></tr>" for a in rows)
    return page(f"<h2>Responder Dashboard</h2><table><tr><th>ID<th>User<th>Type<th>Location<th>Time<th>Status<th>Action</tr>{tr}</table>", msg, kind, code)

@app.route("/status/<int:aid>/<s>")
def status(aid, s):
    if session.get("role") != "responder": return page("<h2>403</h2>", "Responders only.", "err", 403)
    if s not in ("Acknowledged", "Resolved"): return page("<h2>400</h2>", "Bad status.", "err", 400)
    db().execute("UPDATE alerts SET status=? WHERE id=? AND status IN ('Sent','Acknowledged')", (s, aid)); db().commit()
    return redirect("/")

if __name__ == "__main__":
    init(); app.run(debug=False)
