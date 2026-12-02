
import streamlit as st
import sqlite3
import hashlib
import secrets
import hmac
import base64
import io
import os
import smtplib
from datetime import datetime, timedelta
from email.message import EmailMessage

from openai import OpenAI
from PIL import Image

# ---------------- CONFIGURATION ----------------

st.set_page_config(
    page_title="LUMORA AI Studio",
    page_icon="✨",
    layout="wide"
)

DB = "lumora.db"
FREE_TRIALS = 3
PRICE = 100
PHONE = "+99363874224"
OWNER = "geekoro6@gmail.com"

def secret(name, default=""):
    try:
        return st.secrets.get(name, default)
    except Exception:
        return os.getenv(name, default)

def database():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con

def initialize():
    with database() as con:
        con.execute("""
        CREATE TABLE IF NOT EXISTS users (
            email TEXT PRIMARY KEY,
            password TEXT NOT NULL,
            salt TEXT NOT NULL,
            trials INTEGER DEFAULT 0,
            subscription TEXT
        )
        """)
        con.execute("""
        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT,
            date TEXT,
            status TEXT DEFAULT 'Pending',
            note TEXT
        )
        """)

initialize()

# ---------------- EMAIL ----------------

def send_email(subject, body, attachments=None):
    host = secret("SMTP_HOST")
    username = secret("SMTP_USERNAME")
    password = secret("SMTP_PASSWORD")

    if not all([host, username, password]):
        raise RuntimeError("Email SMTP is not configured.")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = secret("SMTP_FROM", username)
    msg["To"] = OWNER
    msg.set_content(body)

    for filename, data, mime in attachments or []:
        main, sub = mime.split("/", 1)
        msg.add_attachment(
            data,
            maintype=main,
            subtype=sub,
            filename=filename
        )

    with smtplib.SMTP(
        host, int(secret("SMTP_PORT", "587"))
    ) as server:
        server.starttls()
        server.login(username, password)
        server.send_message(msg)

# ---------------- AUTHENTICATION ----------------

def password_hash(password, salt):
    return hashlib.pbkdf2_hmac(
        "sha256",
        password.encode(),
        salt.encode(),
        250000
    ).hex()

def register(email, password):
    salt = secrets.token_hex(16)
    digest = password_hash(password, salt)

    with database() as con:
        con.execute(
            "INSERT INTO users(email,password,salt) VALUES(?,?,?)",
            (email, digest, salt)
        )

def authenticate(email, password):
    with database() as con:
        user = con.execute(
            "SELECT * FROM users WHERE email=?",
            (email,)
        ).fetchone()

    if not user:
        return False

    return hmac.compare_digest(
        user["password"],
        password_hash(password, user["salt"])
    )

def get_user(email):
    with database() as con:
        return con.execute(
            "SELECT * FROM users WHERE email=?",
            (email,)
        ).fetchone()

def subscribed(user):
    if not user["subscription"]:
        return False

    return datetime.fromisoformat(
        user["subscription"]
    ) > datetime.utcnow()

# ---------------- OPENAI ----------------

