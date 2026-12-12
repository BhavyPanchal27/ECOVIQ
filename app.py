import os, re, json, sqlite3, secrets
from functools import wraps
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify, abort, send_from_directory
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(APP_DIR, "ecoviq.db")
app = Flask(__name__)
app.secret_key = os.environ.get("ECOVIQ_SECRET_KEY", "change-this-secret-before-deployment-" + secrets.token_hex(16))
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["MAX_CONTENT_LENGTH"] = 4 * 1024 * 1024
UPLOAD_DIR = os.path.join(APP_DIR, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)
ALLOWED_LOGO_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "pdf"}

DEFAULT_PRODUCTS = [
    ("Paper Bags","Shopping, grocery, retail and takeaway bags in different sizes.","paper-bags.jpg",35.0,1),
    ("Food Boxes","Food-service packaging for cafés, restaurants and takeaway.","food-boxes.jpg",25.0,1),
    ("Paper Cups","Hot and cold beverage cups for cafés and food outlets.","paper-cups.jpg",18.0,1),
    ("Pouches","Packaging options for suitable food, bakery and retail products.","pouches.jpg",12.0,1),
    ("Paper Bottles","Explore paper-based beverage packaging and custom sourcing.","paper-bottles.jpg",45.0,1),
]

def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con

def init_db():
    con = db()
    con.executescript("""
    CREATE TABLE IF NOT EXISTS products(
      id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, description TEXT NOT NULL,
      image TEXT NOT NULL, indicative_price REAL NOT NULL DEFAULT 0, active INTEGER NOT NULL DEFAULT 1
    );
    CREATE TABLE IF NOT EXISTS orders(
      id INTEGER PRIMARY KEY AUTOINCREMENT, customer_name TEXT NOT NULL, business TEXT,
      phone TEXT NOT NULL, email TEXT, address TEXT, request_type TEXT NOT NULL,
      notes TEXT, status TEXT NOT NULL DEFAULT 'Pending', created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS order_items(
      id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
      product_id INTEGER, product_name TEXT NOT NULL, quantity INTEGER NOT NULL, size TEXT, unit_price REAL NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS admin_users(
      id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL
    );
    """)
    # Lightweight schema upgrades for existing local ECOVIQ databases.
    order_columns = {row["name"] for row in con.execute("PRAGMA table_info(orders)").fetchall()}
    for column, definition in [
        ("custom_branding", "INTEGER NOT NULL DEFAULT 0"),
        ("brand_name", "TEXT"),
        ("branding_details", "TEXT"),
        ("logo_filename", "TEXT"),
    ]:
        if column not in order_columns:
            con.execute(f"ALTER TABLE orders ADD COLUMN {column} {definition}")
    if con.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
        con.executemany("INSERT INTO products(name,description,image,indicative_price,active) VALUES(?,?,?,?,?)", DEFAULT_PRODUCTS)
    if con.execute("SELECT COUNT(*) FROM admin_users").fetchone()[0] == 0:
        username=os.environ.get("ECOVIQ_ADMIN_USER","admin")
        password=os.environ.get("ECOVIQ_ADMIN_PASSWORD","ChangeMe123!")
        con.execute("INSERT INTO admin_users(username,password_hash) VALUES(?,?)",(username,generate_password_hash(password)))
    con.commit(); con.close()

init_db()

