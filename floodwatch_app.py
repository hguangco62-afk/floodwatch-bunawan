# FloodWatch Bunawan
# Install once:  pip install streamlit pandas altair openpyxl
# Run:           streamlit run floodwatch_app.py
import hashlib, os, sqlite3
import altair as alt
import pandas as pd
import streamlit as st

DB = "floodwatch.db"
COLS = ["date", "event", "barangay", "families", "evacuees", "center", "damage_php", "source"]
NUMS = ["families", "evacuees", "damage_php"]
st.set_page_config(page_title="FloodWatch Bunawan", page_icon="🌊", layout="wide")
st.markdown("""<style>
[data-testid="stSidebar"]{background:#173a23} [data-testid="stSidebar"] p,[data-testid="stSidebar"] span{color:#fff}
[data-testid="stSidebar"] button p{color:#173a23}
.card{padding:16px;border-radius:8px;color:#fff;text-align:center;margin-bottom:12px}
.card b{font-size:30px;display:block}</style>""", unsafe_allow_html=True)

def run(sql, args=()):
    con = sqlite3.connect(DB)
    with con:
        rows = con.execute(sql, args).fetchall()
    con.close()
    return rows

run("CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY, salt BLOB, hash BLOB, role TEXT)")
run("CREATE TABLE IF NOT EXISTS incidents(id INTEGER PRIMARY KEY, date TEXT, event TEXT, barangay TEXT,"
    "families INT, evacuees INT, center TEXT, damage_php REAL, source TEXT)")

def hashed(pw, salt):
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 100_000)

def add_user(name, pw, role):
    salt = os.urandom(16)
    run("INSERT OR REPLACE INTO users VALUES(?,?,?,?)", (name, salt, hashed(pw, salt), role))

def add_rows(df):
    for r in df[COLS].itertuples(index=False):
        run(f"INSERT INTO incidents({','.join(COLS)}) VALUES(?,?,?,?,?,?,?,?)", tuple(r))

def clean(df):
    df.columns = [str(c).strip().lower() for c in df.columns]
    missing = [c for c in COLS if c not in df.columns]
    if missing:
        raise ValueError("Missing columns: " + ", ".join(missing))
    df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
    for c in NUMS:
        df[c] = pd.to_numeric(df[c]).fillna(0)
    for c in ["event", "barangay", "center", "source"]:
        df[c] = df[c].fillna("").astype(str).str.strip()
    if df["date"].isna().any() or (df["barangay"] == "").any() or (df["source"] == "").any():
        raise ValueError("Every row needs a date, barangay and source.")
    return df

def load():
    con = sqlite3.connect(DB)
    df = pd.read_sql("SELECT * FROM incidents ORDER BY date", con)
    con.close()
    return df

# ---------- Login ----------
if "user" not in st.session_state:
    _, mid, _ = st.columns([1, 1.2, 1])
    with mid:
        st.title("🌊 FloodWatch Bunawan")
        first = not run("SELECT 1 FROM users")
        st.subheader("Create the administrator account" if first else "Log in")
        with st.form("login"):
            name = st.text_input("Username").strip()
            pw = st.text_input("Password", type="password")
            if st.form_submit_button("Create account" if first else "Log in", type="primary"):
                if first and (not name or len(pw) < 8):
                    st.error("Enter a username and a password of at least 8 characters.")
                else:
                    if first:
                        add_user(name, pw, "Administrator")
                    row = run("SELECT salt, hash, role FROM users WHERE name=?", (name,))
                    if row and hashed(pw, row[0][0]) == row[0][1]:
                        st.session_state.user = (name, row[0][2])
                        st.rerun()
                    st.error("Wrong username or password.")
    st.stop()

name, role = st.session_state.user
st.sidebar.title("FloodWatch")
st.sidebar.write(f"{name} ({role})")
pages = ["Dashboard", "Records", "Reports"] + (["Accounts"] if role == "Administrator" else [])
page = st.sidebar.radio("Menu", pages)
if st.sidebar.button("Log out"):
    del st.session_state.user
    st.rerun()
df = load()
if (df["source"] == "SAMPLE DATA").any():
    st.warning("This view includes SAMPLE DATA. These are not real Bunawan figures.")

def filtered(data):
    a, b = st.columns(2)
    brgy = a.multiselect("Barangay (blank = all)", sorted(data["barangay"].unique()))
    events = b.multiselect("Flood event (blank = all)", sorted(data["event"].unique()))
    d = pd.to_datetime(data["date"])
    period = st.date_input("Period", (d.min(), d.max()))
    if brgy:
        data = data[data["barangay"].isin(brgy)]
    if events:
        data = data[data["event"].isin(events)]
    if len(period) == 2:
        data = data[data["date"].between(str(period[0]), str(period[1]))]
    return data

if page in ("Dashboard", "Reports") and df.empty:
    st.info("No records yet. Open Records to add one, upload a file or load sample data.")

