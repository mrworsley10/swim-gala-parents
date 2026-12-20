import streamlit as st
import pandas as pd
from supabase import create_client, Client
import re
import urllib.parse
import html
from streamlit_autorefresh import st_autorefresh
from datetime import datetime
from zoneinfo import ZoneInfo

# --- PAGE SETUP ---
st.set_page_config(page_title="Live Gala Tracker", page_icon="🏊", layout="centered")

# --- AUTO REFRESH ---
st_autorefresh(interval=30000, limit=None, key="gala_refresh")

# --- SUPABASE CONNECTION ---
@st.cache_resource
def init_connection():
    url = st.secrets["SUPABASE_URL"]
    key = st.secrets["SUPABASE_KEY"]
    return create_client(url, key)

try:
    supabase = init_connection()
except Exception as e:
    st.error("Failed to connect to the database. Check your Streamlit secrets.")
    st.stop()

# --- CUSTOM CSS ---
st.markdown("""
<style>
    .stApp { background-color: #0f172a; color: #f8fafc; }
    .header-box { background: linear-gradient(135deg, #3b82f6 0%, #1e293b 100%); padding: 20px; border-radius: 12px; text-align: center; margin-bottom: 20px; box-shadow: 0 4px 6px rgba(0,0,0,0.3); border-bottom: 4px solid #facc15; }
    .header-title { font-size: 1.8rem; font-weight: 900; color: #ffffff; margin: 0; }
    
    .race-card { background-color: #1e293b; border-radius: 12px; padding: 16px; margin-bottom: 16px; border-left: 5px solid #334155; box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.3); }
    .race-card.completed { border-left-color: #4ade80; }
    .race-card.pending { border-left-color: #fb923c; } 
    
    .race-top-row { display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #334155; padding-bottom: 8px; margin-bottom: 12px; }
    .race-event-title-group { display: flex; align-items: center; gap: 10px; }
    .race-event { font-weight: 800; font-size: 1.1rem; color: #f8fafc; }
    .race-heat-lane { color: #94a3b8; font-size: 0.85rem; font-weight: 600; }
    
    .race-times-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
    .time-box { background: #0f172a; padding: 10px; border-radius: 8px; text-align: center; display: flex; flex-direction: column; justify-content: center; align-items: center; }
    .time-label { font-size: 0.7rem; color: #64748b; text-transform: uppercase; font-weight: 700; margin-bottom: 4px; }
    .time-value { font-size: 1.2rem; font-weight: 900; }
    
    .pb-pill { background-color: #166534; color: #4ade80; font-size: 0.75rem; font-weight: 800; padding: 3px 8px; border-radius: 12px; margin-top: 6px; display: inline-block; box-shadow: 0 2px 4px rgba(0,0,0,0.2); }
    
    .tag-unofficial { color: #94a3b8; font-size: 0.65rem; text-transform: uppercase; margin-top: 6px; font-weight: 700; letter-spacing: 0.5px; }
    .tag-official { color: #4ade80; font-size: 0.65rem; text-transform: uppercase; margin-top: 6px; font-weight: 800; letter-spacing: 0.5px; }
    
    .val-entry { color: #94a3b8; }
    .val-achieved { color: #4ade80; } 
    .val-pending { color: #fb923c; } 
    
    .race-analysis { margin-top: 12px; padding-top: 12px; border-top: 1px dashed #334155; text-align: center; font-size: 0.9rem; }
    .gap-green { color: #4ade80; font-weight: bold; }
    .gap-red { color: #f87171; font-weight: bold; }
    .gap-amber { color: #fbbf24; font-weight: bold; }
    
    .whatsapp-btn { display: block; margin-top: 12px; background-color: #25D366; color: white !important; text-align: center; padding: 8px; border-radius: 8px; text-decoration: none; font-weight: bold; font-size: 0.9rem; transition: background-color 0.2s; }
    .whatsapp-btn:hover { background-color: #1ebc5a; }
</style>
""", unsafe_allow_html=True)

# --- HELPER FUNCTIONS ---
def extract_standard_event(event_str):
    t = str(event_str).lower()
    t = t.replace('breaststroke', 'breast').replace('breaststrok', 'breast')
    t = t.replace('freestyle', 'free').replace('backstroke', 'back').replace('butterfly', 'fly')
    t = t.replace('individual medley', 'im').replace('ind medley', 'im').replace('ind. medley', 'im')
    t = t.replace('individual', 'im')
    
    m = re.search(r'(\d+)\s*m?\s*(free|back|breast|fly|im)', t)
    if m:
        dist = m.group(1)
        stroke = m.group(2).capitalize()
        if stroke.lower() == 'im': stroke = "IM"
        return f"{dist}m {stroke}"
    
    clean_fallback = str(event_str).split(" - ")[0].strip()
    clean_fallback = re.sub(r'(?i)^event\s*\d+\s*', '', clean_fallback)
    return clean_fallback.title()

