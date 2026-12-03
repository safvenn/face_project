import csv
import io
import json
import threading
import sys
import html
import time
from datetime import timedelta
from datetime import datetime
from pathlib import Path

import cv2
import face_recognition as fr
import numpy as np
import streamlit as st

st.set_page_config(page_title="FacePunch Studio", page_icon="📷", layout="wide", initial_sidebar_state="expanded")

BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / "data.json"
ATTENDANCE_FILE = BASE_DIR / "attendance.csv"
COLUMNS = ["Name", "Date", "Time"]
TOLERANCE = 0.5
SUCCESS_HOLD_SECONDS = 3.0
GREEN = (70, 220, 70)
YELLOW = (0, 230, 255)
RED = (55, 55, 245)


@st.cache_resource
def get_lock():
    return threading.RLock()


LOCK = get_lock()


def load_faces():
    with LOCK:
        if not DATA_FILE.exists():
            return {}
        with DATA_FILE.open(encoding="utf-8") as f:
            return json.load(f)


def register_face(name, encoding):
    with LOCK:
        data = load_faces()
        if any(existing.casefold() == name.casefold() for existing in data):
            return False
        data[name] = encoding.tolist()
        temp = DATA_FILE.with_suffix(".tmp")
        temp.write_text(json.dumps(data, indent=4), encoding="utf-8")
        temp.replace(DATA_FILE)
        return True


def mark_attendance(name):
    now = datetime.now()
    date = now.strftime("%d-%m-%Y")
    time = now.strftime("%H:%M:%S")
    with LOCK:
        with ATTENDANCE_FILE.open("a+", newline="", encoding="utf-8") as f:
            f.seek(0)
            if any(row["Name"].casefold() == name.casefold() and row["Date"] == date
                   for row in csv.DictReader(f)):
                return False
            f.seek(0, 2)
            writer = csv.writer(f)
            if f.tell() == 0:
                writer.writerow(COLUMNS)
            writer.writerow([name, date, time])
    return True


def load_attendance():
    with LOCK:
        if not ATTENDANCE_FILE.exists() or ATTENDANCE_FILE.stat().st_size == 0:
            return []
        with ATTENDANCE_FILE.open(newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))


def export_attendance(records):
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=COLUMNS)
    writer.writeheader()
    writer.writerows(records)
    return output.getvalue().encode("utf-8")


def open_camera(index):
    # DirectShow is often more reliable for local Windows webcams.
    if sys.platform == "win32":
        cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
        if not cap.isOpened():
            cap.release()
            cap = cv2.VideoCapture(index)
    else:
        cap = cv2.VideoCapture(index)
    if not cap.isOpened():
        cap.release()
        return None
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    return cap


def stop_camera():
    cap = st.session_state.pop("camera", None)
    if cap is not None:
        cap.release()
    st.session_state.pop("marked_today", None)
    st.session_state.pop("success_until", None)
    st.session_state.pop("live_events", None)
    st.session_state["camera_running"] = False


def capture_photo(index):
    cap = open_camera(index)
    if cap is None:
        return None
    try:
        # Discard a few startup frames while exposure settles.
        image = None
        for _ in range(5):
            success, frame = cap.read()
            if success and frame is not None:
                image = frame
        return image
    finally:
        cap.release()



