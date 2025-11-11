from flask import Flask, render_template, request, redirect, url_for, session, jsonify
import sqlite3
import os
import re
from key import api_key
import openai
import json

#flask
app=Flask(__name__)
app.secret_key=os.getenv("FLASK_SECRET_KEY","dev-secret-change-me")

database_path="database.db"

#connect database
def get_db():
    con=sqlite3.connect(database_path)
    con.row_factory=sqlite3.Row
    return con

#initialize database
def init_db():
    con=get_db()
    cur=con.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE,
                name TEXT,
                phone TEXT,
                city TEXT)
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS allowed_logins (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE
                )
            """)
    cur.execute("INSERT OR IGNORE INTO allowed_logins(email) VALUES (?)", ("test@wpbrigade.com",))
    con.commit()
    con.close()

init_db()

@app.get("/")
def home():
    return render_template("login.html")

@app.post("/login")
def login():
    email=request.form.get("email", "").strip().lower()
    con= get_db()
    cur=con.cursor()
    row=cur.execute("SELECT email FROM allowed_logins WHERE email = ?", (email,)).fetchone()
    con.close()

    if row:
        session["user_email"]=email
        return redirect(url_for("chat_page"))
    else:
        return render_template("login.html", error="This email is not allowed yet. Ask admin to add it.")

@app.get("/chat")
def chat_page():
    if "user_email" not in session:
        return redirect(url_for("home"))
    return render_template("chat.html", me=session["user_email"])

@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))

openai.api_key=api_key
@app.post("/api/chat")
def api_chat():
    if "user_email" not in session:
        return jsonify({"reply": "Please log in first."}), 401
    data = request.get_json(force=True)
    text = (data.get("text") or "").strip()
    if not text:
        return jsonify({"reply": "Please type a message."})

    prompt = f"""
    You are a strict command parser for a user-management chatbot.
    Output ONLY JSON in this schema:
    {{
    "action": "add_user" | "remove_user" | "update_user" | "none",
    "email": "string or empty",
    "phone": "string or empty",
    "field": "city|name|phone|email or empty",
    "value": "string or empty"
    }}

    Rules:
    - If the message does NOT contain an explicit action verb (add/remove/delete/update/change/set),
    set "action" to "none".
    - Do not invent values. If a field isn't clearly provided, leave it empty.
    - Output ONLY JSON. No explanations.

    User message: {text}
    """
    try:
        response = openai.ChatCompletion.create(
            model="gpt-3.5-turbo",
            messages=[{"role": "system", "content": prompt}],
            temperature=0
        )
        raw = response["choices"][0]["message"]["content"]
        cmd = json.loads(raw)
    except Exception as e:
        return jsonify({"reply": f"⚠️ Error talking to OpenAI: {e}"})

    con = get_db()
    cur = con.cursor()

    if not cmd.get("email"):
        con.close()
        return jsonify({"reply": "Please include the user's email for add, remove, or update commands."})

    if cmd["action"] == "add_user":
        cur.execute("INSERT OR IGNORE INTO users(email, phone) VALUES (?, ?)",
                    (cmd["email"].lower(), cmd["phone"]))
        con.commit()
        con.close()
        return jsonify({"reply": f"✅ Added {cmd['email']} with phone {cmd['phone']}."})

    if cmd["action"] == "remove_user":
        cur.execute("DELETE FROM users WHERE email = ?", (cmd["email"].lower(),))
        con.commit()
        con.close()
        return jsonify({"reply": f"🗑️ Removed {cmd['email']}."})

    if cmd["action"] == "update_user":
        cur.execute(f"UPDATE users SET {cmd['field']} = ? WHERE email = ?",
                    (cmd["value"], cmd["email"].lower()))
        con.commit()
        con.close()
        return jsonify({"reply": f"✏️ Updated {cmd['field']} for {cmd['email']} to {cmd['value']}."})

    con.close()
    return jsonify({"reply": "❓ I couldn't understand that command. Try again."})


@app.get("/view_users")
def view_users():
    con = sqlite3.connect(database_path)
    cur = con.cursor()
    rows = cur.execute("SELECT id, email, name, phone, city FROM users").fetchall()
    con.close()
    users = [{"id": r[0], "email": r[1], "name": r[2], "phone": r[3], "city": r[4]} for r in rows]
    return jsonify(users)


if __name__ == "__main__":
    app.run(debug=True)