elif page == "Dashboard":
    st.header("Flood overview")
    data = filtered(df)
    cards = [("Families", data.families.sum(), "#1e69b4"), ("Evacuees", data.evacuees.sum(), "#b45f06"),
             ("Flood events", data.event.nunique(), "#c0392b"), ("Damage (₱)", data.damage_php.sum(), "#1f5428")]
    for col, (label, value, color) in zip(st.columns(4), cards):
        col.markdown(f'<div class="card" style="background:{color}"><b>{value:,.0f}</b>{label}</div>',
                     unsafe_allow_html=True)
    left, right = st.columns(2)
    left.subheader("Families per barangay")
    left.altair_chart(alt.Chart(data).mark_bar().encode(
        x=alt.X("barangay:N", title="Barangay", sort="-y"), y=alt.Y("sum(families):Q", title="Families"),
        color=alt.Color("barangay:N", legend=None)), width="stretch")
    right.subheader("Events per month")
    monthly = data.assign(month=data.date.str[:7])
    right.altair_chart(alt.Chart(monthly).mark_bar(color="#1e69b4").encode(
        x=alt.X("month:O", title="Month"), y=alt.Y("distinct(event):Q", title="Events")),
        width="stretch")
    st.subheader("Records")
    st.dataframe(data[COLS], hide_index=True, width="stretch")

elif page == "Records":
    st.header("Flood incident records")
    add, edit, up = st.tabs(["Add", "Search, edit or delete", "Upload or sample"])
    with add, st.form("add", clear_on_submit=True):
        rec = {"date": st.date_input("Date"), "event": st.text_input("Flood event"),
               "barangay": st.text_input("Barangay"), "families": st.number_input("Families", 0),
               "evacuees": st.number_input("Evacuees", 0), "center": st.text_input("Evacuation center"),
               "damage_php": st.number_input("Damage (₱)", 0.0), "source": st.text_input("Source of data")}
        if st.form_submit_button("Save record", type="primary"):
            try:
                add_rows(clean(pd.DataFrame([rec])))
                st.success("Record saved.")
                df = load()
            except ValueError as e:
                st.error(str(e))
    with edit:
        q = st.text_input("Search records")
        view = df
        if q:
            view = df[df.astype(str).apply(lambda r: q.lower() in " ".join(r).lower(), axis=1)]
        st.caption("Change any cell, or tick Delete, then save.")
        new = st.data_editor(view.assign(delete=False), hide_index=True, disabled=["id"], key="ed")
        if st.button("Save changes"):
            try:
                keep = clean(new[~new["delete"]].copy())
                for i in new[new["delete"]]["id"]:
                    run("DELETE FROM incidents WHERE id=?", (int(i),))
                for r in keep.itertuples(index=False):
                    run(f"UPDATE incidents SET {','.join(c + '=?' for c in COLS)} WHERE id=?",
                        tuple(getattr(r, c) for c in COLS) + (int(r.id),))
                st.rerun()
            except ValueError as e:
                st.error(str(e))
    with up:
        st.write("Columns needed: " + ", ".join(COLS))
        f = st.file_uploader("CSV or Excel file", type=["csv", "xlsx"])
        if f and st.button("Import file"):
            try:
                add_rows(clean(pd.read_csv(f) if f.name.lower().endswith(".csv") else pd.read_excel(f)))
                st.success("File imported.")
            except Exception as e:
                st.error(f"Could not import: {e}")
        if df.empty and st.button("Load sample data"):
            rows = [(f"2026-{m:02d}-15", f"Sample flood {n}", f"Brgy. {b}", fam, fam * 4, "Sample center",
                     fam * 1000, "SAMPLE DATA")
                    for n, m in enumerate([1, 2, 11], 1) for b, fam in zip("ABCD", [18 * n, 9 * n, 14 * n, 5 * n])]
            add_rows(pd.DataFrame(rows, columns=COLS))
            st.rerun()

elif page == "Reports":
    st.header("Summary report")
    data = filtered(df)
    high = st.number_input("Mark High at this many families", 1, value=60)
    table = data.groupby("barangay", as_index=False)[NUMS].sum()
    table["status"] = table.families.map(lambda n: "High" if n >= high else "Medium" if n >= high / 2 else "Low")
    st.dataframe(table, hide_index=True, width="stretch")
    st.download_button("Download summary (CSV)", table.to_csv(index=False), "flood_summary.csv")
    st.download_button("Download all records (CSV backup)", df[COLS].to_csv(index=False), "flood_records.csv")

elif page == "Accounts":
    st.header("Accounts")
    with st.form("user", clear_on_submit=True):
        u = st.text_input("Username").strip()
        p = st.text_input("Password", type="password")
        r = st.selectbox("Role", ["Staff", "Administrator"])
        if st.form_submit_button("Add user"):
            if not u or len(p) < 8 or run("SELECT 1 FROM users WHERE name=?", (u,)):
                st.error("Use a new username and a password of at least 8 characters.")
            else:
                add_user(u, p, r)
                st.success("User added.")
    others = [x[0] for x in run("SELECT name FROM users WHERE name<>?", (name,))]
    if others:
        gone = st.selectbox("Remove a user", others)
        if st.button("Remove user"):
            run("DELETE FROM users WHERE name=?", (gone,))
            st.rerun()