STYLE = """
<style>
:root {
  --fp-bg:#0B1017; --fp-surface:#141C28; --fp-elevated:#1C2736;
  --fp-border:#2B394B; --fp-text:#F1F5F9; --fp-muted:#A6B5C8;
  --fp-violet:#A78BFA; --fp-teal:#2DD4BF; --fp-green:#4ADE80;
  --fp-yellow:#FACC15; --fp-red:#FB7185;
}
.block-container {max-width:1360px;padding:3.3rem 2.1rem 3rem;}
[data-testid="stSidebar"] {border-right:1px solid var(--fp-border);}
[data-testid="stSidebar"] [role="radiogroup"] {gap:.4rem;}
[data-testid="stSidebar"] [role="radiogroup"] label {padding:.65rem .65rem;border:1px solid transparent;border-radius:9px;transition:background .15s ease;}
[data-testid="stSidebar"] [role="radiogroup"] label:hover {background:#a78bfa18;}
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {background:#a78bfa22;border-color:#a78bfa55;}
.stButton button,.stDownloadButton button {border-radius:10px;min-height:44px;font-weight:650;transition:border-color .15s ease,filter .15s ease;}
.stButton button[kind="primary"]:not(:disabled),[data-testid="stBaseButton-primary"]:not(:disabled) {background:#A78BFA;color:#10121C;border:1px solid #A78BFA;}
.stButton button[kind="primary"]:not(:disabled) p,[data-testid="stBaseButton-primary"]:not(:disabled) p {color:#10121C;}
.stButton button:not(:disabled):hover,.stDownloadButton button:not(:disabled):hover {filter:brightness(1.08);}
[data-testid="stImage"] img {border-radius:13px;}
.fp-brand {display:flex;gap:11px;align-items:center;padding:12px;background:var(--fp-bg);border:1px solid var(--fp-border);border-radius:12px;color:var(--fp-text);}
.fp-brand-icon {height:38px;width:38px;display:grid;place-items:center;background:#30264b;border:1px solid #695493;border-radius:10px;color:var(--fp-violet);font-size:21px;flex-shrink:0;}
.fp-brand-name {font-size:1rem;font-weight:750;letter-spacing:-.035em;color:var(--fp-text);}
.fp-brand-sub {font-size:.66rem;letter-spacing:.11em;color:var(--fp-muted);margin-top:3px;}
.fp-hero {isolation:isolate;background:radial-gradient(ellipse at 92% 10%,#33274c 0%,transparent 50%),linear-gradient(112deg,#151e2c,#192735 70%,#152f34);border:1px solid #354359;color:var(--fp-text);padding:30px 32px;border-radius:17px;margin-bottom:17px;position:relative;overflow:hidden;}
.fp-hero:after {content:'';position:absolute;z-index:-1;right:-22px;top:-85px;width:245px;height:245px;border:1px solid #a78bfa30;border-radius:50%;box-shadow:0 0 0 36px #a78bfa09,0 0 0 72px #a78bfa07;pointer-events:none;}
.fp-kicker {font-size:.72rem;letter-spacing:.16em;font-weight:750;color:var(--fp-teal);text-transform:uppercase;}
.fp-hero h1 {font-size:clamp(1.75rem,3vw,2.45rem);color:var(--fp-text);margin:8px 0 5px;padding:0;letter-spacing:-.05em;font-weight:750;line-height:1.18;}
.fp-hero p {color:#C3D0DF;margin:8px 0 0;max-width:740px;font-size:.93rem;}
.fp-card {position:relative;overflow:hidden;box-sizing:border-box;border:1px solid var(--fp-border);border-radius:13px;padding:17px 18px 18px;background:var(--fp-surface);color:var(--fp-text);min-height:142px;transition:border-color .15s ease,background .15s ease;}
.fp-card:hover {border-color:#53647b;background:var(--fp-elevated);}
.fp-card .k {font-size:.72rem;text-transform:uppercase;letter-spacing:.075em;color:var(--fp-muted);font-weight:700;}
.fp-card .v {font-size:clamp(1.8rem,3vw,2.4rem);line-height:1.15;font-weight:760;letter-spacing:-.055em;margin:12px 0 6px;color:var(--fp-text);font-variant-numeric:tabular-nums;}
.fp-card .s {font-size:.78rem;color:var(--fp-muted);line-height:1.35;}
.fp-card-head {display:flex;align-items:center;justify-content:space-between;gap:6px;}
.fp-card-icon {display:grid;place-items:center;width:29px;height:29px;flex-shrink:0;border-radius:8px;font-size:.92rem;font-weight:700;background:#30264B;color:var(--fp-violet);}
.fp-card.teal .fp-card-icon {background:#133C3D;color:var(--fp-teal);}
.fp-card.amber .fp-card-icon {background:#40331D;color:var(--fp-yellow);}
.fp-card.green .fp-card-icon {background:#18382C;color:var(--fp-green);}
.fp-card.teal .v {color:var(--fp-teal);}.fp-card.green .v {color:var(--fp-green);}
.fp-pill {display:inline-flex;align-items:center;gap:6px;padding:5px 10px;border:1px solid transparent;border-radius:7px;font-size:.74rem;font-weight:700;white-space:normal;line-height:1.35;}
.fp-pill:before {content:'';width:6px;height:6px;flex-shrink:0;border-radius:50%;background:currentColor;}
.fp-green {background:#153629;color:var(--fp-green);border-color:#285540;}
.fp-yellow {background:#382D18;color:var(--fp-yellow);border-color:#5B4924;}
.fp-red {background:#3B202B;color:var(--fp-red);border-color:#643746;}
.fp-neutral {background:#263244;color:#C4D0E0;border-color:#3A4B61;}
.fp-status {background:var(--fp-surface);color:var(--fp-text);padding:13px 14px;border:1px solid var(--fp-border);border-radius:10px;margin:7px 0;display:flex;gap:9px;align-items:center;justify-content:space-between;flex-wrap:wrap;}
.fp-name {font-weight:700;overflow-wrap:anywhere;color:var(--fp-text);}
.fp-table {overflow-x:auto;border:1px solid var(--fp-border);border-radius:12px;background:var(--fp-surface);color:var(--fp-text);}
.fp-table table {width:100%;border-collapse:collapse;font-size:.88rem;background:var(--fp-surface);color:var(--fp-text);margin:0;border:0;}
.fp-table table th {font-size:.71rem;letter-spacing:.09em;text-transform:uppercase;text-align:left;background:var(--fp-elevated);color:var(--fp-muted);padding:13px 15px;border:0;opacity:1;}
.fp-table table td {background:var(--fp-surface);color:var(--fp-text);padding:13px 15px;border:0;border-top:1px solid var(--fp-border);overflow-wrap:anywhere;font-variant-numeric:tabular-nums;}
.fp-table table tbody tr:hover td {background:var(--fp-elevated);}
.fp-empty {text-align:center;border:1px dashed #526279;border-radius:13px;padding:45px 18px;background:var(--fp-surface);color:var(--fp-text);}
.fp-empty strong {font-size:1.15rem;color:var(--fp-text);}.fp-empty p {font-size:.88rem;color:var(--fp-muted);margin:7px 0 0;}
.fp-bars {display:flex;align-items:flex-end;justify-content:space-around;gap:9px;height:170px;padding:12px 10px 8px;background:var(--fp-surface);border:1px solid var(--fp-border);border-radius:11px;color:var(--fp-text);}
.fp-bar-col {display:flex;flex-direction:column;align-items:center;justify-content:flex-end;flex:1;min-width:0;font-size:.75rem;gap:7px;color:var(--fp-muted);font-variant-numeric:tabular-nums;}
.fp-bar-col b {color:var(--fp-text);font-weight:650;}
.fp-bar {background:linear-gradient(0deg,#6653a5,#a78bfa);width:min(35px,90%);border-radius:5px 5px 2px 2px;}
.fp-bar-col:last-child .fp-bar {background:linear-gradient(0deg,#147c77,#2DD4BF);}
.fp-track {height:9px;border-radius:9px;background:var(--fp-elevated);border:1px solid var(--fp-border);overflow:hidden;margin-top:12px;}
.fp-fill {height:100%;background:linear-gradient(90deg,#8b5cf6,#2dd4bf);border-radius:9px;}
.fp-steps {display:flex;gap:12px;margin:0 0 24px;}
.fp-step {flex:1;padding:14px 16px;border:1px solid var(--fp-border);border-radius:12px;background:var(--fp-surface);color:var(--fp-muted);font-size:.85rem;}
.fp-step b {color:var(--fp-teal);margin-right:9px;}
.fp-capture {text-align:center;padding:35px 20px;background:radial-gradient(ellipse at center,#263747,#141C28);border:1px dashed #526279;border-radius:16px;color:var(--fp-text);}
.fp-face-guide {width:106px;height:136px;border:2px solid var(--fp-teal);border-radius:48% 48% 44% 44%;margin:0 auto 20px;box-shadow:0 0 0 12px #2dd4bf08;}
.fp-capture p,.fp-tip p {color:var(--fp-muted);font-size:.86rem;margin:6px 0 0;}
.fp-tip {padding:16px 0;border-bottom:1px solid var(--fp-border);color:var(--fp-text);}
@media(max-width:700px) {.fp-steps{gap:6px;}.fp-step{padding:10px 8px;font-size:.75rem;}}
@media(max-width:700px) {.block-container{padding:2.8rem 1rem 2rem;}.fp-hero{padding:23px 19px;}.fp-card{min-height:120px;}.fp-card .v{font-size:1.9rem;}}
@media(prefers-reduced-motion:reduce) {.fp-card,.stButton button,.stDownloadButton button {transition:none;}}
</style>
"""