def time_to_seconds(t_str):
    if not t_str or pd.isna(t_str) or str(t_str).strip().upper() in ["N/A", "NT", ""]: return None
    t_str = re.sub(r'[^\d:\.]', '', str(t_str).strip())
    if not t_str: return None
    try:
        parts = re.split(r'[:\.]', t_str)
        if len(parts) == 3: return float(parts[0]) * 60 + float(parts[1]) + float(parts[2].ljust(2,'0')[:2]) / 100.0
        elif len(parts) == 2:
            ms_val = parts[1].ljust(2,'0')[:2]
            if ":" in t_str or len(parts[0]) < 3: return float(parts[0]) * 60 + float(parts[1]) if ":" in t_str else float(parts[0]) + float(ms_val) / 100.0
            else: return int(parts[0][:-2]) * 60 + int(parts[0][-2:]) + float(ms_val) / 100.0
        elif len(parts) == 1: return float(parts[0])
    except: return None
    return None

def seconds_to_time(sec):
    return "N/A" if sec is None or sec < 0 else (f"{int(sec // 60)}:{sec % 60:05.2f}" if sec >= 60 else f"{sec % 60:05.2f}")

def get_target_analysis(row, target_df, has_targets):
    if not has_targets: return ""
    
    achieved_str = str(row.get("Achieved Time", "")).strip()
    if not achieved_str or achieved_str.lower() in ["none", "nan", ""]: return ""
    
    pb_sec = time_to_seconds(achieved_str)
    if not pb_sec: return ""
    
    evt = extract_standard_event(row.get("Event", ""))
    e_lower = str(row.get("Event", "")).lower()
    gender = "F" if ("female" in e_lower or "girl" in e_lower or "women" in e_lower) else "M"
    age = row.get("Age", 0)
    
    try:
        age = int(age)
    except:
        return ""

    if evt and "event" in target_df.columns:
        match = target_df[
            (target_df["gender"].str.upper() == gender) & 
            (target_df["age"] == age) & 
            (target_df["event"].str.lower() == evt.lower())
        ]
        
        if not match.empty:
            c_val = match.iloc[0].get("county_time")
            r_val = match.iloc[0].get("regional_time")
            
            c_sec = time_to_seconds(str(c_val)) if pd.notna(c_val) else None
            r_sec = time_to_seconds(str(r_val)) if pd.notna(r_val) else None
            
            if r_sec and pb_sec <= r_sec:
                return "<span class='gap-green'>🏆 Regional Time Achieved!</span>"
            elif c_sec and pb_sec <= c_sec:
                return "<span class='gap-green'>🌟 County Time Achieved!</span>"
            elif c_sec:
                diff = pb_sec - c_sec
                diff_str = f"{diff:.2f}s" if diff < 60 else seconds_to_time(diff)
                return f"<span class='gap-amber'>{diff_str} off County time - getting closer!</span>"
    return ""

# --- RACE GUIDE: every race of the whole meet, every club (published by the Team Manager from the heat sheet) ---
RG_CSS = """<style>
.rg-now { background:#7f1d1d; border:2px solid #fca5a5; border-radius:12px; padding:12px 14px; margin-bottom:14px; text-align:center; }
.rg-now b { color:#fff; font-size:1.1rem; } .rg-now span { color:#fecaca; font-size:0.85rem; }
.rg-heat { background:#1e293b; border-radius:12px; padding:10px 12px; margin-bottom:12px; border-left:5px solid #334155; }
.rg-heat-title { font-weight:800; color:#94a3b8; font-size:0.85rem; margin-bottom:6px; }
.rg-row { display:grid; grid-template-columns:34px 1fr auto; gap:8px; align-items:center; padding:6px 4px; border-top:1px solid #334155; font-size:0.95rem; }
.rg-lane { color:#64748b; font-weight:800; text-align:center; }
.rg-club { color:#94a3b8; font-size:0.78rem; }
.rg-time { color:#94a3b8; font-weight:700; text-align:right; }
.rg-res { color:#4ade80; font-weight:900; text-align:right; }
.rg-res.rg-bad { color:#f87171; }
.rg-ours { background:#3b2f06; border-left:4px solid #facc15; border-radius:6px; }
.rg-ours .rg-name { color:#facc15; font-weight:800; }
.st-key-rg_event label p, .st-key-rg_find label p, .st-key-rg_session label p, .st-key-rg_club label p, .st-key-rg_swimmer label p { color:#e2e8f0 !important; font-weight:700; }
.st-key-rg_event div[data-baseweb="select"] > div, .st-key-rg_club div[data-baseweb="select"] > div, .st-key-rg_swimmer div[data-baseweb="select"] > div { background:#1e293b !important; border:1px solid #475569 !important; }
.st-key-rg_event div[data-baseweb="select"] div, .st-key-rg_event div[data-baseweb="select"] span, .st-key-rg_club div[data-baseweb="select"] div, .st-key-rg_club div[data-baseweb="select"] span, .st-key-rg_swimmer div[data-baseweb="select"] div, .st-key-rg_swimmer div[data-baseweb="select"] span { color:#f8fafc !important; }
.st-key-rg_event div[data-baseweb="select"] svg, .st-key-rg_club div[data-baseweb="select"] svg, .st-key-rg_swimmer div[data-baseweb="select"] svg { fill:#f8fafc !important; }
</style>"""

