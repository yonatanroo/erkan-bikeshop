import os, sqlite3, json, smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Optional, List
from fastapi import FastAPI, HTTPException, Header, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

# ── ENV ──────────────────────────────────────────────────────────────────────
ADMIN_KEY      = os.getenv("ADMIN_KEY",      "erkan2024")
DB_PATH        = os.getenv("DB_PATH",        "shop.db")
MOLLIE_API_KEY = os.getenv("MOLLIE_API_KEY", "")

SMTP_HOST = os.getenv("SMTP_HOST", "smtp.office365.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASS = os.getenv("SMTP_PASS", "")
SMTP_FROM = os.getenv("SMTP_FROM", SMTP_USER)

# ── APP ──────────────────────────────────────────────────────────────────────
app = FastAPI(title="Erkan's Bike Shop")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# ── DB ───────────────────────────────────────────────────────────────────────
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS shop_products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL, brand TEXT DEFAULT '', category TEXT DEFAULT '',
        price REAL NOT NULL, description TEXT DEFAULT '',
        img TEXT, stock INTEGER DEFAULT 999, active INTEGER DEFAULT 1,
        created_at TEXT DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS shop_orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_ref TEXT UNIQUE NOT NULL,
        customer_name TEXT, customer_email TEXT, customer_phone TEXT DEFAULT '',
        customer_address TEXT DEFAULT '', customer_city TEXT DEFAULT '', customer_zip TEXT DEFAULT '',
        total REAL DEFAULT 0, payment_method TEXT DEFAULT 'bank',
        payment_id TEXT DEFAULT '', payment_status TEXT DEFAULT 'open',
        status TEXT DEFAULT 'nieuw', notes TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS shop_order_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id INTEGER REFERENCES shop_orders(id) ON DELETE CASCADE,
        product_id INTEGER, product_name TEXT, product_brand TEXT,
        quantity INTEGER DEFAULT 1, price_each REAL
    );
    CREATE TABLE IF NOT EXISTS shop_newsletter (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT UNIQUE NOT NULL, name TEXT DEFAULT '',
        subscribed_at TEXT DEFAULT (datetime('now')), active INTEGER DEFAULT 1
    );
    """)
    conn.commit(); conn.close()

init_db()

# ── AUTH ─────────────────────────────────────────────────────────────────────
def require_admin(x_api_key: Optional[str] = Header(None)):
    if x_api_key != ADMIN_KEY:
        raise HTTPException(status_code=401, detail="Unauthorized")
    return True

# ── PYDANTIC MODELS ───────────────────────────────────────────────────────────
class ShopProductIn(BaseModel):
    name: str; brand: str = ""; category: str = ""; price: float
    description: str = ""; img: Optional[str] = None; stock: int = 999; active: int = 1

class ShopOrderIn(BaseModel):
    customer_name: str; customer_email: str; customer_phone: str = ""
    customer_address: str = ""; customer_city: str = ""; customer_zip: str = ""
    items: list; payment_method: str = "bank"; notes: str = ""

class NewsletterIn(BaseModel):
    email: str; name: str = ""

class ShopOrderStatus(BaseModel):
    status: str

class MolliePaymentIn(BaseModel):
    order_id: int
    redirect_url: str

# ── HELPERS ───────────────────────────────────────────────────────────────────
def make_order_ref():
    import random, string
    return "EBS-" + "".join(random.choices(string.ascii_uppercase + string.digits, k=8))

# ── EMAIL ─────────────────────────────────────────────────────────────────────
def send_email(to: str, subject: str, body_html: str):
    if not SMTP_USER or not SMTP_PASS:
        print(f"[EMAIL] SMTP niet geconfigureerd — mail naar {to} niet verstuurd.")
        return
    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = SMTP_FROM
        msg["To"] = to
        msg.attach(MIMEText(body_html, "html", "utf-8"))
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as server:
            server.ehlo(); server.starttls()
            server.login(SMTP_USER, SMTP_PASS)
            server.sendmail(SMTP_FROM, [to], msg.as_string())
        print(f"[EMAIL] Verstuurd naar {to}")
    except Exception as e:
        print(f"[EMAIL] Fout: {e}")

def build_order_confirmation_html(order_ref, customer_name, items, total, payment):
    item_rows = "".join(
        f"<tr><td style='padding:8px 12px;color:#222'>{it.get('product_name','')} {it.get('product_brand','')}</td>"
        f"<td style='padding:8px 12px;text-align:center;color:#222'>{it.get('quantity',1)}</td>"
        f"<td style='padding:8px 12px;text-align:right;color:#222'>€ {it.get('price_each',0):.2f}</td></tr>"
        for it in items
    )
    payment_info = "<p style='margin:14px 0 0;font-size:13px;color:#555'>💳 Betaling via overschrijving — je ontvangt aparte betalingsinstructies.</p>" if payment == "bank" else ""
    return f"""
    <div style="font-family:Arial,sans-serif;max-width:600px;margin:0 auto">
      <div style="background:#1a1a2e;padding:28px;border-radius:12px 12px 0 0;text-align:center">
        <h1 style="color:#FF6B35;margin:0;font-size:26px">🚲 Erkan's Bike Shop</h1>
        <p style="color:rgba(255,255,255,.7);margin:8px 0 0;font-size:14px">Bedankt voor je bestelling!</p>
      </div>
      <div style="background:#fff;padding:28px;border:1px solid #eee;border-top:none">
        <p style="font-size:15px;color:#333">Hallo <strong>{customer_name}</strong>,</p>
        <p style="font-size:14px;color:#555">Je bestelling <strong style="color:#FF6B35">{order_ref}</strong> is ontvangen. We nemen zo snel mogelijk contact met je op.</p>
        <table style="width:100%;border-collapse:collapse;margin:20px 0;font-size:13px">
          <thead><tr style="background:#f5f5f5">
            <th style="padding:8px 12px;text-align:left;color:#666">Product</th>
            <th style="padding:8px 12px;text-align:center;color:#666">Aantal</th>
            <th style="padding:8px 12px;text-align:right;color:#666">Prijs</th>
          </tr></thead>
          <tbody>{item_rows}</tbody>
          <tfoot><tr style="border-top:2px solid #eee">
            <td colspan="2" style="padding:10px 12px;font-weight:700;color:#333">Totaal</td>
            <td style="padding:10px 12px;font-weight:800;color:#FF6B35;text-align:right;font-size:16px">€ {total:.2f}</td>
          </tr></tfoot>
        </table>
        {payment_info}
      </div>
      <div style="background:#f9f9f9;padding:16px 28px;border-radius:0 0 12px 12px;text-align:center;border:1px solid #eee;border-top:none">
        <p style="font-size:11px;color:#aaa;margin:0">Erkan's Bike Shop · Vragen? Mail ons via info@erkansbikeshop.be</p>
      </div>
    </div>"""

def build_followup_html(customer_name, order_ref):
    return f"""
    <div style="font-family:Arial,sans-serif;max-width:600px;margin:0 auto">
      <div style="background:#1a1a2e;padding:28px;border-radius:12px 12px 0 0;text-align:center">
        <h1 style="color:#FF6B35;margin:0;font-size:26px">🚲 Erkan's Bike Shop</h1>
      </div>
      <div style="background:#fff;padding:28px;border:1px solid #eee;border-top:none">
        <p style="font-size:15px;color:#333">Hallo <strong>{customer_name}</strong>,</p>
        <p style="font-size:14px;color:#555">Hoe bevalt je nieuwe fiets? We hopen dat je er volop van geniet!</p>
        <p style="font-size:14px;color:#555">Heb je vragen of wil je een accessoire bestellen? We helpen je graag verder.</p>
        <div style="text-align:center;margin:24px 0">
          <a href="mailto:info@erkansbikeshop.be" style="background:#FF6B35;color:#fff;padding:12px 28px;border-radius:8px;text-decoration:none;font-weight:700;font-size:14px">Contact opnemen</a>
        </div>
        <p style="font-size:12px;color:#999">Referentie: {order_ref}</p>
      </div>
    </div>"""

# ════════════════════════════════════════════════════════════════════════════
# PAGINA'S
# ════════════════════════════════════════════════════════════════════════════
@app.get("/", response_class=HTMLResponse)
async def serve_shop():
    with open("erkan.html", "r", encoding="utf-8") as f: return f.read()

@app.get("/erkan-product.html", response_class=HTMLResponse)
async def serve_product():
    with open("erkan-product.html", "r", encoding="utf-8") as f: return f.read()

@app.get("/erkan-admin.html", response_class=HTMLResponse)
async def serve_admin():
    with open("erkan-admin.html", "r", encoding="utf-8") as f: return f.read()

# ════════════════════════════════════════════════════════════════════════════
# AUTH
# ════════════════════════════════════════════════════════════════════════════
@app.post("/api/auth/verify")
async def verify_auth(x_api_key: Optional[str] = Header(None)):
    if x_api_key != ADMIN_KEY:
        raise HTTPException(status_code=401, detail="Ongeldig wachtwoord")
    return {"ok": True, "name": "Erkan"}

# ════════════════════════════════════════════════════════════════════════════
# PUBLIC: SHOP
# ════════════════════════════════════════════════════════════════════════════
@app.get("/api/shop/products")
async def list_shop_products(category: Optional[str] = None):
    conn = get_db()
    q = "SELECT * FROM shop_products WHERE active=1"
    params = []
    if category: q += " AND category=?"; params.append(category)
    q += " ORDER BY id"
    rows = conn.execute(q, params).fetchall(); conn.close()
    return [dict(r) for r in rows]

@app.post("/api/shop/orders", status_code=201)
async def create_shop_order(order: ShopOrderIn):
    order_ref = make_order_ref()
    total = sum(it.get("price_each", 0) * it.get("quantity", 1) for it in order.items)
    conn = get_db()
    cur = conn.execute(
        "INSERT INTO shop_orders (order_ref,customer_name,customer_email,customer_phone,"
        "customer_address,customer_city,customer_zip,total,payment_method,notes) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (order_ref, order.customer_name, order.customer_email, order.customer_phone,
         order.customer_address, order.customer_city, order.customer_zip,
         total, order.payment_method, order.notes))
    order_id = cur.lastrowid
    for it in order.items:
        conn.execute(
            "INSERT INTO shop_order_items (order_id,product_id,product_name,product_brand,quantity,price_each) VALUES (?,?,?,?,?,?)",
            (order_id, it.get("product_id", 0), it.get("product_name", ""), it.get("product_brand", ""),
             it.get("quantity", 1), it.get("price_each", 0)))
    conn.commit(); conn.close()
    html = build_order_confirmation_html(order_ref, order.customer_name, order.items, total, order.payment_method)
    send_email(order.customer_email, f"Bevestiging bestelling {order_ref} – Erkan's Bike Shop", html)
    return {"ok": True, "order_ref": order_ref, "total": total}

@app.post("/api/shop/newsletter", status_code=201)
async def shop_newsletter_subscribe(sub: NewsletterIn):
    conn = get_db()
    try:
        conn.execute("INSERT INTO shop_newsletter (email,name) VALUES (?,?)", (sub.email, sub.name))
        conn.commit()
    except Exception:
        conn.execute("UPDATE shop_newsletter SET active=1,name=? WHERE email=?", (sub.name, sub.email))
        conn.commit()
    conn.close(); return {"ok": True}

# ════════════════════════════════════════════════════════════════════════════
# MOLLIE PAYMENT
# ════════════════════════════════════════════════════════════════════════════
@app.post("/api/shop/payment/create")
async def create_mollie_payment(body: MolliePaymentIn):
    if not MOLLIE_API_KEY:
        raise HTTPException(400, "Mollie niet geconfigureerd — stel MOLLIE_API_KEY in als Railway env var")
    conn = get_db()
    row = conn.execute("SELECT * FROM shop_orders WHERE id=?", (body.order_id,)).fetchone()
    conn.close()
    if not row: raise HTTPException(404, "Bestelling niet gevonden")
    o = dict(row)
    try:
        from mollie.api.client import Client as MollieClient
        mollie = MollieClient()
        mollie.set_api_key(MOLLIE_API_KEY)
        railway_url = os.getenv("RAILWAY_PUBLIC_DOMAIN", "")
        webhook_url = f"https://{railway_url}/api/shop/payment/webhook" if railway_url else ""
        payment = mollie.payments.create({
            "amount": {"currency": "EUR", "value": f"{o['total']:.2f}"},
            "description": f"Erkan's Bike Shop – {o['order_ref']}",
            "redirectUrl": body.redirect_url,
            "webhookUrl": webhook_url or None,
            "metadata": {"order_id": o["id"], "order_ref": o["order_ref"]},
            "method": ["ideal", "bancontact", "creditcard", "paypal"],
        })
        conn = get_db()
        conn.execute("UPDATE shop_orders SET payment_id=?, payment_status='open', status='in_behandeling' WHERE id=?",
                     (payment.id, o["id"]))
        conn.commit(); conn.close()
        return {"payment_url": payment.checkout_url, "payment_id": payment.id}
    except ImportError:
        raise HTTPException(500, "mollie-api-python niet geïnstalleerd")
    except Exception as e:
        raise HTTPException(500, f"Mollie fout: {str(e)}")

@app.post("/api/shop/payment/webhook")
async def mollie_webhook(request: Request):
    if not MOLLIE_API_KEY: return {"ok": False}
    try:
        form = await request.form()
        payment_id = form.get("id")
        if not payment_id: return {"ok": False}
        from mollie.api.client import Client as MollieClient
        mollie = MollieClient()
        mollie.set_api_key(MOLLIE_API_KEY)
        payment = mollie.payments.get(payment_id)
        new_status = "betaald" if payment.is_paid() else ("geannuleerd" if payment.is_canceled() else "in_behandeling")
        conn = get_db()
        conn.execute("UPDATE shop_orders SET payment_status=?, status=? WHERE payment_id=?",
                     (payment.status, new_status, payment_id))
        if payment.is_paid():
            row = conn.execute("SELECT * FROM shop_orders WHERE payment_id=?", (payment_id,)).fetchone()
            if row:
                o = dict(row)
                items = conn.execute("SELECT * FROM shop_order_items WHERE order_id=?", (o["id"],)).fetchall()
                html = build_order_confirmation_html(o["order_ref"], o["customer_name"],
                                                     [dict(i) for i in items], o["total"], o["payment_method"])
                conn.commit(); conn.close()
                send_email(o["customer_email"], f"Betaling bevestigd – {o['order_ref']} – Erkan's Bike Shop", html)
                return {"ok": True}
        conn.commit(); conn.close()
    except Exception as e:
        print(f"[MOLLIE WEBHOOK] fout: {e}")
    return {"ok": True}

@app.get("/api/shop/orders/{order_ref}")
async def get_order_by_ref(order_ref: str):
    conn = get_db()
    row = conn.execute(
        "SELECT id,order_ref,customer_name,total,status,payment_status,created_at FROM shop_orders WHERE order_ref=?",
        (order_ref,)).fetchone()
    conn.close()
    if not row: raise HTTPException(404, "Niet gevonden")
    return dict(row)

# ════════════════════════════════════════════════════════════════════════════
# ADMIN: PRODUCTEN
# ════════════════════════════════════════════════════════════════════════════
@app.get("/api/admin/shop/products")
async def admin_list_products(auth=Depends(require_admin)):
    conn = get_db(); rows = conn.execute("SELECT * FROM shop_products ORDER BY id").fetchall()
    conn.close(); return [dict(r) for r in rows]

@app.post("/api/admin/shop/products", status_code=201)
async def admin_create_product(p: ShopProductIn, auth=Depends(require_admin)):
    conn = get_db()
    cur = conn.execute(
        "INSERT INTO shop_products (name,brand,category,price,description,img,stock,active) VALUES (?,?,?,?,?,?,?,?)",
        (p.name, p.brand, p.category, p.price, p.description, p.img, p.stock, p.active))
    conn.commit()
    row = conn.execute("SELECT * FROM shop_products WHERE id=?", (cur.lastrowid,)).fetchone()
    conn.close(); return dict(row)

@app.put("/api/admin/shop/products/{pid}")
async def admin_update_product(pid: int, p: ShopProductIn, auth=Depends(require_admin)):
    conn = get_db()
    conn.execute(
        "UPDATE shop_products SET name=?,brand=?,category=?,price=?,description=?,img=?,stock=?,active=? WHERE id=?",
        (p.name, p.brand, p.category, p.price, p.description, p.img, p.stock, p.active, pid))
    conn.commit()
    row = conn.execute("SELECT * FROM shop_products WHERE id=?", (pid,)).fetchone()
    conn.close()
    if not row: raise HTTPException(404, "Niet gevonden")
    return dict(row)

@app.delete("/api/admin/shop/products/{pid}")
async def admin_delete_product(pid: int, auth=Depends(require_admin)):
    conn = get_db()
    conn.execute("DELETE FROM shop_products WHERE id=?", (pid,))
    conn.commit(); conn.close(); return {"ok": True}

# ════════════════════════════════════════════════════════════════════════════
# ADMIN: BESTELLINGEN
# ════════════════════════════════════════════════════════════════════════════
@app.get("/api/admin/shop/orders")
async def admin_list_orders(status: Optional[str] = None, auth=Depends(require_admin)):
    conn = get_db()
    q = "SELECT * FROM shop_orders WHERE 1=1"; params = []
    if status: q += " AND status=?"; params.append(status)
    q += " ORDER BY created_at DESC"
    orders = conn.execute(q, params).fetchall()
    result = []
    for o in orders:
        od = dict(o)
        items = conn.execute("SELECT * FROM shop_order_items WHERE order_id=?", (od["id"],)).fetchall()
        od["items"] = [dict(i) for i in items]; result.append(od)
    conn.close(); return result

@app.put("/api/admin/shop/orders/{order_id}")
async def admin_update_order(order_id: int, body: ShopOrderStatus, auth=Depends(require_admin)):
    conn = get_db()
    conn.execute("UPDATE shop_orders SET status=? WHERE id=?", (body.status, order_id))
    conn.commit(); conn.close(); return {"ok": True}

@app.post("/api/admin/shop/orders/{order_id}/followup")
async def send_followup(order_id: int, auth=Depends(require_admin)):
    conn = get_db()
    row = conn.execute("SELECT * FROM shop_orders WHERE id=?", (order_id,)).fetchone()
    conn.close()
    if not row: raise HTTPException(404, "Niet gevonden")
    o = dict(row)
    html = build_followup_html(o["customer_name"], o["order_ref"])
    send_email(o["customer_email"], "Hoe bevalt je fiets? – Erkan's Bike Shop", html)
    return {"ok": True}

# ════════════════════════════════════════════════════════════════════════════
# ADMIN: NEWSLETTER
# ════════════════════════════════════════════════════════════════════════════
@app.get("/api/admin/shop/newsletter")
async def admin_list_newsletter(auth=Depends(require_admin)):
    conn = get_db()
    rows = conn.execute("SELECT * FROM shop_newsletter WHERE active=1 ORDER BY subscribed_at DESC").fetchall()
    conn.close(); return [dict(r) for r in rows]

@app.delete("/api/admin/shop/newsletter/{sub_id}")
async def admin_delete_newsletter(sub_id: int, auth=Depends(require_admin)):
    conn = get_db()
    conn.execute("UPDATE shop_newsletter SET active=0 WHERE id=?", (sub_id,))
    conn.commit(); conn.close(); return {"ok": True}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", 8000)))