def esc(value):
    return html.escape(str(value), quote=True)


def hero(kicker, heading, subtitle):
    st.markdown(f'<div class="fp-hero"><div class="fp-kicker">{esc(kicker)}</div>'
                f'<h1>{esc(heading)}</h1><p>{esc(subtitle)}</p></div>', unsafe_allow_html=True)


def metric_card(label, value, detail):
    style, icon = {
        'Registered': ('violet', '◈'), 'Present today': ('teal', '✓'),
        'Not yet marked': ('amber', '◷'), 'Attendance rate': ('green', '%'),
        'New this session': ('teal', '＋'), 'Matching records': ('violet', '≡'),
        'Unique people': ('teal', '◉'), 'Days covered': ('violet', '▦'),
    }.get(label, ('violet', '•'))
    st.markdown(f'<div class="fp-card {style}"><div class="fp-card-head">'
                f'<div class="k">{esc(label)}</div><span class="fp-card-icon" aria-hidden="true">{icon}</span></div>'
                f'<div class="v">{esc(value)}</div><div class="s">{esc(detail)}</div></div>', unsafe_allow_html=True)


def empty_state(title, detail):
    st.markdown(f'<div class="fp-empty"><strong>{esc(title)}</strong><p>{esc(detail)}</p></div>', unsafe_allow_html=True)