def rg_key(n):
    return re.sub(r"[^a-z]", "", str(n).lower())

def rg_is_ours(r, ours):
    """A swim is ours if the swimmer's name is in `ours`, or name|club is (used when a club has been picked, so two people with the same name in different clubs are not mixed up)."""
    k = rg_key(r.get("swimmer"))
    return k in ours or (k + "|" + rg_key(r.get("club"))) in ours

def rg_event_title(ev):
    return re.sub(r"^Event\s+\d+\s*", "", str(ev), flags=re.IGNORECASE).strip(" -\u2013\u2014\t")

def rg_secs(t):
    """Entry time text to seconds for sorting ('1:05.30' -> 65.3); unknown times sort last."""
    m = re.match(r"^\s*(?:(\d+):)?(\d+(?:\.\d+)?)\s*$", str(t or ""))
    return (int(m.group(1) or 0) * 60 + float(m.group(2))) if m else 1e9

def rg_where(r):
    """'Heat 3 · Lane 4', or a note while only the entries are known (no heat sheet yet)."""
    return "Heats not out yet" if r.get("heat") is None else f"Heat {r.get('heat')} · Lane {r.get('lane')}"

def rg_result_line(r):
    """Second line of a swim card: 'Heat 3 · Lane 5 · entry 1:56.17', plus the official time and placing in green once the result is in."""
    base = f"{rg_where(r)} · entry {html.escape(str(r.get('entry_time') or ''))}"
    res = str(r.get("result_time") or "").strip()
    if not res: return base
    plc = str(r.get("placing") or "").strip()
    bad = res.upper() in ("DQ", "DNS", "DNC", "WD")
    return f"{base}<div class='rg-res{' rg-bad' if bad else ''}' style='text-align:left'>{'Result: ' if not bad else ''}{html.escape(res)}{(' · ' + html.escape(plc)) if plc else ''}</div>"

def rg_heats_html(rows, ours):
    """HTML cards, one per heat, for the swims of ONE event. Swimmers in `ours` (name keys) are highlighted."""
    out, by_heat = [], {}
    for r in rows: by_heat.setdefault(r.get("heat"), []).append(r)
    n_heats = len(by_heat)
    for h in sorted(by_heat, key=lambda x: (x is None, x)):
        cells = []
        for r in sorted(by_heat[h], key=(lambda x: rg_secs(x.get("entry_time"))) if h is None else (lambda x: x.get("lane") or 0)):
            mine = rg_is_ours(r, ours)
            res = str(r.get("result_time") or "").strip()
            plc = str(r.get("placing") or "").strip()
            right = (f"<div class='rg-res{' rg-bad' if res.upper() in ('DQ', 'DNS', 'DNC', 'WD') else ''}'>{html.escape(res)}{(' · ' + html.escape(plc)) if plc else ''}</div>" if res
                     else f"<div class='rg-time'>{html.escape(str(r.get('entry_time') or ''))}</div>")
            cells.append(f"<div class='rg-row{' rg-ours' if mine else ''}'><div class='rg-lane'>{html.escape(str(r.get('lane') or ''))}</div>"
                         f"<div><div class='rg-name'>{'⭐ ' if mine else ''}{html.escape(str(r.get('swimmer') or ''))}</div>"
                         f"<div class='rg-club'>{html.escape(str(r.get('club') or ''))} · age {html.escape(str(r.get('age') or ''))}</div></div>{right}</div>")
        title = "ENTRIES (fastest first) · the heats are not out yet" if h is None else f"HEAT {h} of {n_heats}"
        out.append(f"<div class='rg-heat'><div class='rg-heat-title'>{title}</div>{''.join(cells)}</div>")
    return "".join(out)

