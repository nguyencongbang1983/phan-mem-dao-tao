import streamlit as st
import sqlite3
from database import init_db, safe_rerun, get_available_years, create_new_year
from modules.m1_danhmuc  import render_m1
from modules.m2_xeplich  import render_m2
from modules.m3_phancong import render_m3_phancong
from modules.m4_baoban   import render_m4_baoban    # M4 — Báo ban Huấn luyện
from modules.m5_khaothi  import render_khaothi      # M5 — Khảo thí & Quản lý Điểm
from modules.m_taikhoan  import render_taikhoan

# ==============================================================================
# 🛠️  CHẾ ĐỘ PHÁT TRIỂN
# ------------------------------------------------------------------------------
#  DEV_MODE = True  → Mọi tài khoản đều thấy đủ tất cả module (để kiểm thử)
#  DEV_MODE = False → Bật phân quyền thực tế theo từng role
#
#  ⚠️  ĐỔI THÀNH False TRƯỚC KHI TRIỂN KHAI CHÍNH THỨC
# ==============================================================================
DEV_MODE = True

# ==============================================================================
# ⚙️  CẤU HÌNH GIAO DIỆN
# ==============================================================================
st.set_page_config(
    page_title="Hệ Thống Quản Lý Đào Tạo",
    layout="wide",
    page_icon="🏫",
)

st.markdown("""
<style>
    .block-container { padding-top: 2rem !important; padding-bottom: 2rem !important; }
    .header-box {
        background: linear-gradient(135deg, #1e3c72 0%, #2a5298 100%);
        padding: 25px; border-radius: 12px; margin-bottom: 20px;
        box-shadow: 0 4px 10px rgba(0,0,0,0.2); text-align: center;
    }
    .header-box h1 { color: #fff !important; margin: 0; font-size: 32px;
                     font-weight: bold; text-transform: uppercase; }
    .header-box p  { color: #e0e0e0 !important; margin-top: 10px;
                     font-size: 16px; font-style: italic; }
    h3 { color: #3498db !important; font-weight: 700;
         border-bottom: 2px solid #3498db; padding-bottom: 8px; margin-bottom: 15px; }
    .stButton>button { width: 100%; font-weight: bold; border-radius: 8px;
                       border: 1px solid #3498db; transition: all 0.3s ease; }
    .stButton>button:hover { transform: translateY(-2px);
                             box-shadow: 0 6px 12px rgba(52,152,219,0.4);
                             border-color: #2980b9; }
    .filter-label  { font-weight: bold; color: #d35400;
                     margin-bottom: -10px; font-size: 15px; }
    .count-label   { color: #2e7d32; font-weight: bold;
                     font-size: 14px; margin-bottom: 5px; display: block; }
    .login-box     { max-width: 400px; margin: 50px auto; padding: 30px;
                     background: white; border-radius: 10px;
                     box-shadow: 0 4px 15px rgba(0,0,0,0.1);
                     border-top: 5px solid #1e3c72; }
    .year-selector { background-color: #f8f9fa; padding: 10px; border-radius: 8px;
                     margin-bottom: 15px; border-left: 4px solid #d35400; }
</style>
""", unsafe_allow_html=True)

# ==============================================================================
# 🗂️  KHỞI TẠO NĂM HỌC & DATABASE
# ==============================================================================
years = get_available_years()
if 'current_year' not in st.session_state:
    st.session_state['current_year'] = years[0]
init_db()

# ==============================================================================
# 🔐  ĐĂNG NHẬP
# ==============================================================================
for key in ('logged_in', 'user_role', 'user_name'):
    if key not in st.session_state:
        st.session_state[key] = False if key == 'logged_in' else None

if not st.session_state['logged_in']:
    st.markdown(
        "<div class='login-box'>"
        "<h2 style='text-align:center;color:#1e3c72;'>ĐĂNG NHẬP HỆ THỐNG</h2>",
        unsafe_allow_html=True,
    )
    with st.form("login_form"):
        username = st.text_input("Tên đăng nhập:")
        password = st.text_input("Mật khẩu:", type="password")
        if st.form_submit_button("Đăng Nhập", type="primary", use_container_width=True):
            conn = sqlite3.connect(
                f"lan_training_system_{st.session_state['current_year']}.db",
                timeout=10, check_same_thread=False
            )
            c = conn.cursor()
            c.execute(
                "SELECT full_name, role, department_id, username "
                "FROM users WHERE username=? AND password=?",
                (username.strip(), password.strip()),
            )
            user = c.fetchone()
            conn.close()
            if user:
                st.session_state.update({
                    'logged_in':     True,
                    'user_name':     user[0],
                    'user_role':     user[1],
                    'department_id': user[2],
                    'username':      user[3],
                })
                safe_rerun()
            else:
                st.error("⚠️ Sai tài khoản hoặc mật khẩu!")
    st.markdown("</div>", unsafe_allow_html=True)
    st.stop()