def pill(label, color):
    return f'<span class="fp-pill fp-{color}">{esc(label)}</span>'


def display_table(records, columns=COLUMNS):
    if not records:
        empty_state("No records to display", "New attendance entries will appear here.")
        return
    headers = ''.join(f'<th>{esc(c)}</th>' for c in columns)
    rows = []
    for row in records:
        cells = []
        for c in columns:
            value = row.get(c, '')
            if c == 'Status':
                value = pill(value, 'green' if value == 'Present' else 'neutral')
            else:
                value = esc(value)
            cells.append(f'<td>{value}</td>')
        rows.append('<tr>' + ''.join(cells) + '</tr>')
    st.markdown('<div class="fp-table"><table><thead><tr>' + headers + '</tr></thead><tbody>'
                + ''.join(rows) + '</tbody></table></div>', unsafe_allow_html=True)


def today_string():
    return datetime.now().strftime('%d-%m-%Y')


def today_rows(records):
    return [r for r in records if r['Date'] == today_string()]


def sort_records(records):
    def key(row):
        try:
            return datetime.strptime(row['Date'] + ' ' + row['Time'], '%d-%m-%Y %H:%M:%S')
        except (ValueError, KeyError, TypeError):
            return datetime.min
    return sorted(records, key=key, reverse=True)


def weekly_chart(records):
    dates = [datetime.now().date() - timedelta(days=i) for i in range(6, -1, -1)]
    values = [len({r['Name'].casefold() for r in records if r['Date'] == d.strftime('%d-%m-%Y')}) for d in dates]
    maximum = max(1, *values)
    bars = ''.join(f'<div class="fp-bar-col"><b>{n}</b><div class="fp-bar" style="height:{max(3, n / maximum * 105):.0f}px"></div><span>{d:%a}</span></div>' for d, n in zip(dates, values))
    st.markdown(f'<div class="fp-bars">{bars}</div>', unsafe_allow_html=True)
    st.caption('Unique people recorded per day · Last 7 days')


def get_face_status(name, marked_today, success_until, now=None):
    """Persist once per day; only an actual CSV insertion gets a green hold."""
    if now is None:
        now = time.monotonic()
    key = (name.casefold(), today_string())
    if key not in marked_today:
        inserted = mark_attendance(name)
        marked_today.add(key)
        if inserted:
            success_until[key] = now + SUCCESS_HOLD_SECONDS
            return 'Attendance Marked', GREEN, True
    if now < success_until.get(key, 0):
        return 'Attendance Marked', GREEN, False
    return 'Already Marked', YELLOW, False