def allowed_logo(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_LOGO_EXTENSIONS

def admin_required(fn):
    @wraps(fn)
    def wrapped(*args,**kwargs):
        if not session.get("admin_id"):
            return redirect(url_for("admin_login", next=request.path))
        return fn(*args,**kwargs)
    return wrapped

# ---- Business contact details: edit here (or set environment variables) ----
CONTACT = {
    "instagram_url": os.environ.get("ECOVIQ_INSTAGRAM_URL", "https://www.instagram.com/ecoviq/"),
    "instagram_handle": os.environ.get("ECOVIQ_INSTAGRAM_HANDLE", "@ECOVIQ"),
    "email": os.environ.get("ECOVIQ_EMAIL", "ecoviq.business@gmail.com"),
    "phone": os.environ.get("ECOVIQ_PHONE", "00000000"),
    "whatsapp": os.environ.get("ECOVIQ_WHATSAPP", "00000000"),
    "location": os.environ.get("ECOVIQ_LOCATION", "Ahmedabad, Gujarat, India"),
}

@app.context_processor
def inject_globals():
    phone_digits = re.sub(r"[^0-9+]", "", CONTACT["phone"])
    wa_digits = re.sub(r"[^0-9]", "", CONTACT["whatsapp"])
    return {"year": datetime.now().year, "contact": CONTACT,
            "phone_href": "tel:" + phone_digits, "wa_href": "https://wa.me/" + wa_digits}

@app.route("/")
def home():
    con=db()
    products=con.execute("SELECT * FROM products WHERE active=1 ORDER BY id").fetchall()
    con.close()
    return render_template("index.html", products=products)

@app.route("/place-request", methods=["POST"])
def place_request():
    name=request.form.get("name","").strip()
    phone=request.form.get("phone","").strip()
    if not name or not phone:
        flash("Please enter your name and phone number.", "error")
        return redirect(url_for("home")+"#contact")
    try:
        raw=json.loads(request.form.get("cart_json","[]"))
    except Exception:
        raw=[]
    if not isinstance(raw,list) or not raw:
        flash("Please add at least one product before submitting.", "error")
        return redirect(url_for("home")+"#products")
    con=db()
    valid=[]
    for row in raw:
        try:
            pid=int(row.get("product_id"))
            qty=max(1,min(100000,int(row.get("quantity",1))))
        except Exception:
            continue
        product=con.execute("SELECT * FROM products WHERE id=? AND active=1",(pid,)).fetchone()
        if product:
            valid.append((product,qty,str(row.get("size",""))[:80]))
    if not valid:
        con.close(); flash("Your selected products are no longer available. Please refresh and try again.","error")
        return redirect(url_for("home")+"#products")
    request_type=request.form.get("request_type","Quote")
    if request_type not in ("Quote","Order request"): request_type="Quote"
    custom_branding = 1 if request.form.get("custom_branding") == "yes" else 0
    brand_name = request.form.get("brand_name", "").strip()[:120]
    branding_details = request.form.get("branding_details", "").strip()[:1500]
    logo_filename = None
    logo = request.files.get("logo_file")
    if logo and logo.filename:
        if not allowed_logo(logo.filename):
            con.close()
            flash("Logo file must be PNG, JPG, JPEG, WEBP or PDF.", "error")
            return redirect(url_for("home") + "#contact")
        safe_name = secure_filename(logo.filename)
        unique_name = secrets.token_hex(8) + "_" + safe_name
        logo.save(os.path.join(UPLOAD_DIR, unique_name))
        logo_filename = unique_name
    cur=con.execute("""INSERT INTO orders(customer_name,business,phone,email,address,request_type,notes,status,created_at,
      custom_branding,brand_name,branding_details,logo_filename)
      VALUES(?,?,?,?,?,?,?,'Pending',?,?,?,?,?)""",
      (name,request.form.get("business","").strip(),phone,request.form.get("email","").strip(),
       request.form.get("address","").strip(),request_type,request.form.get("notes","").strip(),
       datetime.now().strftime("%Y-%m-%d %H:%M"),custom_branding,brand_name,branding_details,logo_filename))
    order_id=cur.lastrowid
    for product,qty,size in valid:
        con.execute("""INSERT INTO order_items(order_id,product_id,product_name,quantity,size,unit_price)
          VALUES(?,?,?,?,?,?)""",(order_id,product["id"],product["name"],qty,size,product["indicative_price"]))
    con.commit(); con.close()
    return render_template("success.html", order_id=order_id, request_type=request_type)

@app.route("/admin/login", methods=["GET","POST"])
def admin_login():
    if request.method=="POST":
        username=request.form.get("username","").strip()
        password=request.form.get("password","")
        con=db(); user=con.execute("SELECT * FROM admin_users WHERE username=?",(username,)).fetchone(); con.close()
        if user and check_password_hash(user["password_hash"],password):
            session.clear(); session["admin_id"]=user["id"]; session["admin_name"]=user["username"]
            return redirect(url_for("admin_dashboard"))
        flash("Incorrect username or password.","error")
    return render_template("admin_login.html")

@app.route("/admin/logout")
def admin_logout():
    session.clear()
    return redirect(url_for("home"))

@app.route("/admin")
@admin_required
def admin_dashboard():
    con=db()
    orders=con.execute("""SELECT o.*, COUNT(i.id) item_count FROM orders o
      LEFT JOIN order_items i ON i.order_id=o.id GROUP BY o.id ORDER BY o.id DESC""").fetchall()
    products=con.execute("SELECT * FROM products ORDER BY id").fetchall()
    stats={
      "total":con.execute("SELECT COUNT(*) FROM orders").fetchone()[0],
      "pending":con.execute("SELECT COUNT(*) FROM orders WHERE status='Pending'").fetchone()[0],
      "confirmed":con.execute("SELECT COUNT(*) FROM orders WHERE status='Confirmed'").fetchone()[0],
      "completed":con.execute("SELECT COUNT(*) FROM orders WHERE status='Completed'").fetchone()[0],
    }
    con.close()
    return render_template("admin.html",orders=orders,products=products,stats=stats)

@app.route("/admin/order/<int:order_id>")
@admin_required
def admin_order(order_id):
    con=db()
    order=con.execute("SELECT * FROM orders WHERE id=?",(order_id,)).fetchone()
    if not order: con.close(); abort(404)
    items=con.execute("SELECT * FROM order_items WHERE order_id=?",(order_id,)).fetchall()
    con.close()
    return render_template("admin_order.html",order=order,items=items)



@app.route("/admin/order/<int:order_id>/logo")
@admin_required
def admin_order_logo(order_id):
    con=db()
    order=con.execute("SELECT logo_filename FROM orders WHERE id=?",(order_id,)).fetchone()
    con.close()
    if not order or not order["logo_filename"]:
        abort(404)
    return send_from_directory(UPLOAD_DIR, order["logo_filename"], as_attachment=False)

@app.route("/admin/order/<int:order_id>/status",methods=["POST"])
@admin_required
def update_order_status(order_id):
    status=request.form.get("status","Pending")
    if status not in ("Pending","Contacted","Confirmed","Processing","Completed","Cancelled"):
        abort(400)
    con=db(); con.execute("UPDATE orders SET status=? WHERE id=?",(status,order_id)); con.commit(); con.close()
    flash("Request status updated.","success")
    return redirect(url_for("admin_order",order_id=order_id))

@app.route("/admin/product/add",methods=["POST"])
@admin_required
def add_product():
    name=request.form.get("name","").strip()
    description=request.form.get("description","").strip()
    image=request.form.get("image","paper-bags.jpg").strip()
    try: price=max(0,float(request.form.get("price","0") or 0))
    except ValueError: price=0
    if name and description and image in [p[2] for p in DEFAULT_PRODUCTS]:
        con=db(); con.execute("INSERT INTO products(name,description,image,indicative_price,active) VALUES(?,?,?,?,1)",(name,description,image,price)); con.commit(); con.close()
        flash("Product added.","success")
    else: flash("Please enter valid product details.","error")
    return redirect(url_for("admin_dashboard")+"#products")

@app.route("/admin/product/<int:product_id>/toggle",methods=["POST"])
@admin_required
def toggle_product(product_id):
    con=db(); con.execute("UPDATE products SET active=CASE active WHEN 1 THEN 0 ELSE 1 END WHERE id=?",(product_id,)); con.commit(); con.close()
    return redirect(url_for("admin_dashboard")+"#products")

@app.route("/health")
def health():
    return jsonify({"status":"ok","app":"ECOVIQ"})

if __name__=="__main__":
    app.run(host="127.0.0.1",port=int(os.environ.get("PORT","5000")),debug=False)