@st.cache_data(ttl=25)
def load_race_guide(pin):
    """Every swim in this room's published race guide, or None if the table is missing. Pages through it: the database returns 1000 rows at a time."""
    rows, start = [], 0
    try:
        while True:
            r = (supabase.table("live_gala_data").select("id,event_no,event,session,heat,lane,swimmer,club,age,entry_time,achieved_time,official_placement")
                 .eq("room_pin", str(pin)).neq("club", "").order("id").range(start, start + 999).execute())
            for x in (r.data or []):
                h = str(x.get("heat") or "").strip()
                hv = int(h) if h.isdigit() and int(h) > 0 else None
                rows.append({"id": x.get("id"), "event_no": x.get("event_no"), "event": x.get("event"), "session": x.get("session"), "heat": hv,
                             "lane": (x.get("lane") or None) if hv is not None else None, "swimmer": x.get("swimmer"), "club": x.get("club"), "age": x.get("age"),
                             "entry_time": x.get("entry_time"), "result_time": x.get("achieved_time") or None, "placing": x.get("official_placement") or None})
            if len(r.data or []) < 1000: break
            start += 1000
    except Exception:
        return None
    rows.sort(key=lambda g: (g["event_no"] if g["event_no"] is not None else 10**6, g["heat"] if g["heat"] is not None else 10**6, g["lane"] or 0, g["id"] or 0))
    return rows

def load_current_event(pin):
    """The event the Team Manager says the meet has reached (None if not set)."""
    try:
        r = supabase.table("gala_settings").select("current_event").eq("room_pin", str(pin)).execute()
        v = (r.data or [{}])[0].get("current_event")
        return int(v) if v is not None else None
    except Exception:
        return None

def load_session_times(pin):
    """Warm-up / start lines saved with the main gala in the hub (gala_settings.session_times) as {(session, "F"/"M"/""): text}.
    Lines look like '4 F: Warm-up 13:30-13:55, start 14:30' (one gender) or '4: Warm-up 13:30, start 14:30' (everyone).
    A club room has none of its own, so it uses the ones saved with the gala of the same name."""
    try:
        r = supabase.table("gala_settings").select("session_times,meet_name").eq("room_pin", str(pin)).execute()
        row = r.data[0] if r.data else {}
        raw = row.get("session_times") or ""
        nm = str(row.get("meet_name") or "").strip()
        if not str(raw).strip() and nm:
            g = supabase.table("gala_settings").select("session_times").eq("meet_name", nm).neq("session_times", "").limit(1).execute()
            raw = (g.data[0].get("session_times") or "") if g.data else ""
    except Exception:
        return {}
    out = {}
    for line in str(raw).splitlines():
        m = re.match(r"\s*(?:session\s*)?(\d+)\s*(Female|Male|Girls?|Boys?|F|M)?\b\s*[:=|.)-]?\s*(.+)", line, re.I)
        if not m: continue
        g = (m.group(2) or "").lower()
        g = "F" if g[:1] in ("f", "g") else ("M" if g else "")
        out[(m.group(1), g)] = m.group(3).strip()
    return out

def session_time_for(times, session, gender):
    """The line for this swimmer's session: their gender's slot first, else the line for everyone."""
    sk = re.sub(r"\.0$", "", str(session or "").strip())
    return times.get((sk, gender)) or times.get((sk, ""))

def session_times_box(times):
    """Compact, foldable list of warm-up / start times: one row per session, girls and boys side by side (shown only if some are saved).
    Uses st.expander so a parent who folds it away keeps it folded through the 30-second refresh."""
    if not times: return
    _tm = r"\d{1,2}[:.]\d{2}"
    def _bits(v):
        r = re.search(rf"({_tm})\s*[-\u2013\u2014]\s*({_tm})", v) or re.search(rf"warm[- ]?up\s*({_tm})()", v, re.I)
        s_ = re.search(rf"start\w*\s*({_tm})", v, re.I)
        return ((f"{r.group(1)}\u2013{r.group(2)}" if r.group(2) else r.group(1)) if r else ""), (s_.group(1) if s_ else "")
    rows = ""
    for sess in sorted({k[0] for k in times}, key=int):
        parts, start = [], ""
        for (sk, g), v in sorted(((k, v) for k, v in times.items() if k[0] == sess), key=lambda kv: _bits(kv[1])[0] or "99"):
            rng, stt = _bits(v)
            start = start or stt
            who = {"F": "Girls ", "M": "Boys ", "": "Warm-up "}[g]
            parts.append(f"{who}<b>{html.escape(rng)}</b>" if rng else html.escape(v))
        if start: parts.append(f"Start <b>{html.escape(start)}</b>")
        rows += (f"<div style='display:flex; gap:10px; padding:5px 0; border-top:1px solid #334155;'>"
                 f"<div style='color:#facc15; font-weight:800; min-width:26px;'>S{html.escape(sess)}</div>"
                 f"<div style='color:#e2e8f0; font-size:0.9rem;'>{' · '.join(parts)}</div></div>")
    with st.expander("⏰ Warm-up & session times", expanded=True):
        st.markdown(f"<div style='margin-top:-6px;'>{rows}</div>", unsafe_allow_html=True)