def draw_face(image, box, name, status, color):
    top, right, bottom, left = box
    h, w = image.shape[:2]
    left, right = max(0, left), min(w - 1, right)
    top, bottom = max(0, top), min(h - 1, bottom)
    if right <= left or bottom <= top:
        return
    # Corner accents and a dark, legible name/status panel.
    cv2.rectangle(image, (left, top), (right, bottom), color, 1)
    length = max(8, min(22, (right-left)//3, (bottom-top)//3))
    for x, y, dx, dy in [(left,top,1,1),(right,top,-1,1),(left,bottom,1,-1),(right,bottom,-1,-1)]:
        cv2.line(image, (x,y), (x+dx*length,y), color, 3)
        cv2.line(image, (x,y), (x,y+dy*length), color, 3)
    font = cv2.FONT_HERSHEY_SIMPLEX
    label = name[:32]
    # Position inside the image even when the face is near its edge.
    width = min(w, max(cv2.getTextSize(label,font,.52,1)[0][0], cv2.getTextSize(status,font,.48,1)[0][0])+18)
    x = max(0, min(left, w-width))
    y = max(0, top-47) if top >= 47 else min(bottom+2,max(0,h-47))
    cv2.rectangle(image,(x,y),(x+width-1,min(h-1,y+45)),(23,29,38),-1)
    cv2.rectangle(image,(x,y),(x+3,min(h-1,y+45)),color,-1)
    cv2.putText(image,label,(x+8,y+17),font,.52,(245,245,245),1,cv2.LINE_AA)
    cv2.putText(image,status,(x+8,y+35),font,.48,color,1,cv2.LINE_AA)


def recognize_frame(image, names, known_encodings, marked_today, success_until):
    small = cv2.resize(image, None, fx=0.5, fy=0.5)
    rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
    locations = fr.face_locations(rgb, model='hog')
    encodings = fr.face_encodings(rgb, locations)
    detections = []
    # Drop old hold timers, including timers from earlier days.
    now = time.monotonic()
    for key in list(success_until):
        if success_until[key] <= now or key[1] != today_string():
            success_until.pop(key, None)
    for encoding, (top,right,bottom,left) in zip(encodings, locations):
        name, status, color, inserted = 'UNKNOWN', 'Unknown Face', RED, False
        if len(known_encodings):
            distances = fr.face_distance(known_encodings, encoding)
            index = int(np.argmin(distances))
            if distances[index] <= TOLERANCE:
                name = names[index]
                status, color, inserted = get_face_status(name, marked_today, success_until, now)
        sx, sy = image.shape[1]/small.shape[1], image.shape[0]/small.shape[0]
        draw_face(image,(int(top*sy),int(right*sx),int(bottom*sy),int(left*sx)),name,status,color)
        detections.append({'name':name,'status':status,'new':inserted})
    return image, detections


def status_card(name, status):
    color = {'Attendance Marked':'green','Already Marked':'yellow','Unknown Face':'red'}.get(status,'neutral')
    st.markdown(f'<div class="fp-status"><span class="fp-name">{esc(name)}</span>{pill(status,color)}</div>', unsafe_allow_html=True)


st.markdown(STYLE, unsafe_allow_html=True)
st.sidebar.markdown('<div class="fp-brand"><div class="fp-brand-icon">◈</div><div><div class="fp-brand-name">FacePunch Studio</div><div class="fp-brand-sub">OBSIDIAN / V3</div></div></div>', unsafe_allow_html=True)
st.sidebar.caption('WORKSPACE / ATTENDANCE')
st.sidebar.divider()
page = st.sidebar.radio('Workspace', ['Dashboard','Register Face','Live Attendance','Attendance Records'], label_visibility='collapsed')
if 'camera_running' not in st.session_state:
    st.session_state['camera_running'] = False
if page != 'Live Attendance':
    stop_camera()
if page != 'Register Face':
    st.session_state.pop('registration_photo', None)
    st.session_state.pop('registration_encoding', None)
    st.session_state.pop('registration_check', None)
st.sidebar.divider()
st.sidebar.caption('CAMERA SETTINGS')
camera_index = int(st.sidebar.number_input('Camera index', min_value=0,max_value=10,value=1,step=1,key='camera_index',disabled=st.session_state['camera_running']))
st.sidebar.caption('Try index 0 if camera 1 is unavailable.')
st.sidebar.markdown(pill('Camera running' if st.session_state['camera_running'] else 'Camera offline','green' if st.session_state['camera_running'] else 'neutral'),unsafe_allow_html=True)
st.sidebar.divider()
st.sidebar.caption('Local JSON + CSV storage · OpenCV')

if page == 'Dashboard':
    hero('Overview', 'Attendance dashboard', datetime.now().strftime('%A, %d %B %Y') + ' · Your daily attendance at a glance.')
    faces = load_faces()
    records = load_attendance()
    today = today_rows(records)
    registered = {n.casefold() for n in faces}
    present = {r['Name'].casefold() for r in today} & registered
    rate = round(100*len(present)/len(registered)) if registered else 0
    a,b,c,d = st.columns(4)
    with a: metric_card('Registered',len(faces),'Face profiles')
    with b: metric_card('Present today',len(present),'Registered people checked in')
    with c: metric_card('Not yet marked',len(registered-present),'Awaiting check-in')
    with d: metric_card('Attendance rate',f'{rate}%','Of registered people')
    st.write('')
    left,right = st.columns([1.5,1])
    with left:
        with st.container(border=True):
            st.subheader('Weekly activity')
            weekly_chart(records)
    with right:
        with st.container(border=True):
            st.subheader('Daily progress')
            st.markdown(f'**{len(present)} / {len(registered)}** registered people present')
            st.markdown(f'<div class="fp-track"><div class="fp-fill" style="width:{rate}%"></div></div>',unsafe_allow_html=True)
            st.caption(f'{len(records)} total attendance records stored')
            st.markdown(pill('Daily duplicate protection enabled','green'),unsafe_allow_html=True)
    st.subheader('Today’s check-ins')
    display_table(sort_records(today))
    with st.expander('Registered people',expanded=False):
        query = st.text_input('Find a person',key='dashboard_search').strip().casefold()
        display_table([{'Name':n,'Status':'Present' if n.casefold() in present else 'Not yet marked'} for n in sorted(faces,key=str.casefold) if query in n.casefold()],['Name','Status'])

elif page == 'Register Face':
    hero('People / Enrollment', 'A great check-in starts here',
         'Add a name, take a clear photo, and save your face profile.')
    st.markdown('<div class="fp-steps"><div class="fp-step"><b>01</b> Your details</div>'
                '<div class="fp-step"><b>02</b> Capture & review</div>'
                '<div class="fp-step"><b>03</b> Save profile</div></div>', unsafe_allow_html=True)
    saved = st.session_state.pop('registration_saved', None)
    if saved:
        st.success(f'{saved} is registered. You can now use Live Attendance to check in.')
    left, right = st.columns([1, 1.65], gap='large')
    with left:
        with st.container(border=True):
            st.subheader('Your details')
            name = st.text_input('Full name', placeholder='e.g. Alex Morgan',
                                 key='registration_name', max_chars=80).strip()
            duplicate = bool(name) and any(n.casefold() == name.casefold() for n in load_faces())
            if duplicate:
                st.warning('This name already has a profile. Use a unique name to register another person.')
            consent = st.checkbox('I agree to this person’s biometric registration.', key='registration_consent')
            st.caption('Only a face encoding is saved locally, not the photo.')
        st.markdown('<div class="fp-tip"><strong>Find your light</strong><p>Face a window or lamp. Avoid bright light behind you.</p></div>'
                    '<div class="fp-tip"><strong>Keep it just you</strong><p>Look straight at the lens with your whole face visible.</p></div>'
                    '<div class="fp-tip"><strong>Pause, then capture</strong><p>Hold still and keep a natural expression for a clear photo.</p></div>',
                    unsafe_allow_html=True)
    ready = bool(name and consent and not duplicate)
    source = st.session_state.get('registration_source')
    identity = (name, consent, source, camera_index)
    if st.session_state.get('registration_identity') != identity or not ready:
        for key in ('registration_photo', 'registration_encoding', 'registration_check'):
            st.session_state.pop(key, None)
        st.session_state['registration_generation'] = st.session_state.get('registration_generation', 0) + 1
        st.session_state['registration_identity'] = identity
    with right:
        with st.container(border=True):
            st.subheader('Capture & review')
            source = st.radio('Camera source', ['Browser camera', 'Local webcam'], horizontal=True,
                              key='registration_source',
                              help='Browser camera shows a live preview. Local webcam uses the camera attached to the computer running this app.')
            # Changing the source invalidates any previous capture.
            if source != identity[2]:
                for key in ('registration_photo', 'registration_encoding', 'registration_check'):
                    st.session_state.pop(key, None)
                st.session_state['registration_identity'] = (name, consent, source, camera_index)
            photo = st.session_state.get('registration_photo')
            new_photo = None
            if not ready:
                st.markdown('<div class="fp-capture"><div class="fp-face-guide" aria-hidden="true"></div>'
                            '<strong>Let us get you camera-ready</strong><p>Enter a unique name and confirm consent to begin.</p></div>',
                            unsafe_allow_html=True)
            elif photo is None:
                if source == 'Browser camera':
                    st.caption('Allow camera access, center your face in the preview, then take a photo.')
                    shot = st.camera_input('Take your registration photo',
                                           key=f"registration_capture_{st.session_state.get('registration_generation', 0)}")
                    if shot is not None:
                        new_photo = cv2.imdecode(np.frombuffer(shot.getvalue(), dtype=np.uint8), cv2.IMREAD_COLOR)
                        if new_photo is None:
                            st.error('This photo could not be read. Clear it and take another photo.')
                    with st.expander('Camera not appearing?'):
                        st.write('Allow camera access in your browser settings. Browser capture needs localhost or HTTPS. '
                                 'If the camera is attached to the app’s computer, try Local webcam above.')
                else:
                    st.info(f'Using camera {camera_index} on the app’s computer. Adjust Camera index in the sidebar if needed.')
                    if st.button('Capture photo', type='primary', use_container_width=True):
                        countdown = st.empty()
                        for seconds in (3, 2, 1):
                            countdown.info(f'Look at the camera - capturing in {seconds}...')
                            time.sleep(1)
                        countdown.empty()
                        with st.spinner('Capturing your photo...'):
                            new_photo = capture_photo(camera_index)
                        if new_photo is None:
                            st.error('Could not open the camera. Close other camera apps or try another camera index.')
            if new_photo is not None:
                st.session_state['registration_photo'] = new_photo
                with st.spinner('Checking your photo...'):
                    rgb = cv2.cvtColor(new_photo, cv2.COLOR_BGR2RGB)
                    locations = fr.face_locations(rgb, model='hog')
                    encodings = fr.face_encodings(rgb, locations) if len(locations) == 1 else []
                if len(locations) == 1 and len(encodings) == 1:
                    st.session_state['registration_encoding'] = encodings[0]
                    st.session_state['registration_check'] = 'One face detected. Review your photo, then save your profile.'
                else:
                    st.session_state.pop('registration_encoding', None)
                    st.session_state['registration_check'] = ('More than one face detected. Retake with only you in view.'
                        if len(locations) > 1 else 'No clear face detected. Face the light, look at the lens, and retake.')
                st.rerun()
            photo = st.session_state.get('registration_photo')
            encoding = st.session_state.get('registration_encoding')
            if photo is not None:
                st.image(photo, channels='BGR', use_container_width=True, caption='Check that your face is clear and fully visible.')
                if encoding is not None:
                    st.success(st.session_state['registration_check'])
                else:
                    st.warning(st.session_state['registration_check'])
                retake, save = st.columns([1, 1.5])
                if retake.button('Retake photo', use_container_width=True):
                    for key in ('registration_photo', 'registration_encoding', 'registration_check'):
                        st.session_state.pop(key, None)
                    st.session_state['registration_generation'] += 1
                    st.rerun()
                if save.button('Save face profile', type='primary', use_container_width=True,
                               disabled=not ready or encoding is None):
                    if register_face(name, encoding):
                        for key in ('registration_photo', 'registration_encoding', 'registration_check',
                                    'registration_name', 'registration_consent'):
                            st.session_state.pop(key, None)
                        st.session_state['registration_generation'] += 1
                        st.session_state['registration_saved'] = name
                        st.rerun()
                    else:
                        st.warning('This name was just registered. Choose a different name.')
            else:
                st.caption('Save becomes available after a photo with exactly one face is detected.')

elif page == 'Live Attendance':
    hero('Live / Check-in','Live attendance','Start the local camera to recognize enrolled faces and record daily attendance.')
    faces = load_faces()
    consent = st.checkbox('People in view have consented to face recognition.')
    if not faces or not consent:
        stop_camera()
    error = st.session_state.pop('camera_error',None)
    if error: st.error(error)
    if not faces: st.warning('Register at least one face before starting.')
    running = st.session_state['camera_running']
    a,b,c = st.columns([1,1,2])
    if a.button('▶ Start Camera',type='primary',disabled=running or not consent or not faces,use_container_width=True):
        cap = open_camera(camera_index)
        if cap is None:
            st.error('Camera could not be opened. Try index 0 or 1.')
        else:
            st.session_state.update(camera=cap,marked_today=set(),success_until={},live_events=[],session_count=0,camera_running=True)
            st.rerun()
    if b.button('■ Stop Camera',disabled=not running,use_container_width=True):
        stop_camera()
        st.rerun()
    with c:
        st.markdown(pill('CAMERA LIVE' if running else 'CAMERA OFFLINE','green' if running else 'neutral'),unsafe_allow_html=True)
    st.markdown(' '.join([pill('Green · Attendance Marked','green'),pill('Yellow · Already Marked','yellow'),pill('Red · Unknown Face','red')]),unsafe_allow_html=True)
    names = list(faces)
    known_encodings = np.asarray(list(faces.values()),dtype=np.float64)

    @st.fragment(run_every=0.25 if running else None)
    def live_camera():
        if not st.session_state.get('camera_running'): return
        cap = st.session_state.get('camera')
        try:
            if cap is None: raise RuntimeError('Camera disconnected. Start it again.')
            success,frame = cap.read()
            if not success or frame is None: raise RuntimeError('Unable to read camera. Try another index.')
            frame,detections = recognize_frame(frame,names,known_encodings,st.session_state['marked_today'],st.session_state['success_until'])
            events = st.session_state['live_events']
            for item in detections:
                if item['new']:
                    st.session_state['session_count'] += 1
                    events.insert(0,{'Name':item['name'],'Time':datetime.now().strftime('%H:%M:%S')})
            del events[30:]
            left,right = st.columns([2.1,1])
            with left:
                st.image(frame,channels='BGR',use_container_width=True)
                st.caption('Local webcam · Automatic daily check-in')
            with right:
                metric_card('New this session',st.session_state.get('session_count',0),'Successful check-ins')
                st.subheader('Current detection')
                if not detections: empty_state('Scanning…','Position your face in the camera.')
                for item in detections: status_card(item['name'],item['status'])
                st.subheader('Recent check-ins')
                if events: display_table(events[:5],['Name','Time'])
                else: st.caption('No new entries in this camera session.')
        except Exception as exc:
            stop_camera()
            st.session_state['camera_error'] = str(exc)
            st.rerun()
    if running:
        live_camera()
    else:
        empty_state('Camera is on standby','Confirm consent and press Start Camera to begin scanning.')
        st.caption('New check-ins stay green for 3 seconds, then switch to yellow. Previously recorded attendance is yellow immediately.')

elif page == 'Attendance Records':
    hero('History / Reports','Attendance records','Search, filter and export your local attendance records.')
    records = sort_records(load_attendance())
    dates = ['All dates'] + sorted({r['Date'] for r in records},key=lambda d: datetime.strptime(d,'%d-%m-%Y'),reverse=True)
    a,b,c = st.columns([1,1,1])
    with a: date = st.selectbox('Date',dates)
    with b: name = st.text_input('Search name',placeholder='Type a name').strip().casefold()
    with c: order = st.selectbox('Sort order',['Newest first','Oldest first','Name A–Z'])
    filtered = [r for r in records if (date=='All dates' or r['Date']==date) and name in r['Name'].casefold()]
    if order=='Oldest first': filtered.reverse()
    elif order=='Name A–Z': filtered.sort(key=lambda r:r['Name'].casefold())
    a,b,c = st.columns(3)
    with a: metric_card('Matching records',len(filtered),'Current filters')
    with b: metric_card('Unique people',len({r['Name'].casefold() for r in filtered}),'Current filters')
    with c: metric_card('Days covered',len({r['Date'] for r in filtered}),'Current filters')
    st.write('')
    st.download_button('↓ Export filtered CSV',export_attendance(filtered),file_name='attendance_export.csv',mime='text/csv',disabled=not filtered)
    # Paginate long history without dataframe or Arrow.
    page_size = 20
    page_count = max(1,(len(filtered)+page_size-1)//page_size)
    if page_count>1:
        page_num = st.selectbox('Page',list(range(1,page_count+1)),key=f'page_{date}_{name}_{order}_{page_count}')
    else: page_num = 1
    start = (page_num-1)*page_size
    display_table(filtered[start:start+page_size])
    st.caption(f'Showing {start+1 if filtered else 0}–{min(start+page_size,len(filtered))} of {len(filtered)} records')