def get_client():
    key = secret("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("OPENAI_API_KEY is missing.")

    return OpenAI(api_key=key)

def prepare_image(file):
    image = Image.open(
        io.BytesIO(file.getvalue())
    ).convert("RGB")

    output = io.BytesIO()
    image.save(output, format="JPEG", quality=92)

    return output.getvalue()

def describe_product(client, images):
    content = [{
        "type": "input_text",
        "text": """
        Analyze the uploaded product photographs.

        Write a professional e-commerce description in Russian.

        Rules:
        - Describe only visible characteristics.
        - Do not invent brand names.
        - Do not invent materials or measurements.
        - Do not invent product benefits.
        - Do not guess missing information.

        Return:
        1. Product title
        2. Short description
        3. Visible features
        4. Information the seller should verify.
        """
    }]

    for image in images:
        encoded = base64.b64encode(image).decode()

        content.append({
            "type": "input_image",
            "image_url": f"data:image/jpeg;base64,{encoded}"
        })

    result = client.responses.create(
        model="gpt-4.1-mini",
        input=[{
            "role": "user",
            "content": content
        }]
    )

    return result.output_text

def generate_photo(client, images, prompt):
    instructions = """
    Create a premium commercial product photograph.

    IMPORTANT:
    Preserve the original product identity as closely as possible.

    Do not redesign:
    - Product shape
    - Original colors
    - Patterns
    - Logos
    - Stitching
    - Visible accessories
    - Product proportions

    Only improve the background, lighting,
    composition and photographic environment.

    If clothing is provided, the prompt may request
    an adult female model wearing the clothing.

    Do not invent product specifications.
    """

    files = [
        (f"product_{i}.jpg", image, "image/jpeg")
        for i, image in enumerate(images)
    ]

    result = client.images.edit(
        model="gpt-image-2",
        image=files,
        prompt=instructions + "\nUSER PROMPT:\n" + prompt,
        size="1024x1024"
    )

    return base64.b64decode(
        result.data[0].b64_json
    )

# ---------------- DESIGN ----------------

st.markdown("""
<style>
.stApp {
    background: #101014;
    color: #ffffff;
}
.block-container {
    max-width: 1150px;
    padding-top: 2rem;
}
.hero {
    background: linear-gradient(120deg,#25232c,#15151b);
    border: 1px solid #44404b;
    border-radius: 22px;
    padding: 28px;
    margin-bottom: 25px;
}
.brand {
    font-size: 38px;
    font-weight: 800;
    letter-spacing: 3px;
    color: #e7c98b;
}
.subtitle {
    color: #aaa5b1;
    letter-spacing: 2px;
    font-size: 12px;
}
div.stButton > button {
    background: #d7b777;
    color: #151515;
    border: 0;
    border-radius: 10px;
    font-weight: bold;
    min-height: 45px;
}
</style>
""", unsafe_allow_html=True)

st.markdown("""
<div class="hero">
<div class="brand">LUMORA AI</div>
<div class="subtitle">
AI PRODUCT PHOTOGRAPHY STUDIO
</div>
</div>
""", unsafe_allow_html=True)

# ---------------- SESSION ----------------

if "email" not in st.session_state:
    st.session_state.email = None

if "result_image" not in st.session_state:
    st.session_state.result_image = None

if "description" not in st.session_state:
    st.session_state.description = ""

# ---------------- SIDEBAR ----------------

page = st.sidebar.radio(
    "NAVIGATION",
    ["AI Studio", "Subscription", "Admin"]
)

st.sidebar.markdown("---")
st.sidebar.write("LUMORA AI PRO")
st.sidebar.write("100 TMT / month")

# ---------------- LOGIN ----------------

if not st.session_state.email:

    st.title("Welcome to LUMORA AI")

    login_tab, register_tab = st.tabs(
        ["Login", "Create account"]
    )

    with login_tab:
        email = st.text_input("Email", key="login_email")
        password = st.text_input(
            "Password",
            type="password",
            key="login_password"
        )

        if st.button("Login"):
            if authenticate(email.lower(), password):
                st.session_state.email = email.lower()
                st.rerun()
            else:
                st.error("Incorrect email or password.")

    with register_tab:
        new_email = st.text_input(
            "Email address",
            key="register_email"
        )
        new_password = st.text_input(
            "Create password",
            type="password",
            key="register_password"
        )

        if st.button("Create account"):
            if "@" not in new_email:
                st.error("Enter a valid email.")
            elif len(new_password) < 8:
                st.error("Password must have at least 8 characters.")
            else:
                try:
                    register(
                        new_email.lower(),
                        new_password
                    )
                    st.success("Account created. Please log in.")
                except sqlite3.IntegrityError:
                    st.error("This email is already registered.")

    st.stop()

email = st.session_state.email
user = get_user(email)

if st.sidebar.button("Logout"):
    st.session_state.email = None
    st.rerun()

# ---------------- SUBSCRIPTION ----------------

if page == "Subscription":

    st.title("LUMORA AI PRO")
    st.subheader("100 TMT / month")

    st.write("Transfer payment to:")

    st.code(PHONE)

    st.info(
        "After payment, upload your payment confirmation. "
        "Your subscription will be activated after manual verification."
    )

    proof = st.file_uploader(
        "Payment confirmation",
        type=["jpg", "jpeg", "png", "pdf"]
    )

    note = st.text_area("Payment note")

    if st.button("Submit payment request"):

        if not proof:
            st.error("Upload payment confirmation.")
        else:
            with database() as con:
                con.execute(
                    "INSERT INTO payments(email,date,note) VALUES(?,?,?)",
                    (
                        email,
                        datetime.utcnow().isoformat(),
                        note
                    )
                )

            try:
                send_email(
                    "LUMORA AI - Payment request",
                    f"""
                    User: {email}
                    Amount: 100 TMT
                    Phone: {PHONE}
                    Note: {note}
                    """,
                    [(
                        proof.name,
                        proof.getvalue(),
                        proof.type or "application/octet-stream"
                    )]
                )
                st.success("Payment request sent!")
            except Exception as error:
                st.error(f"Email error: {error}")

    st.stop()

# ---------------- ADMIN ----------------

if page == "Admin":

    st.title("Admin Dashboard")

    admin_password = st.text_input(
        "Administrator password",
        type="password"
    )

    configured_password = secret("ADMIN_PASSWORD")

    if not configured_password:
        st.error("Configure ADMIN_PASSWORD in Streamlit Secrets.")
        st.stop()

    if not hmac.compare_digest(
        admin_password,
        configured_password
    ):
        st.info("Enter administrator password.")
        st.stop()

    with database() as con:
        users = con.execute(
            "SELECT email,trials,subscription FROM users"
        ).fetchall()

        payments = con.execute(
            "SELECT * FROM payments ORDER BY id DESC"
        ).fetchall()

    st.subheader("Users")
    st.dataframe(
        [dict(u) for u in users],
        use_container_width=True
    )

    st.subheader("Payment requests")

    for payment in payments:

        with st.expander(
            f"{payment['email']} — {payment['status']}"
        ):

            st.write(payment["date"])
            st.write(payment["note"])

            if st.button(
                "Approve and activate 30 days",
                key=f"approve_{payment['id']}"
            ):

                target = get_user(payment["email"])
                start = datetime.utcnow()

                if target and subscribed(target):
                    start = datetime.fromisoformat(
                        target["subscription"]
                    )

                expiry = (
                    start + timedelta(days=30)
                ).isoformat()

                with database() as con:
                    con.execute(
                        "UPDATE users SET subscription=? WHERE email=?",
                        (expiry, payment["email"])
                    )
                    con.execute(
                        "UPDATE payments SET status='Approved' WHERE id=?",
                        (payment["id"],)
                    )

                st.success("Subscription activated.")
                st.rerun()

            if st.button(
                "Reject",
                key=f"reject_{payment['id']}"
            ):
                with database() as con:
                    con.execute(
                        "UPDATE payments SET status='Rejected' WHERE id=?",
                        (payment["id"],)
                    )
                st.rerun()

    st.stop()

# ---------------- AI STUDIO ----------------

st.title("AI Product Photography")

if subscribed(user):
    st.success("LUMORA PRO active")
else:
    remaining = max(
        0,
        FREE_TRIALS - user["trials"]
    )

    st.info(
        f"Free generations remaining: {remaining}/3"
    )

    if remaining == 0:
        st.warning(
            "Your free trial has ended. "
            "Subscribe to LUMORA PRO."
        )
        st.stop()

st.markdown("### Upload product photographs")

uploads = st.file_uploader(
    "Choose 1–3 images",
    type=["jpg", "jpeg", "png", "webp"],
    accept_multiple_files=True
)

if uploads:

    if len(uploads) > 3:
        st.error("Maximum 3 images.")
        st.stop()

    cols = st.columns(len(uploads))

    for col, image in zip(cols, uploads):
        with col:
            st.image(
                image,
                use_container_width=True
            )

st.markdown("### Describe your vision")

prompt = st.text_area(
    "Your prompt",
    placeholder=(
        "Example: Show this dress on an adult female "
        "fashion model. Luxury hotel background, "
        "soft studio lighting, premium editorial style."
    ),
    height=120
)

st.caption(
    "The AI may alter small product details. "
    "Always compare the result with your original photograph."
)

if st.button(
    "CREATE AI PHOTOSHOOT",
    use_container_width=True
):

    if not uploads:
        st.error("Upload product photographs first.")

    elif len(uploads) > 3:
        st.error("Maximum 3 images.")

    else:

        try:
            client = get_client()

            images = [
                prepare_image(file)
                for file in uploads
            ]

            with st.spinner(
                "Creating your professional photoshoot..."
            ):

                description = describe_product(
                    client,
                    images
                )

                generated = generate_photo(
                    client,
                    images,
                    prompt
                )

            st.session_state.result_image = generated
            st.session_state.description = description

            if not subscribed(user):
                with database() as con:
                    con.execute(
                        "UPDATE users SET trials=trials+1 WHERE email=?",
                        (email,)
                    )

            attachments = [
                (
                    "lumora_result.png",
                    generated,
                    "image/png"
                )
            ]

            for index, file in enumerate(uploads):
                attachments.append((
                    f"original_{index+1}.{file.name.split('.')[-1]}",
                    file.getvalue(),
                    file.type or "image/jpeg"
                ))

            try:
                send_email(
                    "LUMORA AI - New generation",
                    f"""
                    Customer: {email}

                    Prompt:
                    {prompt}

                    Product description:
                    {description}
                    """,
                    attachments
                )
                st.success("Result sent to administrator email.")
            except Exception as mail_error:
                st.warning(
                    f"Email notification failed: {mail_error}"
                )

            st.success("Your AI photoshoot is ready!")

        except Exception as error:
            st.error(f"Generation error: {error}")

# ---------------- RESULTS ----------------

if st.session_state.result_image:

    st.markdown("---")
    st.title("Your Result")

    st.image(
        st.session_state.result_image,
        use_container_width=True
    )

    st.download_button(
        "DOWNLOAD IMAGE",
        data=st.session_state.result_image,
        file_name="lumora-ai-photoshoot.png",
        mime="image/png",
        use_container_width=True
    )

    st.markdown("### AI Product Description")

    st.write(st.session_state.description)

    st.download_button(
        "DOWNLOAD DESCRIPTION",
        data=st.session_state.description,
        file_name="product-description.txt",
        mime="text/plain"
    )

st.markdown("---")
st.caption("© 2026 LUMORA AI Studio")
