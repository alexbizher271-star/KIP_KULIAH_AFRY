import os
import base64
import io
import json
import time
import sqlite3
import hashlib
from datetime import datetime
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from fdss_engine import load_rules, evaluate_applicant

# ==============================================================================
# KONFIGURASI HALAMAN & GAYA ANTARMUKA PROFESIONAL
# ==============================================================================
st.set_page_config(
    page_title="SPK KIP Kuliah - Universitas Lembah Dempo",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded"
)

st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');
    :root { --green:#16845B; --green-dark:#105B42; --yellow:#F4C542; --ink:#18352B; }
    html, body, [class*="css"] { font-family:'Plus Jakarta Sans',sans-serif; }
    .stApp { background:linear-gradient(145deg,#F3FAF3 0%,#FFFDF2 54%,#FFFFFF 100%); color:var(--ink); }
    [data-testid="stHeader"] { background:rgba(255,255,255,.78); }
    [data-testid="stSidebar"] { background:linear-gradient(180deg,#E7F5E9 0%,#FFF9DF 100%); border-right:1px solid #D5E8D8; }
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p { color:#244638; }
    .block-container { padding-top:1.7rem; padding-bottom:3rem; max-width:1500px; }
    .hero-header {
        background:linear-gradient(120deg,#126B4B 0%,#16845B 58%,#D5A91C 130%);
        padding:2rem 2.4rem; border-radius:22px; color:#fff; margin-bottom:1.5rem;
        border:1px solid rgba(255,255,255,.45); border-left:7px solid #F4C542;
        box-shadow:0 14px 32px rgba(22,100,70,.14);
    }
    .hero-header h1 { font-size:clamp(1.45rem,2.2vw,2rem); font-weight:800; margin:0 0 .4rem; color:#fff; line-height:1.25; }
    .hero-header p { font-size:.94rem; color:#F1FFF6; margin:0; line-height:1.6; }
    .realtime-pill { display:inline-flex; align-items:center; gap:8px; background:rgba(255,255,255,.16);
        border:1px solid rgba(255,255,255,.42); color:#FFF9D8; padding:5px 12px; border-radius:999px;
        font-size:.76rem; font-weight:700; margin-bottom:.8rem; }
    .kpi-card { background:rgba(255,255,255,.94); padding:1.25rem; border-radius:17px;
        border:1px solid #DDEBDD; box-shadow:0 6px 18px rgba(30,80,55,.06); text-align:center; }
    .kpi-card span { font-size:.78rem; font-weight:700; color:#648071; text-transform:uppercase; letter-spacing:.045em; }
    .kpi-card h2 { font-size:1.85rem; font-weight:800; margin:.25rem 0 0; color:#176747; }
    .role-badge { display:inline-block; padding:.28rem .8rem; border-radius:999px; font-size:.75rem; font-weight:800; text-transform:uppercase; }
    div[data-testid="stMetric"] { background:#fff; border:1px solid #DDEBDD; padding:14px 16px; border-radius:15px; box-shadow:0 4px 14px rgba(30,80,55,.045); }
    div[data-testid="stTabs"] button[aria-selected="true"] { color:#126B4B; border-bottom-color:#E0B52B; font-weight:700; }
    .stButton > button, .stDownloadButton > button { border-radius:11px; border:1px solid #16845B; font-weight:700; transition:.18s ease; }
    .stButton > button[kind="primary"] { background:#16845B; color:#fff; }
    .stButton > button:hover, .stDownloadButton > button:hover { border-color:#D2A91E; color:#105B42; box-shadow:0 4px 12px rgba(22,132,91,.12); }
    div[data-testid="stExpander"] { border:1px solid #DDEBDD; border-radius:13px; background:rgba(255,255,255,.8); }
    div[data-baseweb="input"] > div, div[data-baseweb="select"] > div, textarea { border-radius:10px !important; }
    [data-testid="stDataFrame"] { border:1px solid #DDEBDD; border-radius:12px; overflow:hidden; }
    hr { border-color:#DDEBDD; }
    @media (max-width:768px) {
        .block-container { padding-left:1rem; padding-right:1rem; }
        .hero-header { padding:1.4rem; border-radius:16px; }
    }
</style>
""", unsafe_allow_html=True)

# ==============================================================================
# DATABASE RELASIONAL REAL-TIME (5 TABEL + WAL MODE)
# ==============================================================================
DB_FILE = "data_kip_persisten.db"

def hash_pwd(pwd):
    return hashlib.sha256(pwd.encode("utf-8")).hexdigest()

def get_db_connection():
    conn = sqlite3.connect(DB_FILE, timeout=30, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn

def init_database():
    conn = get_db_connection()
    c = conn.cursor()

    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            nama_lengkap TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('admin', 'operator', 'pendaftar')),
            no_pendaftaran TEXT,
            created_at TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS calon_pendaftar (
            no_pendaftaran TEXT PRIMARY KEY,
            nik TEXT,
            nama_siswa TEXT NOT NULL,
            asal_sekolah TEXT,
            prodi TEXT,
            aktif_dtsen TEXT,
            desil_dtsen TEXT,
            no_kip TEXT,
            no_kks TEXT,
            pekerjaan_ayah TEXT,
            pekerjaan_ibu TEXT,
            penghasilan_ayah TEXT,
            penghasilan_ibu TEXT,
            kepemilikan_rumah TEXT,
            sumber_listrik TEXT,
            luas_tanah TEXT,
            luas_bangunan TEXT,
            sumber_air TEXT,
            mck TEXT,
            prestasi_siswa TEXT,
            jumlah_tanggungan TEXT,
            status_verifikasi TEXT DEFAULT 'Menunggu Verifikasi',
            catatan_operator TEXT DEFAULT '',
            updated_at TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS hasil_evaluasi_fdss (
            eval_id INTEGER PRIMARY KEY AUTOINCREMENT,
            no_pendaftaran TEXT UNIQUE,
            skor_pakar REAL,
            indeks_fuzzy REAL,
            kategori_keputusan TEXT,
            flag_gugur INTEGER,
            keterangan TEXT,
            rincian_json TEXT,
            evaluated_at TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS calon_penerima (
            nominasi_id INTEGER PRIMARY KEY AUTOINCREMENT,
            no_pendaftaran TEXT UNIQUE,
            nama_siswa TEXT,
            prodi TEXT,
            indeks_fuzzy REAL,
            peringkat_prodi INTEGER,
            diverifikasi_oleh TEXT,
            tanggal_nominasi TEXT,
            status_rekomendasi TEXT DEFAULT 'Direkomendasikan'
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS penetapan_final (
            sk_id INTEGER PRIMARY KEY AUTOINCREMENT,
            nomor_sk TEXT,
            no_pendaftaran TEXT UNIQUE,
            nama_siswa TEXT,
            asal_sekolah TEXT,
            prodi TEXT,
            indeks_fuzzy REAL,
            status_penetapan TEXT DEFAULT 'DITETAPKAN SEBAGAI PENERIMA KIP KULIAH',
            ditetapkan_oleh TEXT,
            tanggal_penetapan TEXT
        )
    """)

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    c.execute("INSERT OR IGNORE INTO users (username, password_hash, nama_lengkap, role, no_pendaftaran, created_at) VALUES (?, ?, ?, 'admin', NULL, ?)",
              ("admin", hash_pwd("adminunived2026"), "Administrator Utama SPK Unived", now_str))
    c.execute("INSERT OR IGNORE INTO users (username, password_hash, nama_lengkap, role, no_pendaftaran, created_at) VALUES (?, ?, ?, 'operator', NULL, ?)",
              ("operator", hash_pwd("unived2026"), "Operator Seleksi Kemahasiswaan", now_str))

    conn.commit()
    conn.close()

init_database()
cfg = load_rules("rules_config.json")

# Logo resmi Universitas Lembah Dempo (tertanam agar mudah dipindahkan/deploy)
LOGO_UNILED_B64 = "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"
LOGO_UNILED = io.BytesIO(base64.b64decode(LOGO_UNILED_B64))


# Session State Login & Real-Time Sync
if "logged_in" not in st.session_state:
    st.session_state.logged_in = False
    st.session_state.user_role = "publik"
    st.session_state.username = ""
    st.session_state.nama_lengkap = "Pengunjung Publik"
    st.session_state.no_pendaftaran = None
if "last_sync" not in st.session_state:
    st.session_state.last_sync = datetime.now().strftime("%H:%M:%S")

# ==============================================================================
# BANNER UTAMA DENGAN INDIKATOR REAL-TIME
# ==============================================================================
st.markdown(f"""
<div class="hero-header">
    <div class="realtime-pill">🟢 REAL-TIME DATABASE SYNC • Terakhir Sinkron: {datetime.now().strftime('%d %b %Y %H:%M:%S')} WIB</div>
    <h1>🎓 Sistem Pendukung Keputusan Seleksi KIP Kuliah</h1>
    <p><b>Universitas Lembah Dempo</b> • Metode <i>Fuzzy Decision Support System (FDSS)</i> & Sistem Pakar Terstruktur</p>
</div>
""", unsafe_allow_html=True)

# ==============================================================================
# SIDEBAR: NAVIGASI & KONTROL REAL-TIME
# ==============================================================================
with st.sidebar:
    st.image(LOGO_UNILED, width=150)
    st.markdown("**UNIVERSITAS LEMBAH DEMPO**")
    st.caption("Sistem Seleksi KIP Kuliah")
    if st.session_state.logged_in:
        role_color = {"admin": "#DC2626", "operator": "#2563EB", "pendaftar": "#059669"}.get(st.session_state.user_role, "#475569")
        st.markdown(f"<span class='role-badge' style='background:{role_color}; color:white;'>AKSES: {st.session_state.user_role.upper()}</span>", unsafe_allow_html=True)
        st.markdown(f"**{st.session_state.nama_lengkap}**")
        if st.button("🚪 Keluar (Logout)", use_container_width=True):
            st.session_state.logged_in = False
            st.session_state.user_role = "publik"
            st.session_state.username = ""
            st.session_state.nama_lengkap = "Pengunjung Publik"
            st.session_state.no_pendaftaran = None
            st.rerun()
    else:
        st.markdown("<span class='role-badge' style='background:#475569; color:white;'>AKSES: PUBLIKASI UMUM</span>", unsafe_allow_html=True)
        st.caption("Silakan login untuk mengakses portal Calon Pendaftar, Operator, atau Admin.")

    st.divider()
    nav_options = ["🌐 Publikasi Umum & Analitik Data"]
    if not st.session_state.logged_in:
        nav_options.append("🔐 Login / Registrasi Akun")
    elif st.session_state.user_role == "pendaftar":
        nav_options.append("🎓 Portal Calon Pendaftar KIP")
    elif st.session_state.user_role == "operator":
        nav_options.append("📋 Portal Operator Seleksi")
    elif st.session_state.user_role == "admin":
        nav_options.extend(["🛡️ Portal Administrator", "📋 Portal Operator Seleksi"])

    selected_portal = st.radio("Navigasi Antarmuka:", nav_options)

    st.divider()
    st.markdown("**⚡ Kontrol Sinkronisasi Real-Time**")
    live_auto_refresh = st.toggle("Aktifkan Auto-Refresh (Setiap 10 Detik)", value=False)
    if st.button("🔄 Sinkronkan Data Sekarang", use_container_width=True):
        st.session_state.last_sync = datetime.now().strftime("%H:%M:%S")
        st.rerun()
    st.caption(f"Engine: FDSS `v{cfg['version']}` | SQLite WAL Active")


# ==============================================================================
# PORTAL 1: PUBLIKASI UMUM & ANALITIK VISUAL MENDALAM
# ==============================================================================
if selected_portal == "🌐 Publikasi Umum & Analitik Data":
    conn = get_db_connection()
    df_pendaftar_pub = pd.read_sql_query("SELECT * FROM calon_pendaftar", conn)
    df_final_pub = pd.read_sql_query("SELECT * FROM penetapan_final ORDER BY indeks_fuzzy DESC", conn)
    conn.close()

    st.subheader("📢 Portal Informasi & Transparansi Seleksi KIP Kuliah")
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        st.markdown(f"<div class='kpi-card'><span>Total Pendaftar Masuk</span><h2>{len(df_pendaftar_pub)}</h2></div>", unsafe_allow_html=True)
    with k2:
        terverif = len(df_pendaftar_pub[df_pendaftar_pub["status_verifikasi"] == "Terverifikasi"]) if not df_pendaftar_pub.empty else 0
        st.markdown(f"<div class='kpi-card'><span>Berkas Terverifikasi</span><h2 style='color:#2563EB;'>{terverif}</h2></div>", unsafe_allow_html=True)
    with k3:
        ditetapkan = len(df_final_pub)
        st.markdown(f"<div class='kpi-card'><span>Penerima Ditetapkan SK</span><h2 style='color:#059669;'>{ditetapkan}</h2></div>", unsafe_allow_html=True)
    with k4:
        prodi_count = df_pendaftar_pub["prodi"].nunique() if not df_pendaftar_pub.empty else 0
        st.markdown(f"<div class='kpi-card'><span>Program Studi Terlibat</span><h2 style='color:#D97706;'>{prodi_count}</h2></div>", unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)
    tab_sk, tab_grafik, tab_cek = st.tabs([
        "🏆 Pengumuman Hasil Penetapan Final (SK)",
        "📊 Visualisasi & Penjelasan Detail Analisis Data",
        "🔎 Cek Status Kelulusan Cepat"
    ])

    with tab_sk:
        st.markdown("#### Daftar Resmi Penerima Bantuan Pendidikan KIP Kuliah Universitas Lembah Dempo")
        if df_final_pub.empty:
            st.info("Pengumuman penetapan final SK Rektor belum dipublikasikan oleh Administrator.")
        else:
            df_tampil_sk = df_final_pub[["nomor_sk", "no_pendaftaran", "nama_siswa", "asal_sekolah", "prodi", "indeks_fuzzy", "status_penetapan", "tanggal_penetapan"]].copy()
            df_tampil_sk.insert(0, "No", range(1, len(df_tampil_sk) + 1))
            st.dataframe(df_tampil_sk, use_container_width=True, hide_index=True)

    with tab_grafik:
        if not df_pendaftar_pub.empty:
            conn_viz = get_db_connection()
            df_viz_full = pd.read_sql_query("""
                SELECT p.no_pendaftaran, p.nama_siswa, p.prodi, p.desil_dtsen, p.aktif_dtsen,
                       p.pekerjaan_ayah, p.penghasilan_ayah, p.kepemilikan_rumah, p.jumlah_tanggungan,
                       e.skor_pakar, e.indeks_fuzzy, e.kategori_keputusan, e.keterangan
                FROM calon_pendaftar p
                LEFT JOIN hasil_evaluasi_fdss e ON p.no_pendaftaran = e.no_pendaftaran
            """, conn_viz)
            conn_viz.close()

            st.markdown("#### 📈 Analitik Visual & Penjelasan Akademik Mendalam Metode FDSS")
            st.info("Setiap grafik dilengkapi **Interpretasi Statistik & Akademik Otomatis** yang diperbarui secara real-time mengikuti data terbaru yang masuk ke database.")

            total_n = len(df_viz_full)
            prodi_counts = df_viz_full["prodi"].value_counts()
            top_prodi = prodi_counts.index[0] if not prodi_counts.empty else "-"
            top_prodi_pct = round((prodi_counts.iloc[0] / total_n) * 100, 1) if not prodi_counts.empty else 0

            desil_counts = df_viz_full["desil_dtsen"].value_counts()
            top_desil = desil_counts.index[0] if not desil_counts.empty else "-"
            gugur_desil_n = len(df_viz_full[df_viz_full["kategori_keputusan"] == "TIDAK MEMENUHI SYARAT"])

            mean_fuzzy = round(df_viz_full["indeks_fuzzy"].mean(), 4)
            median_fuzzy = round(df_viz_full["indeks_fuzzy"].median(), 4)
            std_fuzzy = round(df_viz_full["indeks_fuzzy"].std(), 4) if total_n > 1 else 0.0
            layak_total = len(df_viz_full[df_viz_full["kategori_keputusan"].isin(["SANGAT LAYAK", "LAYAK"])])
            layak_pct = round((layak_total / total_n) * 100, 1)

            c_g1, c_g2 = st.columns(2)
            with c_g1:
                fig_prodi = px.pie(
                    df_viz_full, names="prodi", hole=0.48,
                    title="1. Proporsi Pendaftar Berdasarkan Program Studi",
                    color_discrete_sequence=px.colors.qualitative.Bold
                )
                fig_prodi.update_traces(textposition="inside", textinfo="percent+label")
                st.plotly_chart(fig_prodi, use_container_width=True)
                with st.expander("📖 Penjelasan Detail Grafik 1 (Sebaran Program Studi)", expanded=True):
                    st.markdown(f"""
                    * **Temuan Utama:** Dari total **{total_n} pendaftar**, Program Studi **{top_prodi}** memiliki konsentrasi peminat tertinggi sebesar **{prodi_counts.iloc[0]} mahasiswa ({top_prodi_pct}%)**.
                    * **Implikasi Alokasi Kuota:** Distribusi ini menjadi dasar pertimbangan bagi Wakil Rektor Bidang Kemahasiswaan dan Admin Seleksi dalam memproporsikan kuota penetapan final agar merata di seluruh program studi Universitas Lembah Dempo.
                    """)

            with c_g2:
                fig_desil = px.bar(
                    df_viz_full["desil_dtsen"].value_counts().reset_index(),
                    x="desil_dtsen", y="count", color="desil_dtsen", text_auto=True,
                    title="2. Sebaran Pendaftar Berdasarkan Kategori Desil DTSEN",
                    labels={"desil_dtsen": "Kategori Desil", "count": "Jumlah Mahasiswa"},
                    color_discrete_sequence=px.colors.sequential.Viridis
                )
                fig_desil.update_layout(showlegend=False)
                st.plotly_chart(fig_desil, use_container_width=True)
                with st.expander("📖 Penjelasan Detail Grafik 2 (Stratifikasi Desil DTSEN)", expanded=True):
                    st.markdown(f"""
                    * **Dominasi Stratifikasi:** Kelompok terbanyak berada pada kategori **{top_desil}** ({desil_counts.iloc[0]} pendaftar).
                    * **Filter Ketat Sistem Pakar:** Terdeteksi sebanyak **{gugur_desil_n} pendaftar** berada pada **Desil 5–10** yang secara otomatis diberikan status *Tidak Memenuhi Syarat (Gugur Mutlak)* sesuai regulasi prioritas kemiskinan ekstrem/rentan miskin.
                    """)

            c_g3, c_g4 = st.columns(2)
            with c_g3:
                fig_hist = px.histogram(
                    df_viz_full, x="indeks_fuzzy", color="kategori_keputusan", nbins=20,
                    title="3. Distribusi Indeks Kelayakan Fuzzy & Ambang Keputusan",
                    labels={"indeks_fuzzy": "Indeks Kelayakan Fuzzy (0.00 - 1.00)", "count": "Frekuensi"},
                    color_discrete_sequence=px.colors.qualitative.Prism
                )
                fig_hist.add_vline(x=cfg["fuzzy_membership"]["layak_min"], line_dash="dash", line_color="#DC2626", annotation_text="Batas Layak")
                fig_hist.add_vline(x=cfg["fuzzy_membership"]["sangat_layak_min"], line_dash="dot", line_color="#059669", annotation_text="Sangat Layak")
                st.plotly_chart(fig_hist, use_container_width=True)
                with st.expander("📖 Penjelasan Detail Grafik 3 (Statistik Defuzzifikasi)", expanded=True):
                    st.markdown(f"""
                    * **Ukuran Pemusatan & Sebaran:** Nilai rata-rata (*Mean*) Indeks Kelayakan Fuzzy seluruh pendaftar adalah **{mean_fuzzy}** dengan nilai tengah (*Median*) **{median_fuzzy}** dan simpangan baku (*Std. Dev*) **{std_fuzzy}**.
                    * **Tingkat Kelayakan:** Sebanyak **{layak_total} mahasiswa ({layak_pct}%)** melampaui garis ambang batas minimal kelayakan (`μ ≥ {cfg['fuzzy_membership']['layak_min']}`), sedangkan pendaftar dengan indeks `0.00` merupakan kelompok yang tereliminasi pada tahap *crisp filtering* (Desil 5–10).
                    """)

            with c_g4:
                fig_sun = px.sunburst(
                    df_viz_full.fillna("Tidak Diketahui"),
                    path=["prodi", "kategori_keputusan", "desil_dtsen"],
                    title="4. Hirarki Pemetaan Prodi → Keputusan FDSS → Desil DTSEN",
                    color="indeks_fuzzy",
                    color_continuous_scale="RdYlGn"
                )
                st.plotly_chart(fig_sun, use_container_width=True)
                with st.expander("📖 Penjelasan Detail Grafik 4 (Audit Multi-Level Hierarki)", expanded=True):
                    st.markdown("""
                    * **Cara Membaca Diagram Sunburst:** Lingkaran terdalam merepresentasikan **Program Studi**, cincin tengah menunjukkan **Hasil Keputusan FDSS**, dan cincin terluar memvalidasi **Komposisi Desil DTSEN**.
                    * **Transparansi Keputusan:** Warna **hijau tua** menandakan konsentrasi kandidat dengan indeks kelayakan mendekati `1.00` (Desil 1–2 dengan kepemilikan KIP/KKS aktif), memastikan tidak ada anomali kelulusan pada desil tinggi.
                    """)

            c_g5, c_g6 = st.columns(2)
            with c_g5:
                fig_box = px.box(
                    df_viz_full, x="desil_dtsen", y="skor_pakar", color="desil_dtsen", points="all",
                    title="5. Analisis Sebaran & Outlier Skor Pakar per Kelompok Desil",
                    labels={"desil_dtsen": "Kelompok Desil DTSEN", "skor_pakar": "Total Skor Pakar (Poin)"}
                )
                fig_box.update_layout(showlegend=False)
                st.plotly_chart(fig_box, use_container_width=True)
                with st.expander("📖 Penjelasan Detail Grafik 5 (Analisis Box-Plot & Variansi)", expanded=True):
                    st.markdown("""
                    * **Daya Pembeda (*Discriminatory Power*):** Diagram *Box-Plot* membuktikan adanya pemisahan klaster skor yang tegas antar-Desil berkat suntikan bobot khusus (`Desil 1 = +150`, `Desil 2 = +100`, `Desil 3 = +70`, `Desil 4 = +30`).
                    * **Peran Variabel Pendukung:** Titik-titik *outlier* atas di dalam satu kelompok Desil yang sama menunjukkan pendaftar yang memiliki akumulasi skor tinggi dari variabel sekunder (kepemilikan KIP/KKS, penghasilan orang tua nol, serta kondisi rumah menumpang/sanitasi berbagi).
                    """)

            with c_g6:
                fig_mf = go.Figure()
                fig_mf.add_trace(go.Scatter(x=[0, 0.25, 0.40, 0.45], y=[1, 1, 0, 0], mode="lines", name="Kurang Layak", fill="tozeroy"))
                fig_mf.add_trace(go.Scatter(x=[0.35, 0.45, 0.55, 0.60], y=[0, 1, 1, 0], mode="lines", name="Dipertimbangkan", fill="tozeroy"))
                fig_mf.add_trace(go.Scatter(x=[0.50, 0.60, 0.75, 0.80], y=[0, 1, 1, 0], mode="lines", name="Layak", fill="tozeroy"))
                fig_mf.add_trace(go.Scatter(x=[0.70, 0.80, 1.0, 1.0], y=[0, 1, 1, 1], mode="lines", name="Sangat Layak", fill="tozeroy"))
                fig_mf.update_layout(
                    title="6. Kurva Derajat Keanggotaan Himpunan Fuzzy (Membership Function)",
                    xaxis_title="Domain Indeks Kelayakan (μ)",
                    yaxis_title="Derajat Keanggotaan [0, 1]",
                    legend=dict(orientation="h", y=-0.25)
                )
                st.plotly_chart(fig_mf, use_container_width=True)
                with st.expander("📖 Penjelasan Detail Grafik 6 (Model Matematis Fuzzy)", expanded=True):
                    st.markdown("""
                    * **Representasi Kurva Trapesium & Bahu:** Grafik ini memodelkan fungsi keanggotaan $\mu(x)$ yang mentransformasikan skor pakar (*crisp*) menjadi derajat keanggotaan linguistik pada rentang $[0, 1]$.
                    * **Zona Transisi (*Overlapping Region*):** Area perpotongan antar-kurva menangani ketidakpastian (*ambiguity*) pada batas nilai antar-kriteria sosial ekonomi, sehingga keputusan sistem lebih fleksibel dan adil dibandingkan sistem *cut-off* biner konvensional.
                    """)

            c_g7, c_g8 = st.columns(2)
            with c_g7:
                df_cross = df_viz_full.groupby(["penghasilan_ayah", "kategori_keputusan"]).size().reset_index(name="jumlah")
                fig_stack = px.bar(
                    df_cross, x="penghasilan_ayah", y="jumlah", color="kategori_keputusan", barmode="stack",
                    title="7. Analisis Komposisi Tingkat Penghasilan Ayah vs Keputusan FDSS",
                    labels={"penghasilan_ayah": "Kategori Penghasilan Ayah", "jumlah": "Jumlah Pendaftar"}
                )
                st.plotly_chart(fig_stack, use_container_width=True)
                with st.expander("📖 Penjelasan Detail Grafik 7 (Validasi Sensitivitas Ekonomi)", expanded=True):
                    st.markdown("""
                    * **Korelasi Tingkat Pendapatan:** Pendaftar dengan kategori orang tua *Tidak Berpenghasilan* atau *< Rp 1.000.000/bulan* mendominasi proporsi kategori **Sangat Layak** dan **Layak**.
                    * **Konsistensi Keadilan:** Sebaliknya, kelompok dengan penghasilan di atas Rp 2.500.000/bulan cenderung tergeser ke kategori *Dipertimbangkan* atau *Kurang Layak* kecuali memiliki faktor pemberat ekstrem (jumlah tanggungan > 6 jiwa atau tercatat aktif pada Desil 1 DTSEN).
                    """)

            with c_g8:
                fig_scatter = px.scatter(
                    df_viz_full, x="skor_pakar", y="indeks_fuzzy", color="kategori_keputusan",
                    size="skor_pakar", hover_data=["nama_siswa", "prodi", "desil_dtsen"],
                    title="8. Pemetaan Korelasi Skor Pakar (Crisp) vs Indeks Defuzzifikasi",
                    labels={"skor_pakar": "Total Skor Pakar (Poin)", "indeks_fuzzy": "Indeks Kelayakan Fuzzy"}
                )
                st.plotly_chart(fig_scatter, use_container_width=True)
                with st.expander("📖 Penjelasan Detail Grafik 8 (Verifikasi Linieritas & Veto Rule)", expanded=True):
                    st.markdown("""
                    * **Hubungan Monotonik Positif:** Untuk seluruh kandidat yang lolos validasi Desil (Desil 1–4), kenaikan total *Skor Pakar* berbanding lurus secara linier terhadap peningkatan *Indeks Kelayakan Fuzzy*.
                    * **Deteksi Anomali Veto Rule:** Titik-titik yang berada pada sumbu dasar (`Indeks Fuzzy = 0.00`) meskipun memiliki *Skor Pakar* di atas 200 poin merupakan bukti bekerjanya **Aturan Veto Mutlak** terhadap pendaftar Desil 5–10.
                    """)
        else:
            st.warning("Data pendaftar masih kosong.")

    with tab_cek:
        cari_no = st.text_input("Masukkan Nomor Pendaftaran KIP Anda:", placeholder="Contoh: KIP2026-0001")
        if st.button("🔍 Periksa Status Seleksi"):
            conn = get_db_connection()
            df_cek = pd.read_sql_query("""
                SELECT p.no_pendaftaran, p.nama_siswa, p.prodi, p.status_verifikasi,
                       e.skor_pakar, e.indeks_fuzzy, e.kategori_keputusan,
                       f.status_penetapan, f.nomor_sk
                FROM calon_pendaftar p
                LEFT JOIN hasil_evaluasi_fdss e ON p.no_pendaftaran = e.no_pendaftaran
                LEFT JOIN penetapan_final f ON p.no_pendaftaran = f.no_pendaftaran
                WHERE p.no_pendaftaran = ?
            """, conn, params=(cari_no.strip(),))
            conn.close()

            if df_cek.empty:
                st.error("Nomor pendaftaran tidak ditemukan dalam database.")
            else:
                r = df_cek.iloc[0]
                st.success(f"Ditemukan: **{r['nama_siswa']}** ({r['prodi']})")
                c_s1, c_s2, c_s3 = st.columns(3)
                c_s1.metric("Status Verifikasi Berkas", r["status_verifikasi"])
                c_s2.metric("Indeks Kelayakan FDSS", f"{r['indeks_fuzzy']} ({r['kategori_keputusan']})")
                c_s3.metric("Status Penetapan Final", r["status_penetapan"] if pd.notna(r["status_penetapan"]) else "Dalam Proses Seleksi")


# ==============================================================================
# PORTAL 2: LOGIN & REGISTRASI AKUN
# ==============================================================================
elif selected_portal == "🔐 Login / Registrasi Akun":
    col_l1, col_l2 = st.columns(2)
    with col_l1:
        st.subheader("🔑 Masuk ke Sistem")
        with st.form("form_login_sistem"):
            in_user = st.text_input("Username / Nomor Pendaftaran")
            in_pass = st.text_input("Password", type="password")
            btn_login = st.form_submit_button("Masuk Sekarang", use_container_width=True)

        if btn_login:
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute("SELECT username, nama_lengkap, role, no_pendaftaran FROM users WHERE username = ? AND password_hash = ?",
                        (in_user.strip(), hash_pwd(in_pass)))
            user_row = cur.fetchone()
            conn.close()

            if user_row:
                st.session_state.logged_in = True
                st.session_state.username = user_row[0]
                st.session_state.nama_lengkap = user_row[1]
                st.session_state.user_role = user_row[2]
                st.session_state.no_pendaftaran = user_row[3]
                st.rerun()
            else:
                st.error("Username atau password salah.")

    with col_l2:
        st.subheader("📝 Buat Akun Calon Pendaftar Baru")
        with st.form("form_registrasi_pendaftar"):
            reg_nama = st.text_input("Nama Lengkap Sesuai Ijazah/KTP")
            reg_nik = st.text_input("NIK (16 Digit)")
            reg_pass = st.text_input("Buat Password Akun", type="password")
            btn_reg = st.form_submit_button("Daftar & Dapatkan Nomor Pendaftaran", use_container_width=True)

        if btn_reg:
            if not reg_nama.strip() or not reg_pass.strip():
                st.error("Nama lengkap dan password wajib diisi.")
            else:
                conn = get_db_connection()
                cur = conn.cursor()
                cur.execute("SELECT COUNT(*) FROM calon_pendaftar")
                urut = cur.fetchone()[0] + 1
                no_pend_baru = f"KIP2026-{str(urut).zfill(4)}"
                now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

                cur.execute("""
                    INSERT INTO users (username, password_hash, nama_lengkap, role, no_pendaftaran, created_at)
                    VALUES (?, ?, ?, 'pendaftar', ?, ?)
                """, (no_pend_baru, hash_pwd(reg_pass), reg_nama.strip(), no_pend_baru, now_str))

                cur.execute("""
                    INSERT INTO calon_pendaftar (no_pendaftaran, nik, nama_siswa, status_verifikasi, updated_at)
                    VALUES (?, ?, ?, 'Belum Melengkapi Biodata', ?)
                """, (no_pend_baru, reg_nik.strip(), reg_nama.strip(), now_str))

                conn.commit()
                conn.close()
                st.success(f"Registrasi berhasil! Nomor Pendaftaran (Username) Anda: **{no_pend_baru}**. Silakan login di panel sebelah kiri.")


# ==============================================================================
# PORTAL 3: KHUSUS CALON PENDAFTAR KIP KULIAH
# ==============================================================================
elif selected_portal == "🎓 Portal Calon Pendaftar KIP":
    no_pend = st.session_state.no_pendaftaran
    st.subheader(f"🎓 Portal Mahasiswa Calon Penerima KIP Kuliah • ID: `{no_pend}`")

    conn = get_db_connection()
    df_me = pd.read_sql_query("SELECT * FROM calon_pendaftar WHERE no_pendaftaran = ?", conn, params=(no_pend,))
    df_eval_me = pd.read_sql_query("SELECT * FROM hasil_evaluasi_fdss WHERE no_pendaftaran = ?", conn, params=(no_pend,))
    df_sk_me = pd.read_sql_query("SELECT * FROM penetapan_final WHERE no_pendaftaran = ?", conn, params=(no_pend,))
    conn.close()

    me = df_me.iloc[0] if not df_me.empty else {}

    tab_biodata, tab_hasil_saya = st.tabs(["📝 Lengkapi / Perbarui Formulir KIP Kuliah", "📊 Hasil Evaluasi FDSS & Status SK Saya"])

    with tab_biodata:
        with st.form("form_lengkapi_kip"):
            c1, c2, c3 = st.columns(3)
            with c1:
                nama_s = st.text_input("Nama Lengkap", value=me.get("nama_siswa", st.session_state.nama_lengkap))
                nik_s = st.text_input("NIK", value=str(me.get("nik") or ""))
                sekolah_s = st.text_input("Asal Sekolah", value=str(me.get("asal_sekolah") or ""))
                prodi_s = st.selectbox("Pilihan Program Studi", ["Informatika", "Sistem Informasi", "Manajemen", "Akuntansi", "Bisnis Digital"])
                dtsen_s = st.selectbox("Status Aktif DTSEN", ["Aktif", "Tidak Aktif"])
                desil_s = st.selectbox("Desil DTSEN", ["Desil 1", "Desil 2", "Desil 3", "Desil 4", "Desil 5", "Desil 6", "Desil 7", "Desil 8", "Desil 9", "Desil 10", "Tidak Terdaftar"])
                kip_s = st.text_input("No. KIP (Isi '-' jika tidak ada)", value=str(me.get("no_kip") or "-"))
                kks_s = st.text_input("No. KKS (Isi '-' jika tidak ada)", value=str(me.get("no_kks") or "-"))

            with c2:
                pk_list = [
                    "Belum / Tidak Bekerja", "Ibu Rumah Tangga", "Buruh Harian Lepas", "Buruh Tani / Perkebunan",
                    "Buruh Nelayan / Perikanan", "Buruh Peternakan", "Pembantu Rumah Tangga",
                    "Tukang Gigi", "Tabib", "Paraji", "Mekanik", "Sopir", "Tukang Listrik", "Tukang Batu",
                    "Tukang Kayu", "Tukang Las / Pandai Besi", "Tukang Sol Sepatu", "Tukang Jahit",
                    "Tukang Cukur", "Penata Rambut", "Penata Rias", "Penata Busana", "Seniman",
                    "Ustadz / Mubaligh", "Perdagangan", "Pedagang", "Petani / Pekebun", "Peternak",
                    "Nelayan / Perikanan", "Industri", "Konstruksi", "Transportasi", "Guru", "Perawat",
                    "Bidan", "Karyawan Swasta", "Karyawan Honorer", "Tenaga Tata Usaha", "Operator",
                    "Wartawan", "Pensiunan"
                ]
                pk_ayah = st.selectbox("Pekerjaan Ayah", [p for p in pk_list if p != "Ibu Rumah Tangga"])
                pk_ibu = st.selectbox("Pekerjaan Ibu", pk_list)
                ph_opts = [
                    "Tidak Berpenghasilan", "< Rp 1.000.000 / bulan",
                    "Rp 1.000.000 – Rp 2.500.000 / bulan", "Rp 2.500.001 – Rp 4.000.000 / bulan",
                    "> Rp 4.000.000 / bulan"
                ]
                ph_ayah = st.selectbox("Tingkat Penghasilan Ayah", ph_opts)
                ph_ibu = st.selectbox("Tingkat Penghasilan Ibu", ph_opts)
                tanggungan_s = st.selectbox("Jumlah Tanggungan", [">6", "5", "4", "3", "2", "1"])
                prestasi_s = st.selectbox("Prestasi Siswa", ["Tingkat Nasional", "Tingkat Provinsi", "Tingkat Kabupaten/Kota", "Tingkat Sekolah", "Tidak Ada Prestasi"])

            with c3:
                rumah_s = st.selectbox("Kepemilikan Rumah", ["Bebas Sewa / Menumpang", "Kontrak / Sewa", "Milik Sendiri", "Rumah Dinas"])
                listrik_s = st.selectbox("Sumber Listrik", ["Tidak Ada Listrik", "Menumpang (Sambungan dari pihak lain)", "Genset / Mandiri", "PLN"])
                tanah_s = st.selectbox("Luas Tanah", ["Tidak Memiliki Tanah (0 M2)", "Sangat Sempit / Padat (< 50 M2)", "Sederhana / Standar Subsidi (50-100 M2)", "Menengah Luas (101-200 M2)", "Sangat Luas (> 200 M2)"])
                bangunan_s = st.selectbox("Sumber / Luas Bangunan", ["Sangat Sempit / Hunian Darurat (< 21 M2)", "Kecil / Standar MBR (21 - 36 M2)", "Sederhana Menengah (37-60 M2)", "Menengah Luas (61-100 M2)", "Besar (> 100 M2)"])
                air_s = st.selectbox("Sumber Air", ["Mata Air", "Sungai / Danau / Waduk", "Air Hujan", "Sumur Gali Terlindung", "Sumur Gali Tidak Terlindung", "Sumur Bor / Pompa Listrik", "Air Isi Ulang (Depot)", "Air Kemasan Bermerek", "Leding / PDAM"])
                mck_s = st.selectbox("MCK", ["Berbagi Pakai", "Kepemilikan Sendiri Diluar", "Kepemilikan Sendiri Didalam"])

            btn_simpan_mhs = st.form_submit_button("💾 Simpan Data & Hitung Kelayakan FDSS Secara Real-Time", use_container_width=True)

        if btn_simpan_mhs:
            payload = {
                "Aktif DTSEN": dtsen_s, "Desil DTSEN": desil_s, "No. KIP": kip_s, "No. KKS": kks_s,
                "Pekerjaan Ayah": pk_ayah, "Pekerjaan Ibu": pk_ibu,
                "Penghasilan Ayah": ph_ayah, "Penghasilan Ibu": ph_ibu,
                "Kepemilikan Rumah": rumah_s, "Sumber Listrik": listrik_s,
                "Luas Tanah": tanah_s, "Luas Bangunan": bangunan_s,
                "Sumber Air": air_s, "MCK": mck_s,
                "Prestasi Siswa": prestasi_s, "Jumlah Tanggungan": tanggungan_s
            }
            res = evaluate_applicant(payload, cfg)
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            conn = get_db_connection()
            conn.execute("""
                INSERT OR REPLACE INTO calon_pendaftar (
                    no_pendaftaran, nik, nama_siswa, asal_sekolah, prodi, aktif_dtsen, desil_dtsen,
                    no_kip, no_kks, pekerjaan_ayah, pekerjaan_ibu, penghasilan_ayah, penghasilan_ibu,
                    kepemilikan_rumah, sumber_listrik, luas_tanah, luas_bangunan, sumber_air, mck,
                    prestasi_siswa, jumlah_tanggungan, status_verifikasi, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Menunggu Verifikasi', ?)
            """, (
                no_pend, nik_s, nama_s, sekolah_s, prodi_s, dtsen_s, desil_s, kip_s, kks_s,
                pk_ayah, pk_ibu, ph_ayah, ph_ibu, rumah_s, listrik_s, tanah_s, bangunan_s,
                air_s, mck_s, prestasi_s, tanggungan_s, now_str
            ))
            conn.execute("""
                INSERT OR REPLACE INTO hasil_evaluasi_fdss (
                    no_pendaftaran, skor_pakar, indeks_fuzzy, kategori_keputusan,
                    flag_gugur, keterangan, rincian_json, evaluated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                no_pend, res["Skor_Pakar"], res["Indeks_Fuzzy"], res["Kategori_Keputusan"],
                1 if res["Flag_Gugur"] else 0, res["Keterangan"], json.dumps(res["Detail_Poin"]), now_str
            ))
            conn.commit()
            conn.close()
            st.success("Data pendaftaran Anda telah tersimpan secara real-time di database dan dievaluasi oleh mesin FDSS!")
            st.rerun()

    with tab_hasil_saya:
        if df_eval_me.empty:
            st.info("Anda belum melengkapi biodata pengajuan KIP Kuliah.")
        else:
            ev = df_eval_me.iloc[0]
            col_m1, col_m2 = st.columns([1, 1.3])
            with col_m1:
                fig_gauge = go.Figure(go.Indicator(
                    mode="gauge+number",
                    value=float(ev["indeks_fuzzy"]),
                    domain={"x": [0, 1], "y": [0, 1]},
                    title={"text": f"Indeks Fuzzy ({ev['kategori_keputusan']})"},
                    gauge={
                        "axis": {"range": [0, 1]},
                        "bar": {"color": "#1E3E62"},
                        "steps": [
                            {"range": [0, 0.40], "color": "#FEE2E2"},
                            {"range": [0.40, 0.55], "color": "#FEF3C7"},
                            {"range": [0.55, 0.75], "color": "#DBEAFE"},
                            {"range": [0.75, 1.0], "color": "#D1FAE5"}
                        ]
                    }
                ))
                fig_gauge.update_layout(height=300, margin=dict(t=40, b=10))
                st.plotly_chart(fig_gauge, use_container_width=True)
                st.metric("Skor Pakar Total", f"{ev['skor_pakar']} Poin")
                st.info(f"**Status Verifikasi Operator:** {me.get('status_verifikasi', '-')}")

            with col_m2:
                rincian = json.loads(ev["rincian_json"])
                df_rad = pd.DataFrame({"Kriteria": list(rincian.keys()), "Poin": list(rincian.values())})
                fig_rad = px.line_polar(df_rad, r="Poin", theta="Kriteria", line_close=True, title="Profil Kontribusi Kriteria Anda")
                fig_rad.update_traces(fill="toself", line_color="#059669")
                fig_rad.update_layout(height=320)
                st.plotly_chart(fig_rad, use_container_width=True)

                dim_tertinggi = max(rincian, key=rincian.get) if rincian else "-"
                st.info(f"💡 **Diagnosis Otomatis Profil Anda:** Kontribusi bobot terbesar pada evaluasi Anda berasal dari dimensi **{dim_tertinggi}** ({rincian.get(dim_tertinggi, 0)} poin). Status validasi akhir: *{ev['keterangan']}*.")

            if not df_sk_me.empty:
                st.success(f"🎉 SELAMAT! Anda telah ditetapkan dalam SK Final Nomor **{df_sk_me.iloc[0]['nomor_sk']}** sebagai Penerima KIP Kuliah Universitas Lembah Dempo.")


# ==============================================================================
# PORTAL 4: KHUSUS OPERATOR SELEKSI
# ==============================================================================
elif selected_portal == "📋 Portal Operator Seleksi":
    st.subheader("📋 Portal Operator Verifikasi & Seleksi KIP Kuliah")
    tab_op1, tab_op2, tab_op3 = st.tabs([
        "✅ Verifikasi Berkas & Nominasi Calon Penerima",
        "📂 Import Massal Data Pendaftar (Excel)",
        "🏅 Daftar Calon Penerima Terverifikasi"
    ])

    with tab_op1:
        conn = get_db_connection()
        df_all_op = pd.read_sql_query("""
            SELECT p.no_pendaftaran, p.nama_siswa, p.asal_sekolah, p.prodi, p.desil_dtsen,
                   p.status_verifikasi, e.skor_pakar, e.indeks_fuzzy, e.kategori_keputusan, e.flag_gugur
            FROM calon_pendaftar p
            LEFT JOIN hasil_evaluasi_fdss e ON p.no_pendaftaran = e.no_pendaftaran
            ORDER BY e.flag_gugur ASC, e.indeks_fuzzy DESC
        """, conn)
        conn.close()

        st.dataframe(df_all_op, use_container_width=True, hide_index=True)

        if not df_all_op.empty:
            st.markdown("#### Form Verifikasi & Nominasi Kandidat")
            c_op1, c_op2, c_op3 = st.columns([1.2, 1, 1.5])
            with c_op1:
                pilih_id = st.selectbox("Pilih Nomor Pendaftaran:", df_all_op["no_pendaftaran"].tolist())
            with c_op2:
                status_v = st.selectbox("Keputusan Verifikasi:", ["Terverifikasi", "Berkas Tidak Valid", "Menunggu Verifikasi"])
            with c_op3:
                catatan_v = st.text_input("Catatan Verifikasi Lapangan/Berkas:", value="Dokumen fisik & DTSEN sesuai")

            if st.button("💾 Simpan Verifikasi & Masukkan ke Calon Penerima", use_container_width=True):
                row_sel = df_all_op[df_all_op["no_pendaftaran"] == pilih_id].iloc[0]
                now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                conn = get_db_connection()
                conn.execute("UPDATE calon_pendaftar SET status_verifikasi = ?, catatan_operator = ?, updated_at = ? WHERE no_pendaftaran = ?",
                             (status_v, catatan_v, now_str, pilih_id))

                if status_v == "Terverifikasi" and row_sel["flag_gugur"] == 0:
                    conn.execute("""
                        INSERT OR REPLACE INTO calon_penerima (
                            no_pendaftaran, nama_siswa, prodi, indeks_fuzzy, peringkat_prodi,
                            diverifikasi_oleh, tanggal_nominasi, status_rekomendasi
                        ) VALUES (?, ?, ?, ?, 1, ?, ?, 'Direkomendasikan')
                    """, (pilih_id, row_sel["nama_siswa"], row_sel["prodi"], float(row_sel["indeks_fuzzy"]), st.session_state.username, now_str))
                else:
                    conn.execute("DELETE FROM calon_penerima WHERE no_pendaftaran = ?", (pilih_id,))

                conn.commit()
                conn.close()
                st.success(f"Status verifikasi untuk {pilih_id} berhasil diperbarui secara real-time!")
                st.rerun()

    with tab_op2:
        up_file = st.file_uploader("Unggah File Excel Pendaftar (.xlsx)", type=["xlsx"])
        if up_file and st.button("🚀 Proses & Simpan Massal ke Database"):
            df_u = pd.read_excel(up_file)
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM calon_pendaftar")
            base_idx = cur.fetchone()[0]

            for i, r in df_u.iterrows():
                no_p = str(r.get("No_Pendaftaran", f"KIP2026-{str(base_idx + i + 1).zfill(4)}"))
                res = evaluate_applicant(r, cfg)
                col_b = "Luas Bangunan" if "Luas Bangunan" in r else "Sumber Bangunan"
                cur.execute("""
                    INSERT OR REPLACE INTO calon_pendaftar (
                        no_pendaftaran, nik, nama_siswa, asal_sekolah, prodi, aktif_dtsen, desil_dtsen,
                        no_kip, no_kks, pekerjaan_ayah, pekerjaan_ibu, penghasilan_ayah, penghasilan_ibu,
                        kepemilikan_rumah, sumber_listrik, luas_tanah, luas_bangunan, sumber_air, mck,
                        prestasi_siswa, jumlah_tanggungan, status_verifikasi, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Menunggu Verifikasi', ?)
                """, (
                    no_p, str(r.get("NIK", "-")), str(r.get("Nama Siswa", "-")), str(r.get("Asal Sekolah", "-")),
                    str(r.get("Pilihan Prodi 1", "-")), str(r.get("Aktif DTSEN", "-")), str(r.get("Desil DTSEN", "-")),
                    str(r.get("No. KIP", "-")), str(r.get("No. KKS", "-")), str(r.get("Pekerjaan Ayah", "-")),
                    str(r.get("Pekerjaan Ibu", "-")), str(r.get("Penghasilan Ayah", "-")), str(r.get("Penghasilan Ibu", "-")),
                    str(r.get("Kepemilikan Rumah", "-")), str(r.get("Sumber Listrik", "-")), str(r.get("Luas Tanah", "-")),
                    str(r.get(col_b, "-")), str(r.get("Sumber Air", "-")), str(r.get("MCK", "-")),
                    str(r.get("Prestasi Siswa", "-")), str(r.get("Jumlah Tanggungan", "-")), now_str
                ))
                cur.execute("""
                    INSERT OR REPLACE INTO hasil_evaluasi_fdss (
                        no_pendaftaran, skor_pakar, indeks_fuzzy, kategori_keputusan,
                        flag_gugur, keterangan, rincian_json, evaluated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    no_p, res["Skor_Pakar"], res["Indeks_Fuzzy"], res["Kategori_Keputusan"],
                    1 if res["Flag_Gugur"] else 0, res["Keterangan"], json.dumps(res["Detail_Poin"]), now_str
                ))
            conn.commit()
            conn.close()
            st.success(f"Berhasil memproses {len(df_u)} pendaftar baru secara real-time!")
            st.rerun()

    with tab_op3:
        conn = get_db_connection()
        df_nom = pd.read_sql_query("SELECT * FROM calon_penerima ORDER BY indeks_fuzzy DESC", conn)
        conn.close()
        st.dataframe(df_nom, use_container_width=True, hide_index=True)

        if not df_nom.empty:
            fig_rank = px.bar(
                df_nom.head(20), x="indeks_fuzzy", y="nama_siswa", color="prodi", orientation="h",
                title="Top 20 Peringkat Kandidat Terverifikasi Berdasarkan Indeks Fuzzy",
                labels={"indeks_fuzzy": "Indeks Kelayakan Fuzzy", "nama_siswa": "Nama Kandidat"}
            )
            fig_rank.update_layout(yaxis=dict(autorange="reversed"), height=480)
            st.plotly_chart(fig_rank, use_container_width=True)


# ==============================================================================
# PORTAL 5: KHUSUS ADMINISTRATOR SISTEM
# ==============================================================================
elif selected_portal == "🛡️ Portal Administrator":
    st.subheader("🛡️ Portal Administrator Utama & Penetapan Final SK")
    tab_adm1, tab_adm2, tab_adm3, tab_adm4 = st.tabs([
        "📜 Penetapan Final Seleksi (SK Penerima)",
        "👥 Manajemen Akun (Admin/Operator/Mahasiswa)",
        "⚙️ Kalibrasi Bobot Pakar & Fuzzy",
        "🛡️ Safe-Update & Backup Database"
    ])

    with tab_adm1:
        st.markdown("#### Penetapan Resmi Penerima KIP Kuliah Berdasarkan Kuota")
        conn = get_db_connection()
        df_kandidat_siap = pd.read_sql_query("""
            SELECT c.no_pendaftaran, c.nama_siswa, p.asal_sekolah, c.prodi, c.indeks_fuzzy
            FROM calon_penerima c
            JOIN calon_pendaftar p ON c.no_pendaftaran = p.no_pendaftaran
            ORDER BY c.indeks_fuzzy DESC
        """, conn)
        conn.close()

        c_sk1, c_sk2 = st.columns(2)
        with c_sk1:
            nomor_sk_input = st.text_input("Nomor Surat Keputusan (SK) Rektor:", value="SK/042/UNIVED-KIP/2026")
        with c_sk2:
            kuota_input = st.number_input("Jumlah Kuota Penerima Ditetapkan:", min_value=1, max_value=500, value=min(10, max(1, len(df_kandidat_siap))))

        if st.button("🏅 Tetapkan & Publikasikan Hasil Final ke Portal Umum", use_container_width=True):
            if df_kandidat_siap.empty:
                st.warning("Belum ada calon penerima yang diverifikasi oleh Operator.")
            else:
                terpilih = df_kandidat_siap.head(int(kuota_input))
                now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                conn = get_db_connection()
                conn.execute("DELETE FROM penetapan_final")
                for _, r in terpilih.iterrows():
                    conn.execute("""
                        INSERT INTO penetapan_final (
                            nomor_sk, no_pendaftaran, nama_siswa, asal_sekolah, prodi,
                            indeks_fuzzy, status_penetapan, ditetapkan_oleh, tanggal_penetapan
                        ) VALUES (?, ?, ?, ?, ?, ?, 'DITETAPKAN SEBAGAI PENERIMA KIP KULIAH', ?, ?)
                    """, (nomor_sk_input, r["no_pendaftaran"], r["nama_siswa"], r["asal_sekolah"], r["prodi"], float(r["indeks_fuzzy"]), st.session_state.username, now_str))
                conn.commit()
                conn.close()
                st.success(f"Sebanyak {len(terpilih)} mahasiswa resmi ditetapkan dalam {nomor_sk_input} secara real-time!")
                st.rerun()

    with tab_adm2:
        conn = get_db_connection()
        df_users = pd.read_sql_query("SELECT user_id, username, nama_lengkap, role, no_pendaftaran, created_at FROM users", conn)
        conn.close()
        st.dataframe(df_users, use_container_width=True, hide_index=True)

        with st.form("tambah_staf_form"):
            st.markdown("**Tambah Akun Operator / Admin Baru**")
            u_new = st.text_input("Username Baru")
            n_new = st.text_input("Nama Lengkap")
            r_new = st.selectbox("Peran (Role)", ["operator", "admin"])
            p_new = st.text_input("Password", type="password")
            if st.form_submit_button("Tambah Pengguna"):
                if u_new and p_new:
                    conn = get_db_connection()
                    conn.execute("INSERT OR IGNORE INTO users (username, password_hash, nama_lengkap, role, created_at) VALUES (?, ?, ?, ?, ?)",
                                 (u_new.strip(), hash_pwd(p_new), n_new.strip(), r_new, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
                    conn.commit()
                    conn.close()
                    st.success("Akun staf berhasil ditambahkan!")
                    st.rerun()

    with tab_adm3:
        st.markdown("#### Parameter Bobot Pakar & Fungsi Keanggotaan Fuzzy")
        c_cfg1, c_cfg2 = st.columns(2)
        with c_cfg1:
            b_dtsen = st.number_input("Bobot Aktif DTSEN", value=int(cfg["bobot_khusus"]["aktif_dtsen"]))
            b_kip = st.number_input("Bobot No. KIP", value=int(cfg["bobot_khusus"]["no_kip"]))
            b_kks = st.number_input("Bobot No. KKS", value=int(cfg["bobot_khusus"]["no_kks"]))
            d1 = st.number_input("Bobot Desil 1", value=int(cfg["bobot_khusus"]["desil"]["1"]))
            d2 = st.number_input("Bobot Desil 2", value=int(cfg["bobot_khusus"]["desil"]["2"]))
            d3 = st.number_input("Bobot Desil 3", value=int(cfg["bobot_khusus"]["desil"]["3"]))
            d4 = st.number_input("Bobot Desil 4", value=int(cfg["bobot_khusus"]["desil"]["4"]))
        with c_cfg2:
            f_sl = st.slider("Batas Minimum Sangat Layak", 0.50, 0.95, float(cfg["fuzzy_membership"]["sangat_layak_min"]))
            f_l = st.slider("Batas Minimum Layak", 0.30, 0.80, float(cfg["fuzzy_membership"]["layak_min"]))
            f_d = st.slider("Batas Minimum Dipertimbangkan", 0.10, 0.60, float(cfg["fuzzy_membership"]["dipertimbangkan_min"]))

        if st.button("🔄 Simpan Aturan & Hitung Ulang Seluruh Data (Tanpa Menghapus Data)", use_container_width=True):
            cfg["bobot_khusus"]["aktif_dtsen"] = b_dtsen
            cfg["bobot_khusus"]["no_kip"] = b_kip
            cfg["bobot_khusus"]["no_kks"] = b_kks
            cfg["bobot_khusus"]["desil"] = {"1": d1, "2": d2, "3": d3, "4": d4}
            cfg["fuzzy_membership"] = {"sangat_layak_min": f_sl, "layak_min": f_l, "dipertimbangkan_min": f_d}
            cfg["last_updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with open("rules_config.json", "w", encoding="utf-8") as f:
                json.dump(cfg, f, indent=4)

            conn = get_db_connection()
            df_re = pd.read_sql_query("SELECT * FROM calon_pendaftar", conn)
            for _, r in df_re.iterrows():
                mapped = {
                    "Aktif DTSEN": r["aktif_dtsen"], "Desil DTSEN": r["desil_dtsen"],
                    "No. KIP": r["no_kip"], "No. KKS": r["no_kks"],
                    "Pekerjaan Ayah": r["pekerjaan_ayah"], "Pekerjaan Ibu": r["pekerjaan_ibu"],
                    "Penghasilan Ayah": r["penghasilan_ayah"], "Penghasilan Ibu": r["penghasilan_ibu"],
                    "Kepemilikan Rumah": r["kepemilikan_rumah"], "Sumber Listrik": r["sumber_listrik"],
                    "Luas Tanah": r["luas_tanah"], "Luas Bangunan": r["luas_bangunan"],
                    "Sumber Air": r["sumber_air"], "MCK": r["mck"],
                    "Prestasi Siswa": r["prestasi_siswa"], "Jumlah Tanggungan": r["jumlah_tanggungan"]
                }
                res = evaluate_applicant(mapped, cfg)
                conn.execute("""
                    UPDATE hasil_evaluasi_fdss
                    SET skor_pakar = ?, indeks_fuzzy = ?, kategori_keputusan = ?, flag_gugur = ?, keterangan = ?, rincian_json = ?, evaluated_at = ?
                    WHERE no_pendaftaran = ?
                """, (res["Skor_Pakar"], res["Indeks_Fuzzy"], res["Kategori_Keputusan"], 1 if res["Flag_Gugur"] else 0, res["Keterangan"], json.dumps(res["Detail_Poin"]), cfg["last_updated"], r["no_pendaftaran"]))
            conn.commit()
            conn.close()
            st.success("Seluruh data pendaftar yang sudah masuk berhasil dievaluasi ulang secara real-time!")
            st.rerun()

    with tab_adm4:
        if os.path.exists(DB_FILE):
            with open(DB_FILE, "rb") as f_db:
                st.download_button("🛡️ Unduh Cadangan Penuh Database (.db)", data=f_db.read(), file_name=f"Backup_KIP_Unived_{datetime.now().strftime('%Y%m%d_%H%M')}.db", use_container_width=True)

        conn = get_db_connection()
        df_exp = pd.read_sql_query("""
            SELECT p.*, e.skor_pakar, e.indeks_fuzzy, e.kategori_keputusan, f.nomor_sk, f.status_penetapan
            FROM calon_pendaftar p
            LEFT JOIN hasil_evaluasi_fdss e ON p.no_pendaftaran = e.no_pendaftaran
            LEFT JOIN penetapan_final f ON p.no_pendaftaran = f.no_pendaftaran
        """, conn)
        conn.close()

        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as writer:
            df_exp.to_excel(writer, index=False, sheet_name="Database_Lengkap_KIP")
        st.download_button("📥 Ekspor Laporan Lengkap ke Excel (.xlsx)", data=buf.getvalue(), file_name=f"Laporan_Final_KIP_Unived_{datetime.now().strftime('%Y%m%d')}.xlsx", use_container_width=True)

# ==============================================================================
# AUTO-POLLING REAL-TIME LOOP (JIKA DIAKTIFKAN PENGGUNA)
# ==============================================================================
if live_auto_refresh:
    time.sleep(10)
    st.rerun()