# ==============================================================================
# 🧭  SIDEBAR
# ==============================================================================
st.sidebar.title("ĐIỀU HÀNH LAN 🌐")
st.sidebar.markdown(
    f"**👤 {st.session_state['user_name']}** ({st.session_state['user_role']})"
)

# ── Chọn năm học ────────────────────────────────────────────────────────────
st.sidebar.markdown("<div class='year-selector'>", unsafe_allow_html=True)
selected_year = st.sidebar.selectbox(
    "📅 NĂM HUẤN LUYỆN ĐANG CHỌN:", years,
    index=years.index(st.session_state['current_year']),
)
if selected_year != st.session_state['current_year']:
    st.session_state['current_year'] = selected_year
    init_db()
    safe_rerun()
st.sidebar.markdown("</div>", unsafe_allow_html=True)

# ── Tạo năm học mới (Admin) ─────────────────────────────────────────────────
if st.session_state['user_role'] == 'Admin':
    with st.sidebar.expander("⚙️ Khởi tạo Năm học Mới"):
        new_year_input = st.text_input("Nhập năm mới (VD: 2026):")
        if st.button("🚀 Tạo & Kế thừa dữ liệu"):
            if new_year_input:
                ok, msg = create_new_year(
                    st.session_state['current_year'], new_year_input.strip()
                )
                if ok:
                    st.session_state['current_year'] = new_year_input.strip()
                    st.success(msg)
                    safe_rerun()
                else:
                    st.error(msg)

st.sidebar.markdown("---")

# ==============================================================================
# 📋  MENU
# ==============================================================================
FULL_MENU = [
    "1️⃣ Quản trị Danh mục",
    "2️⃣ Xếp lịch Huấn luyện",
    "3️⃣ Phân công Giảng viên",
    "4️⃣ Báo ban Huấn luyện",        # M4
    "5️⃣ Khảo thí & Quản lý Điểm",   # M5
    "6️⃣ Báo cáo & Đối soát",
    "7️⃣ Dashboard Thống kê",
    "🔐 Quản lý Tài Khoản",
]

role = st.session_state['user_role']

if DEV_MODE:
    # ── Chế độ kiểm thử: mọi role thấy đủ tất cả module ─────────────────────
    menu = FULL_MENU
    st.sidebar.markdown(
        "<div style='background:#e65100;color:#fff;padding:6px 10px;"
        "border-radius:6px;font-size:12px;font-weight:bold;"
        "text-align:center;margin-bottom:8px;'>"
        "🛠️ CHẾ ĐỘ PHÁT TRIỂN<br>"
        "<span style='font-weight:normal;font-size:11px;'>"
        "Tất cả module đang mở khóa</span></div>",
        unsafe_allow_html=True,
    )
else:
    # ── Phân quyền thực tế — kích hoạt khi go-live ───────────────────────────
    if role == 'Admin':
        menu = FULL_MENU
    elif role == 'Khoa/Phòng':
        menu = [
            "3️⃣ Phân công Giảng viên",
            "4️⃣ Báo ban Huấn luyện",
            "5️⃣ Khảo thí & Quản lý Điểm",
        ]
    elif role == 'Khảo thí':
        menu = [
            "4️⃣ Báo ban Huấn luyện",
            "5️⃣ Khảo thí & Quản lý Điểm",
        ]
    elif role == 'Hệ':
        menu = [
            "4️⃣ Báo ban Huấn luyện",
        ]
    else:
        menu = []

choice = st.sidebar.radio("Chọn Mô-đun:", menu)
st.sidebar.markdown("---")

if st.sidebar.button("🚪 Đăng xuất", use_container_width=True):
    st.session_state['logged_in'] = False
    safe_rerun()

# ==============================================================================
# 🔀  ĐIỀU HƯỚNG MODULE
# ==============================================================================
if   choice == "1️⃣ Quản trị Danh mục":           render_m1()
elif choice == "2️⃣ Xếp lịch Huấn luyện":          render_m2()
elif choice == "3️⃣ Phân công Giảng viên":          render_m3_phancong()
elif choice == "4️⃣ Báo ban Huấn luyện":            render_m4_baoban()
elif choice == "5️⃣ Khảo thí & Quản lý Điểm":      render_khaothi()

elif choice == "6️⃣ Báo cáo & Đối soát":
    st.markdown(
        '<div class="header-box">'
        '<h1>🔍 MÔ-ĐUN 6: BÁO CÁO & ĐỐI SOÁT</h1>'
        '<p>Tổng hợp & đối chiếu dữ liệu toàn hệ thống</p>'
        '</div>',
        unsafe_allow_html=True,
    )
    st.info("🚧 Module đang phát triển...")

elif choice == "7️⃣ Dashboard Thống kê":
    st.markdown(
        '<div class="header-box">'
        '<h1>📊 MÔ-ĐUN 7: DASHBOARD THỐNG KÊ</h1>'
        '<p>Biểu đồ & chỉ số tổng quan toàn hệ thống</p>'
        '</div>',
        unsafe_allow_html=True,
    )
    st.info("🚧 Module đang phát triển...")

elif choice == "🔐 Quản lý Tài Khoản":             render_taikhoan()