def render_race_guide(pin, our_names):
    st.markdown(RG_CSS, unsafe_allow_html=True)
    rows = load_race_guide(pin)
    if rows is None:
        st.info("The race guide is not available yet.")
        return
    if not rows:
        st.info("The race guide has not been published yet. It appears once the Team Manager has loaded the entries or the heat sheet.")
        return
    ours = {rg_key(n) for n in our_names}
    cur = load_current_event(pin)
    events = {}
    for r in rows: events.setdefault(r["event_no"], (r.get("event"), r.get("session") or 1))
    nos = sorted(events)
    st.caption(f"Last updated {datetime.now(ZoneInfo('Europe/London')):%H:%M:%S} · updates every 30 seconds · ⭐ = our swimmers")
    if cur in events:
        nxt = events.get(cur + 1)
        st.markdown(f"<div class='rg-now'><span>RACING NOW</span><br><b>Event {cur} · {html.escape(rg_event_title(events[cur][0]))}</b>"
                    f"{('<br><span>Up next: Event ' + str(cur + 1) + ' · ' + html.escape(rg_event_title(nxt[0])) + '</span>') if nxt else ''}</div>", unsafe_allow_html=True)

    # Pick your club (all its swimmers are highlighted), then optionally your swimmer (only they are highlighted, and their races are listed)
    clubs = sorted({str(r.get("club") or "").strip() for r in rows if str(r.get("club") or "").strip()}, key=str.lower)
    if "rg_club" not in st.session_state:
        _qc = st.query_params.get("gclub", "")
        if _qc not in clubs and ours:   # the room's own swimmers tell us which club this is
            _cnt = {}
            for r in rows:
                if rg_key(r.get("swimmer")) in ours and str(r.get("club") or "").strip(): _cnt[str(r["club"]).strip()] = _cnt.get(str(r["club"]).strip(), 0) + 1
            _qc = max(_cnt, key=_cnt.get) if _cnt else None
        st.session_state["rg_club"] = _qc if _qc in clubs else None
        _qs = st.query_params.get("gswim", "")
        if _qs: st.session_state["rg_swimmer"] = _qs
    if st.session_state.get("rg_club") not in clubs: st.session_state["rg_club"] = None
    club = st.selectbox("🏊 Your club", clubs, index=None, placeholder="Choose your club to highlight its swimmers", key="rg_club")
    names = sorted({str(r.get("swimmer") or "").strip() for r in rows if club and str(r.get("club") or "").strip() == club and str(r.get("swimmer") or "").strip()}, key=str.lower)
    if st.session_state.get("rg_swimmer") not in names: st.session_state["rg_swimmer"] = None
    swimmer = st.selectbox("Your swimmer", names, index=None, placeholder=(f"All {club} swimmers" if club else "Choose a club first"), key="rg_swimmer", disabled=not club)
    for _k, _v in (("gclub", club), ("gswim", swimmer)):
        try:
            if _v: st.query_params[_k] = _v
            elif _k in st.query_params: del st.query_params[_k]
        except Exception: pass
    if club:
        if swimmer: ours = {rg_key(swimmer) + "|" + rg_key(club)}
        else: ours = {rg_key(n) + "|" + rg_key(club) for n in names}
    if swimmer:
        mine_rows = sorted([r for r in rows if rg_is_ours(r, ours)], key=lambda r: r["event_no"])
        st.markdown(f"**{html.escape(swimmer)}: {len(mine_rows)} race{'s' if len(mine_rows) != 1 else ''}**")
        for r in mine_rows:
            icon = "✅" if cur and r["event_no"] < cur else "🔴" if r["event_no"] == cur else "⏳" if cur else ""
            st.markdown(f"<div class='rg-heat rg-ours'><div class='rg-heat-title'>{icon} EVENT {r['event_no']} · {html.escape(rg_event_title(r.get('event')))} · Session {r.get('session') or 1}</div>"
                        f"<div class='rg-club'>{rg_result_line(r)}</div></div>", unsafe_allow_html=True)

    find = st.text_input("🔎 Find a swimmer or club", key="rg_find", placeholder="e.g. Isla or Warrington").strip().lower()
    if len(find) >= 2:
        hits = [r for r in rows if find in str(r.get("swimmer", "")).lower() or find in str(r.get("club", "")).lower()]
        if not hits:
            st.warning("No one found with that name.")
            return
        st.caption(f"{len(hits)} race{'s' if len(hits) != 1 else ''} found" + (" (showing the first 60)" if len(hits) > 60 else ""))
        for r in hits[:60]:
            mine = rg_is_ours(r, ours)
            icon = "✅" if cur and r["event_no"] < cur else "🔴" if r["event_no"] == cur else "⏳" if cur else ""
            st.markdown(f"<div class='rg-heat{' rg-ours' if mine else ''}'><div class='rg-heat-title'>{icon} EVENT {r['event_no']} · {html.escape(rg_event_title(r.get('event')))} · Session {r.get('session') or 1}</div>"
                        f"<div class='rg-name'>{'⭐ ' if mine else ''}<b>{html.escape(str(r.get('swimmer') or ''))}</b> <span class='rg-club'>{html.escape(str(r.get('club') or ''))}</span></div>"
                        f"<div class='rg-club'>{rg_result_line(r)}</div></div>", unsafe_allow_html=True)
        return

    sessions = sorted({events[n][1] for n in nos})
    if st.session_state.get("rg_session") not in sessions:
        st.session_state["rg_session"] = events[cur][1] if cur in events else sessions[0]
    sess = st.radio("Session", sessions, horizontal=True, key="rg_session", format_func=lambda x: f"Session {x}")
    sess_nos = [n for n in nos if events[n][1] == sess]
    if st.session_state.get("rg_event") not in sess_nos:
        st.session_state["rg_event"] = cur if cur in sess_nos else sess_nos[0]
    def _label(n):
        mark = "✅ " if cur and n < cur else "🔴 " if n == cur else ""
        return f"{mark}Event {n} · {rg_event_title(events[n][0])}"
    if cur in events:
        def _jump(): st.session_state["rg_session"], st.session_state["rg_event"] = events[cur][1], cur
        st.button("📍 Jump to the race on now", on_click=_jump, key="rg_jump")
    ev = st.selectbox("Event", sess_nos, format_func=_label, key="rg_event")
    st.markdown(rg_heats_html([r for r in rows if r["event_no"] == ev], ours), unsafe_allow_html=True)

# --- APP UI & LOGIC ---

st.markdown("""
<div class="header-box">
    <div class="header-title">📲 Parent Live Gala Tracker</div>
</div>
""", unsafe_allow_html=True)

# 1. Load Targets (the coaches' app saves these in Supabase, one set per gala room)
@st.cache_data(ttl=300)
def load_room_targets(pin):
    try:
        t_res = supabase.table("target_times").select("*").eq("room_pin", str(pin)).execute()
        t_df = pd.DataFrame(t_res.data or [])
    except Exception:
        return pd.DataFrame()
    if t_df.empty or "event" not in t_df.columns or "gender" not in t_df.columns or "age" not in t_df.columns:
        return pd.DataFrame()
    t_df["event"] = t_df["event"].apply(extract_standard_event)
    t_df["gender"] = t_df["gender"].astype(str).str.strip().str.upper().str[:1].map(lambda g: "F" if g in ("F", "G", "W") else "M")
    t_df["age"] = pd.to_numeric(t_df["age"], errors="coerce")
    return t_df

# --- FETCH URL PARAMETERS ---
url_pin = st.query_params.get("pin", "")
url_swimmer = st.query_params.get("swimmer", "-- Select --")

# 2. Login / PIN (Now uses URL pin as default)
room_pin = st.text_input("Enter Gala PIN provided by Team Manager:", value=url_pin, type="password")

if room_pin:
    # Update the URL automatically when a PIN is entered
    st.query_params["pin"] = room_pin

    # 3. Fetch Live Data
    res = supabase.table("live_gala_data").select("*").eq("room_pin", str(room_pin)).execute()
    _stimes = load_session_times(room_pin)
        
    # The main gala is a room whose rows carry a club name (a club room leaves it blank): open the race guide for every club straight away
    if res.data and any(str(x.get("club") or "").strip() for x in res.data):
        session_times_box(_stimes)
        render_race_guide(room_pin, [])
        st.stop()
    if not res.data:
        st.warning("No data found for this PIN. Check with your Team Manager.")
        st.stop()

# --- FETCH LIVE ANNOUNCEMENTS ---
    announce_res = supabase.table("gala_settings").select("announcement").eq("room_pin", str(room_pin)).execute()
    
    if announce_res.data and announce_res.data[0].get("announcement"):
        active_msg = announce_res.data[0]["announcement"].strip()
        if active_msg:
            st.markdown(f"""
            <div style="background: linear-gradient(90deg, #f59e0b 0%, #fbbf24 100%); color: #0f172a; padding: 16px; border-radius: 12px; margin-bottom: 24px; font-weight: 900; text-align: center; border-left: 8px solid #d97706; box-shadow: 0 4px 6px rgba(0,0,0,0.3); font-size: 1.1rem;">
                🚨 GALA UPDATE: {html.escape(active_msg)}
            </div>
            """, unsafe_allow_html=True)
        
    live_df = pd.DataFrame(res.data)
    target_df = load_room_targets(room_pin)
    has_targets = not target_df.empty
    
    col_mapping = {
        "event": "Event", "session": "Session", "heat": "Heat", 
        "lane": "Lane", "swimmer": "Swimmer", "entry_time": "Entry Time", 
        "achieved_time": "Achieved Time", "official_placement": "Placement",
        "age": "Age", "gender": "Gender"
    }
    live_df.rename(columns={k: v for k, v in col_mapping.items() if k in live_df.columns}, inplace=True)

    # Two views: one swimmer's races, or the race guide for the whole meet
    _view = st.radio("View", ["🏊 My swimmer", "📋 Race guide"], horizontal=True, index=1 if st.query_params.get("view") == "guide" else 0, label_visibility="collapsed", key="view_choice")
    st.query_params["view"] = "guide" if _view == "📋 Race guide" else "swimmer"
    if _view == "📋 Race guide":
        session_times_box(_stimes)
        render_race_guide(room_pin, live_df["Swimmer"].dropna().unique().tolist())
        st.stop()
    
    # 4. Select Swimmer
    swimmers = sorted(live_df["Swimmer"].dropna().unique().tolist())
    
    # Calculate the correct dropdown index based on the URL
    default_index = 0
    if url_swimmer in swimmers:
        default_index = swimmers.index(url_swimmer) + 1
        
    selected_swimmer = st.selectbox("Select Swimmer", ["-- Select --"] + swimmers, index=default_index)
    
    if selected_swimmer != "-- Select --":
        # Update the URL automatically when a swimmer is chosen
        st.query_params["swimmer"] = selected_swimmer
        
        swim_df = live_df[live_df["Swimmer"] == selected_swimmer].copy()
        
        def get_event_num(e_str):
            m = re.search(r'\d+', str(e_str))
            return int(m.group()) if m else 999
            
        swim_df["_event_num"] = swim_df["Event"].apply(get_event_num)
        swim_df = swim_df.sort_values(by=["Session", "_event_num", "Heat", "Lane"])

        st.markdown(f"### Live Races for {selected_swimmer}")
        st.caption(f"Last updated {datetime.now(ZoneInfo('Europe/London')):%H:%M:%S} · updates every 30 seconds")

# --- DAILY TALLY DASHBOARD ---
        total_races = len(swim_df)
        completed_races = 0
        pb_count = 0
        top3_count = 0

        for _, row in swim_df.iterrows():
            entry_str = str(row.get("Entry Time", "NT")).strip()
            achieved_str = str(row.get("Achieved Time", "")).strip()
            placement_str = str(row.get("Placement", "")).strip()

            is_completed = bool(achieved_str and achieved_str.lower() not in ["none", "nan", ""])

            if is_completed:
                completed_races += 1
                
                # Check PB
                entry_sec = time_to_seconds(entry_str)
                achieved_sec = time_to_seconds(achieved_str)
                if entry_sec and achieved_sec and achieved_sec < entry_sec:
                    pb_count += 1
                    
                # Check Top 3
                if re.sub(r'\D', '', placement_str.split('.')[0]) in ["1", "2", "3"]:
                    top3_count += 1

        st.markdown(f"""
        <div style="display: flex; justify-content: space-around; background-color: #1e293b; padding: 15px; border-radius: 12px; margin-bottom: 20px; box-shadow: 0 4px 6px rgba(0,0,0,0.3); border: 1px solid #334155;">
            <div style="text-align: center;"><div style="font-size: 1.5rem;">🏁</div><div style="font-size: 0.8rem; font-weight: bold; color: #94a3b8; margin-top: 4px;">{completed_races} / {total_races} RACES</div></div>
            <div style="text-align: center;"><div style="font-size: 1.5rem;">🌟</div><div style="font-size: 0.8rem; font-weight: bold; color: #4ade80; margin-top: 4px;">{pb_count} PBs</div></div>
            <div style="text-align: center;"><div style="font-size: 1.5rem;">🥇</div><div style="font-size: 0.8rem; font-weight: bold; color: #facc15; margin-top: 4px;">{top3_count} TOP 3</div></div>
        </div>
        """, unsafe_allow_html=True)

        # --- NEXT RACE BOX ---
        _waiting = swim_df[swim_df["Achieved Time"].fillna("").astype(str).str.strip().str.lower().isin(["", "none", "nan"])]
        if not _waiting.empty:
            nr = _waiting.iloc[0]
            _in_marshalling = str(nr.get("in_marshalling", "")).strip().lower() == "true"
            _status = "🚶‍♂️ In marshalling now" if _in_marshalling else "⏳ Not called to marshalling yet"
            _el = str(nr.get("Event", "")).lower()
            _wu = session_time_for(_stimes, nr.get("Session", ""), "F" if ("female" in _el or "girl" in _el or "women" in _el) else "M")
            _sess_line = f'<div style="font-size: 0.9rem; color: #facc15; font-weight: 700; margin-top: 6px;">⏰ {html.escape(_wu)}</div>' if _wu else ""
            st.markdown(f"""
<div style="background: #1e3a8a; border: 2px solid #facc15; border-radius: 12px; padding: 14px 16px; margin-bottom: 20px; text-align: center;">
<div style="font-size: 0.75rem; font-weight: 800; color: #facc15; letter-spacing: 1px;">NEXT RACE</div>
<div style="font-size: 1.3rem; font-weight: 900; color: #ffffff; margin: 4px 0;">{html.escape(extract_standard_event(nr.get("Event", "")))}</div>
<div style="font-size: 0.95rem; color: #cbd5e1; font-weight: 600;">Session {nr.get("Session", "-")} · Heat {nr.get("Heat", "-")} · Lane {nr.get("Lane", "-")}</div>
<div style="font-size: 0.9rem; color: #fb923c; font-weight: 700; margin-top: 6px;">{_status}</div>
{_sess_line}
</div>
            """, unsafe_allow_html=True)
        elif total_races:
            st.success("🎉 All races finished - well done!")
        
        # --- TOGGLE FILTER ---
        filter_choice = st.radio("Filter Races:", ["All", "Upcoming", "Completed"], horizontal=True)
        st.caption("🟢 Finished · 🟠 Still to swim · 🌟 PB = faster than entry time · Unofficial = time logged by our coaches, Official = placing from the results")
        
        # 5. Render the Dashboard Cards
        for _, row in swim_df.iterrows():
            entry_str = str(row.get("Entry Time", "NT")).strip()
            achieved_str = str(row.get("Achieved Time", "")).strip()
            is_completed = bool(achieved_str and achieved_str.lower() not in ["none", "nan", ""])
            clean_evt = extract_standard_event(row.get("Event", ""))
            
            # Apply Filter
            if filter_choice == "Upcoming" and is_completed:
                continue
            if filter_choice == "Completed" and not is_completed:
                continue
            
            is_marshalled = row.get("in_marshalling", False) 
            
            placement_str = str(row.get("Placement", "")).strip()
            has_official_placement = bool(placement_str and placement_str.lower() not in ["none", "nan", ""])
            
            pb_badge_html = ""
            verification_tag = ""
            whatsapp_html = ""
            
            if is_completed:
                display_time = achieved_str
                time_class = "val-achieved"
                
                if has_official_placement:
                    verification_tag = "<div class='tag-official'>✓ OFFICIAL</div>"
                else:
                    verification_tag = "<div class='tag-unofficial'>UNOFFICIAL</div>"
                
                entry_sec = time_to_seconds(entry_str)
                achieved_sec = time_to_seconds(achieved_str)
                is_pb = False
                
                if entry_sec and achieved_sec and achieved_sec < entry_sec:
                    drop = entry_sec - achieved_sec
                    drop_str = f"-{drop:.2f}s" if drop < 60 else f"-{seconds_to_time(drop)}"
                    pb_badge_html = f"<div class='pb-pill'>🌟 PB ({drop_str})</div>"
                    is_pb = True
                
                # Build WhatsApp Share Link
                share_text = f"🌟 {selected_swimmer} just swam a PB in the {clean_evt} with a time of {achieved_str}! 🏊‍♂️🚀" if is_pb else f"🏊‍♂️ {selected_swimmer} just finished the {clean_evt} with a time of {achieved_str}!"
                encoded_text = urllib.parse.quote(share_text)
                whatsapp_url = f"https://wa.me/?text={encoded_text}"
                whatsapp_html = f"<a href='{whatsapp_url}' target='_blank' class='whatsapp-btn'>📱 Share to WhatsApp</a>"
                    
            elif is_marshalled:
                display_time = "🚶‍♂️ MARSHALLING"
                time_class = "val-pending"
            else:
                display_time = "WAITING"
                time_class = "val-entry"

            badge_html = f"<span style='font-weight: 800; font-size: 1.1rem; color: #facc15;'>{html.escape(placement_str)}</span>" if has_official_placement else ""

            st.markdown(f"""
<div class="race-card {'completed' if is_completed else 'pending'}">
<div class="race-top-row">
<div class="race-event-title-group"><span class="race-event">{html.escape(clean_evt)}</span>{badge_html}</div>
<div class="race-heat-lane">Sess {row.get("Session", "-")} | H {row.get("Heat", "-")} | L {row.get("Lane", "-")}</div>
</div>
<div class="race-times-grid">
<div class="time-box"><div class="time-label">Entry Time</div><div class="time-value val-entry">{html.escape(entry_str)}</div></div>
<div class="time-box"><div class="time-label">Achieved Time</div><div class="time-value {time_class}">{html.escape(display_time)}</div>{verification_tag}{pb_badge_html}</div>
</div>
<div class="race-analysis">{get_target_analysis(row, target_df, has_targets)}</div>
{whatsapp_html}
</div>
            """, unsafe_allow_html=True)
            
        if st.button("🔄 Force Refresh"):
            st.rerun()