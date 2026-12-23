import os
import re
import csv
import json
import uuid
from datetime import datetime
import urllib.request
import urllib.error
import streamlit as st

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

st.set_page_config(
    page_title="DHRL Race Control Dispatcher",
    page_icon="🏁",
    layout="centered"
)


def get_secret(key: str, default: str = "") -> str:
    try:
        if key in st.secrets:
            return str(st.secrets[key]).strip()
    except Exception:
        pass
    return os.getenv(key, default).strip()


SERIES_CONFIG = {
    "Motive Truck Series": {
        "results_webhook": get_secret("WEBHOOK_TRUCKS"),
        "standings_webhook": get_secret("WEBHOOK_TRUCKS_STANDINGS"),
        "standings_msg_id": get_secret("TRUCKS_STANDINGS_MSG_ID", ""),
        "logo_file": "Motive_TruckSeries_Logo.png",
        "banner_file": "Motive_TruckSeries_Logo.png",
        "color": 0xD92525,  # Motive Red
        "standings_title": "🏆 SEASON 2 — MOTIVE TRUCK SERIES STANDINGS"
    },
    "Reno Wraps Series": {
        "results_webhook": get_secret("WEBHOOK_RENO"),
        "standings_webhook": get_secret("WEBHOOK_RENO_STANDINGS"),
        "standings_msg_id": get_secret("RENO_STANDINGS_MSG_ID", ""),
        "logo_file": "Reno_WrapsSeries_Logo.png",
        "banner_file": "Reno_WrapsSeries_Logo.png",
        "color": 0x10B981,  # Reno Green
        "standings_title": "🏆 RENO WRAPS SERIES STANDINGS"
    },
    "DHR Cup Series": {
        "results_webhook": get_secret("WEBHOOK_CUP"),
        "standings_webhook": get_secret("WEBHOOK_CUP_STANDINGS"),
        "standings_msg_id": get_secret("CUP_STANDINGS_MSG_ID", ""),
        "logo_file": "DHR_CupSeries_Logo.jpg",
        "banner_file": "DHR_League_Banner31.jpg",
        "color": 0x2563EB,  # DHR Blue
        "standings_title": "🏆 DHR CUP SERIES STANDINGS"
    },
    "Hosted Results": {
        "results_webhook": get_secret("WEBHOOK_HOSTED"),
        "standings_webhook": "",
        "standings_msg_id": "",
        "logo_file": "DHR_League_Banner31.jpg",
        "banner_file": "DHR_League_Banner31.jpg",
        "color": 0xF59E0B,  # Hosted Amber
        "standings_title": ""
    }
}

HOSTED_BANNER_OPTIONS = {
    "Default League Banner (DHR_League_Banner31.jpg)": "DHR_League_Banner31.jpg",
    "Motive Truck Series (Motive_TruckSeries_Logo.png)": "Motive_TruckSeries_Logo.png",
    "Reno Wraps Series (Reno_WrapsSeries_Logo.png)": "Reno_WrapsSeries_Logo.png",
    "DHR Cup Series (DHR_CupSeries_Logo.png)": "DHR_CupSeries_Logo.png",
}

CAR_EMOJIS = {
    "1":  "<:1_:1574295953345613876>",
    "8":  "<:8_:1574300432883253348>",
    "9":  "<:9_:1576687692622594068>",
    "11": "<:11:1574295954922930236>",
    "12": "<:12:1576854189047287878>",
    "13": "<:13:1562378213886267433>",
    "16": "<:16:1574295956655050772>",
    "17": "<:17:1566653111584694432>",
    "18": "<:18:1566660026947608636>",
    "21": "<:21_chrome:1555418568471085086>",
    "22": "<:22:1570972492032381029>",
    "26": "<:26:1574295958638821386>",
    "27": "<:27:1574300419612483594>",
    "30": "<:30:1486897167133180106>",
    "31": "<:31:1566652973625638932>",
    "41": "<:41:1559310744670175394>",
    "42": "<:42:1574295960547500163>",
    "45": "<:45:1574295962208178357>",
    "49": "<:49:1576801577656918036>",
    "55": "<:55:1566652782562377779>",
    "64": "<:64:1558281363210113125>",
    "69": "<:6_nine:1574296146539708447>",
    "77": "<:77:1570192123326889984>",
    "79": "<:79:1574295977236369499>",
    "80": "<:80:1574295946467086396>",
    "81": "<:81:1574295948585205850>",
    "82": "<:82:1574295950355079278>",
    "97": "<:97:1566652935096508606>",
    "99": "<:99:1574295951844311121>",
}

STAGE_POINTS_MAP = {1: 3, 2: 2, 3: 1}
SUPERSPEEDWAY_STAGE_POINTS_MAP = {1: 5, 2: 4, 3: 3, 4: 2, 5: 1}


def nascar_points(pos: int) -> int:
    if pos == 1:
        return 40
    elif 2 <= pos <= 35:
        return 35 - (pos - 2)
    elif 36 <= pos <= 40:
        return 1
    return 0


def format_car_tag(car_num: str) -> str:
    clean_num = str(car_num).replace("#", "").strip()
    return CAR_EMOJIS.get(clean_num, f"#{clean_num}")


def parse_lap_time_str(time_val):
    if not time_val:
        return 999999.0
    val = str(time_val).strip()
    try:
        if ":" in val:
            parts = val.split(":")
            return float(parts[0]) * 60 + float(parts[1])
        return float(val)
    except ValueError:
        return 999999.0


def parse_csv_text(text: str):
    raw_lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not raw_lines:
        return [], "", "Unknown Track"

    meta_blob = " ".join(raw_lines[:6]).lower()
    track_name = "Unknown Track"
    if len(raw_lines) > 1 and "Track" in raw_lines[0]:
        meta_row = next(csv.reader([raw_lines[1]]))
        if len(meta_row) > 1:
            track_name = meta_row[1].replace(" - Oval", "").strip()

    header_idx = 0
    for idx, line in enumerate(raw_lines):
        lower = line.lower()
        if ("pos" in lower or "fin" in lower) and ("driver" in lower or "name" in lower or "cust" in lower):
            header_idx = idx
            break

    reader = csv.DictReader(raw_lines[header_idx:])
    drivers = []

    for r in reader:
        norm = {k.strip().lower(): v.strip() for k, v in r.items() if k and v is not None}

        pos = norm.get("fin pos") or norm.get("pos") or norm.get("position") or norm.get("finishing position") or ""
        start_pos = norm.get("start pos") or norm.get("qual pos") or norm.get("starting position") or pos
        car_num = norm.get("car #") or norm.get("car no") or norm.get("car number") or norm.get("car") or "??"
        raw_name = norm.get("driver") or norm.get("name") or norm.get("display name") or norm.get("cust name") or "Unknown"
        clean_name = re.sub(r"\d+$", "", raw_name).strip()

        fast_lap = (
            norm.get("fastest lap time") or norm.get("fastest lap") or
            norm.get("best lap time") or norm.get("best lap") or norm.get("fast lap") or ""
        )
        laps = (
            norm.get("laps complete") or norm.get("laps completed") or
            norm.get("laps comp") or norm.get("comp laps") or norm.get("laps") or "0"
        )
        interval = norm.get("interval") or norm.get("diff") or norm.get("gap") or "--"
        inc = norm.get("inc") or norm.get("incidents") or "0"
        led = norm.get("laps led") or norm.get("led") or "0"

        if pos and str(pos).isdigit():
            drivers.append({
                "pos": int(pos),
                "start_pos": int(start_pos) if str(start_pos).isdigit() else int(pos),
                "car_num": str(car_num).replace("#", "").strip(),
                "name": clean_name,
                "laps": int(laps) if str(laps).isdigit() else 0,
                "interval": str(interval),
                "inc": int(inc.replace("x", "")) if str(inc).replace("x", "").isdigit() else 0,
                "led": int(led) if str(led).isdigit() else 0,
                "fast_lap": str(fast_lap)
            })

    drivers.sort(key=lambda d: d["pos"])
    return drivers, meta_blob, track_name


def parse_json_text(text: str):
    data = json.loads(text)
    meta_blob = ""
    track_name = "Unknown Track"
    race_results = []

    if isinstance(data, dict):
        meta_blob = f"{data.get('session_name', '')} {data.get('league_name', '')}".lower()
        track_name = data.get("track", {}).get("track_name", "Unknown Track").replace(" - Oval", "").strip()
        sessions = data.get("session_results", [])
        race = next((s for s in sessions if s.get("simsession_type_name") == "Race"), None)
        if not race and sessions:
            race = sessions[-1]
        race_results = race.get("results", []) if race else data.get("results", [])
    elif isinstance(data, list):
        race_results = data

    drivers = []
    for idx, d in enumerate(race_results):
        fin_p = d.get("finish_position", idx)
        start_p = d.get("starting_position", fin_p)
        pos = (fin_p + 1) if isinstance(fin_p, int) else (idx + 1)
        start_pos = (start_p + 1) if isinstance(start_p, int) else pos

        car_num = str(d.get("livery", {}).get("car_number", d.get("car_number", d.get("car_num", "??"))))
        raw_name = d.get("display_name") or d.get("name") or d.get("cust_name") or "Unknown"
        clean_name = re.sub(r"\d+$", "", raw_name).strip()
        laps = d.get("laps_complete", d.get("laps", 0))
        inc = d.get("incidents", d.get("inc", 0))
        led = d.get("laps_lead", d.get("laps_led", d.get("led", 0)))
        interval = str(d.get("interval", "--"))

        best_time_raw = d.get("best_lap_time", 0)
        fast_lap_str = f"{best_time_raw / 10000.0:.3f}" if isinstance(best_time_raw, (int, float)) and best_time_raw > 0 else ""

        drivers.append({
            "pos": int(pos),
            "start_pos": int(start_pos),
            "car_num": car_num,
            "name": clean_name,
            "laps": int(laps) if str(laps).isdigit() else 0,
            "interval": interval,
            "inc": int(inc) if str(inc).isdigit() else 0,
            "led": int(led) if str(led).isdigit() else 0,
            "fast_lap": fast_lap_str
        })

    drivers.sort(key=lambda d: d["pos"])
    return drivers, meta_blob, track_name


def parse_any_payload(raw_text: str):
    stripped = raw_text.lstrip()
    if stripped.startswith("{") or stripped.startswith("["):
        return parse_json_text(stripped)
    return parse_csv_text(raw_text)


def parse_lapchart_payload(raw_text: str) -> dict:
    """Returns {lap_num_int: [(pos_int, car_num_str, name_str), ...]} sorted by pos_int ascending."""
    try:
        text = (raw_text or "").lstrip(chr(0xFEFF)).strip()
        if not text:
            return {}

        lap_map = {}

        def add_entry(lap_val, pos_val, car_val, name_val):
            try:
                lap_num = int(str(lap_val).strip())
                pos_num = int(str(pos_val).strip())
            except (TypeError, ValueError):
                return
            if lap_num < 0 or pos_num <= 0:
                return
            car_clean = str(car_val or "").replace("#", "").strip()
            name_clean = str(name_val or "").strip()
            if not name_clean and not car_clean:
                return
            lap_map.setdefault(lap_num, []).append((pos_num, car_clean, name_clean))

        if text.startswith("{") or text.startswith("["):
            data = json.loads(text)
            if isinstance(data, dict) and isinstance(data.get("lapData"), list):
                for pos_idx, row_dict in enumerate(data["lapData"], start=1):
                    if isinstance(row_dict, dict):
                        for k, entry in row_dict.items():
                            if k.startswith("lap_") and isinstance(entry, dict):
                                lap_val = entry.get("lap_number")
                                if lap_val is None:
                                    lap_val = k[4:]
                                pos_val = entry.get("lap_position", pos_idx)
                                car_val = entry.get("car_number", "")
                                name_val = entry.get("display_name") or entry.get("name") or ""
                                add_entry(lap_val, pos_val, car_val, name_val)
                for lap_num in lap_map:
                    lap_map[lap_num].sort(key=lambda x: x[0])
                return lap_map
            rows = []
            if isinstance(data, list):
                rows = data
            elif isinstance(data, dict):
                for key in ("lap_chart", "laps", "data", "results", "chunk_info"):
                    candidate = data.get(key)
                    if isinstance(candidate, list):
                        rows = candidate
                        break
                    if isinstance(candidate, dict):
                        nested = None
                        for subkey in ("lap_chart", "laps", "data", "results", "rows"):
                            if isinstance(candidate.get(subkey), list):
                                nested = candidate[subkey]
                                break
                        if nested is not None:
                            rows = nested
                            break
                        for k_lap, v_list in candidate.items():
                            if isinstance(v_list, list):
                                for entry in v_list:
                                    if isinstance(entry, dict):
                                        entry_copy = dict(entry)
                                        if "lap" not in entry_copy and "lap_number" not in entry_copy:
                                            entry_copy["lap"] = k_lap
                                        rows.append(entry_copy)
                        if rows:
                            break

            def first_present(d, keys):
                for k in keys:
                    if k in d and d[k] is not None and str(d[k]).strip() != "":
                        return d[k]
                return None

            for item in rows:
                if not isinstance(item, dict):
                    continue
                lap_v = first_present(item, ("lap", "lap_number", "lap_num"))
                pos_v = first_present(item, ("pos", "position", "running_pos", "lap_position", "rank"))
                car_v = first_present(item, ("car_num", "car_number", "number"))
                if car_v is None and isinstance(item.get("livery"), dict):
                    car_v = item["livery"].get("car_number")
                name_v = first_present(item, ("name", "display_name", "driver", "cust_name"))
                add_entry(lap_v, pos_v, car_v, name_v)
        else:
            raw_lines = [line.strip() for line in text.splitlines() if line.strip()]
            if not raw_lines:
                return {}
            header_idx = 0
            for idx, line in enumerate(raw_lines):
                lower = line.lower()
                if "lap" in lower and ("pos" in lower or "rank" in lower or "driver" in lower or "name" in lower or "cust" in lower):
                    header_idx = idx
                    break
            reader = csv.DictReader(raw_lines[header_idx:])
            for r in reader:
                norm = {k.strip().lower(): v.strip() for k, v in r.items() if k and v is not None}
                lap_v = norm.get("lap") or norm.get("lap #") or norm.get("lap_num") or norm.get("lap number") or ""
                pos_v = norm.get("pos") or norm.get("position") or norm.get("running pos") or norm.get("rank") or ""
                name_v = norm.get("name") or norm.get("driver") or norm.get("display_name") or norm.get("display name") or ""
                car_v = norm.get("car #") or norm.get("car_num") or norm.get("car number") or norm.get("number") or norm.get("#") or ""
                add_entry(lap_v, pos_v, car_v, name_v)

        for lap_num in lap_map:
            lap_map[lap_num].sort(key=lambda x: x[0])
        return lap_map
    except Exception:
        return {}


def detect_hosted_banner(meta_blob: str) -> str:
    if "truck" in meta_blob or "motive" in meta_blob:
        return "Motive Truck Series (Motive_TruckSeries_Logo.png)"
    if "reno" in meta_blob or "xfinity" in meta_blob or "o'reilly" in meta_blob:
        return "Reno Wraps Series (Reno_WrapsSeries_Logo.png)"
    if "cup" in meta_blob or "next gen" in meta_blob:
        return "DHR Cup Series (DHR_CupSeries_Logo.png)"
    return "Default League Banner (DHR_League_Banner31.jpg)"


def fetch_discord_standings_message(webhook_url: str, message_id: str):
    if not webhook_url or not message_id:
        return None
    url = f"{webhook_url.rstrip('/')}/messages/{message_id.strip()}"
    req = urllib.request.Request(url, headers={"User-Agent": "DHRL-RaceControl-CloudDispatcher"}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            embeds = data.get("embeds", [])
            if embeds:
                return embeds[0].get("description", "")
    except Exception:
        return None
    return None


def _extract_car_from_tag(tag_raw: str) -> str:
    tag_clean = (tag_raw or "").strip()
    emoji_match = re.search(r"<:([a-zA-Z0-9_~]+):\d+>", tag_clean) or re.search(r":([a-zA-Z0-9_~]+):", tag_clean)
    if emoji_match:
        raw_name = emoji_match.group(1)
        for k, v in CAR_EMOJIS.items():
            if f":{raw_name}:" in str(v):
                return k
        digit_match = re.search(r"(\d+)", raw_name)
        if digit_match:
            return digit_match.group(1)
        return "??"
    return tag_clean.replace("#", "").strip() or "??"


def parse_existing_standings_text(desc_text: str):
    """Parses ALL prior drivers (so non-starters never drop off) and race winners."""
    drivers_state = {}
    winners_blocks = []

    if not desc_text:
        return drivers_state, winners_blocks

    desc_text = re.sub(r"\n*🕒\s*\*\*Current as of:.*$", "", desc_text, flags=re.DOTALL).strip()

    parts = re.split(r"🏁\s*\*\*(?:Season 2 )?Race Winners\*\*", desc_text)
    table_part = parts[0]
    winners_part = parts[1] if len(parts) > 1 else ""

    for line in table_part.splitlines():
        line = line.strip()
        m = re.match(
            r"^\d+\s*\|\s*(.+?)\s*\*\*(.+?)\*\*\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|\s*\*\*(\d+)\*\*",
            line
        )
        if m:
            tag_raw, name, wins, starts, pts = m.groups()
            resolved_car = _extract_car_from_tag(tag_raw)

            drivers_state[name.strip()] = {
                "car_num": resolved_car,
                "wins": int(wins),
                "starts": int(starts),
                "pts": int(pts)
            }

    if winners_part:
        cleaned_winners = winners_part.strip().replace(" 🏆", "\n\n🏆")
        blocks = [b.strip() for b in cleaned_winners.split("\n\n") if b.strip() and "Pending" not in b]
        for b in blocks:
            def _replace_winner_shortcode(m_w):
                car = _extract_car_from_tag(m_w.group(0))
                return format_car_tag(car) if car != "??" else m_w.group(0)
            winners_blocks.append(re.sub(r"(?m)^:([a-zA-Z0-9_~]+):(?=\s)", _replace_winner_shortcode, b))

    return drivers_state, winners_blocks


def post_discord_multipart(webhook_url, payload_dict, files_list):
    boundary = f"----DHRLBoundary{uuid.uuid4().hex}"
    body = bytearray()

    body.extend(f"--{boundary}\r\n".encode("utf-8"))
    body.extend(b'Content-Disposition: form-data; name="payload_json"\r\n')
    body.extend(b"Content-Type: application/json\r\n\r\n")
    body.extend(json.dumps(payload_dict).encode("utf-8"))
    body.extend(b"\r\n")

    for idx, (filename, file_path, mime_type) in enumerate(files_list):
        with open(file_path, "rb") as f:
            file_bytes = f.read()
        body.extend(f"--{boundary}\r\n".encode("utf-8"))
        body.extend(f'Content-Disposition: form-data; name="files[{idx}]"; filename="{filename}"\r\n'.encode("utf-8"))
        body.extend(f"Content-Type: {mime_type}\r\n\r\n".encode("utf-8"))
        body.extend(file_bytes)
        body.extend(b"\r\n")

    body.extend(f"--{boundary}--\r\n".encode("utf-8"))

    req = urllib.request.Request(
        webhook_url,
        data=bytes(body),
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "User-Agent": "DHRL-RaceControl-CloudDispatcher"
        },
        method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, resp.read().decode("utf-8", errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", errors="ignore")
    except Exception as e:
        return 0, str(e)


def send_json_webhook(webhook_url: str, payload_dict: dict, edit_message_id: str = ""):
    if edit_message_id.strip():
        url = f"{webhook_url.rstrip('/')}/messages/{edit_message_id.strip()}"
        method = "PATCH"
    else:
        sep = "&" if "?" in webhook_url else "?"
        url = f"{webhook_url}{sep}wait=true"
        method = "POST"

    req = urllib.request.Request(
        url,
        data=json.dumps(payload_dict).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "User-Agent": "DHRL-RaceControl-CloudDispatcher"
        },
        method=method
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw_resp = resp.read().decode("utf-8", errors="ignore")
            msg_id = ""
            if raw_resp:
                try:
                    msg_id = json.loads(raw_resp).get("id", "")
                except Exception:
                    pass
            return resp.status, msg_id, ""
    except urllib.error.HTTPError as e:
        return e.code, "", e.read().decode("utf-8", errors="ignore")
    except Exception as e:
        return 0, "", str(e)


# --- UI HEADER ---
st.title("🏁 DRAFT HOUSE RACING LEAGUE")
st.caption("Cloud Race Control • Official Results & Championship Standings")

required_pin = get_secret("STAFF_PIN")
if required_pin:
    entered_pin = st.text_input("🔒 DHRL Staff Passcode", type="password", placeholder="Enter staff PIN to unlock...")
    if entered_pin != required_pin:
        st.info("Enter the DHRL Staff Passcode to access Race Control.")
        st.stop()

selected_series = st.radio(
    "Target Series / Discord Channel:",
    options=list(SERIES_CONFIG.keys()),
    horizontal=True
)

tab_upload, tab_paste = st.tabs([
    "📁 Drag & Drop CSV / JSON File",
    "📋 Paste Raw CSV / JSON Text"
])

raw_input_text = ""
detected_sub_id = "Official Event"

with tab_upload:
    uploaded_file = st.file_uploader(
        "Drag the CSV/JSON file here (or click Browse files)",
        type=["csv", "json"],
        key="file_uploader_input"
    )
    if uploaded_file is not None:
        raw_input_text = uploaded_file.getvalue().decode("utf-8-sig", errors="ignore")
        for part in uploaded_file.name.split("_"):
            if part.isdigit() and len(part) >= 7:
                detected_sub_id = part
                break

with tab_paste:
    pasted_text = st.text_area(
        "Paste raw CSV or JSON text directly below:",
        height=180,
        placeholder='Start Time,Track,Series,Hosted Session Name\n"2026-11-16T00:00:35Z","Texas Motor Speedway - Oval",...',
        key="raw_text_input"
    )
    if pasted_text.strip() and not raw_input_text:
        raw_input_text = pasted_text

if raw_input_text.strip():
    try:
        drivers, meta_blob, detected_track = parse_any_payload(raw_input_text)
    except Exception as parse_err:
        st.error(f"❌ Error reading CSV/JSON data: {parse_err}")
        st.stop()

    if not drivers:
        st.error("❌ Could not parse any driver results from that input.")
        st.stop()

    col_meta1, col_meta2 = st.columns(2)
    with col_meta1:
        subsession_id = st.text_input("Subsession ID:", value=detected_sub_id)
    with col_meta2:
        track_display = st.text_input("Track Name:", value=detected_track)

    chosen_hosted_banner = None
    if selected_series == "Hosted Results":
        default_banner_label = detect_hosted_banner(meta_blob)
        banner_keys = list(HOSTED_BANNER_OPTIONS.keys())
        chosen_label = st.selectbox(
            "Hosted Results Bottom Banner:",
            options=banner_keys,
            index=banner_keys.index(default_banner_label)
        )
        chosen_hosted_banner = HOSTED_BANNER_OPTIONS[chosen_label]

    # --- EXCLUDE ANNOUNCER / RACE CONTROL ---
    exclude_options = [f"#{d['car_num']} {d['name']}" for d in drivers]
    excluded_drivers = st.multiselect(
        "🎙️ Announcer / Race Control (Exclude from Results & Points):",
        options=exclude_options,
        default=[],
        help="Select any driver number(s) acting as announcer or race control for this race. Their row, points, start, and awards eligibility will be removed.",
    )
    if excluded_drivers:
        excluded_set = set(excluded_drivers)
        drivers = [d for d in drivers if f"#{d['car_num']} {d['name']}" not in excluded_set]
        for idx, d in enumerate(drivers, start=1):
            d["pos"] = idx
        st.info(f"Excluded from results & points: {', '.join(excluded_drivers)}")
        if not drivers:
            st.warning("All drivers were excluded. Deselect at least one driver to generate results.")
            st.stop()

    # --- STAGE RACING CONFIGURATION ---
    st.divider()
    st.subheader("🏁 Stage Racing Options")

    has_stages = st.checkbox(
        "This race had Stage(s) (3/2/1 pts standard; 5/4/3/2/1 pts on Superspeedways)",
        value=False
    )

    is_superspeedway = False
    stage_bonus_by_driver = {}
    stage_summary_lines = []
    stage_validation_errors = []

    if has_stages:
        default_superspeedway = any(k in track_display.lower() for k in ("daytona", "talladega", "atlanta"))
        is_superspeedway = st.checkbox(
            "Superspeedway Stage Points (Top 5: 5 / 4 / 3 / 2 / 1 pts)",
            value=default_superspeedway
        )
        active_stage_map = SUPERSPEEDWAY_STAGE_POINTS_MAP if is_superspeedway else STAGE_POINTS_MAP

        lapchart_file = st.file_uploader(
            "Optional: Upload iRacing Lap Chart (CSV/JSON) to auto-fill stage finishers",
            type=["csv", "json"],
            key="lapchart_uploader_input",
            help="Enter each Stage Lap # below and positions 1st–3rd (or 1st–5th on Superspeedways) will auto-select from that lap."
        )
        lapchart_by_lap = {}
        if lapchart_file is not None:
            lapchart_text = lapchart_file.getvalue().decode("utf-8-sig", errors="ignore")
            lapchart_by_lap = parse_lapchart_payload(lapchart_text)
            if lapchart_by_lap:
                st.caption(f"📄 Loaded lap chart with {len(lapchart_by_lap)} lap(s) for stage auto-fill.")
            else:
                st.warning("⚠️ Could not parse any lap chart rows from that file. Select stage finishers manually below.")

        num_stages = st.number_input(
            "How many Stages did this race have?",
            min_value=1,
            max_value=5,
            value=2,
            step=1
        )

        driver_choices = ["-- Select Driver --"] + [f"#{d['car_num']} {d['name']}" for d in drivers]
        choice_to_name = {f"#{d['car_num']} {d['name']}": d["name"] for d in drivers}
        choice_to_car = {f"#{d['car_num']} {d['name']}": d["car_num"] for d in drivers}
        driver_by_norm_name = {d["name"].rstrip("0123456789").strip().lower(): f"#{d['car_num']} {d['name']}" for d in drivers if d.get("name")}
        driver_by_car_num = {str(d["car_num"]).replace("#", "").strip(): f"#{d['car_num']} {d['name']}" for d in drivers if d.get("car_num")}

        ordinal_map = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th", 5: "5th"}

        for s_idx in range(1, int(num_stages) + 1):
            st.markdown(f"**Stage {s_idx} Details** *(Required)*")
            picks = []

            def sync_stage_autofill(clean_lap_val):
                auto_picks = []
                if clean_lap_val.isdigit() and int(clean_lap_val) in lapchart_by_lap:
                    seen_auto = set()
                    for _, lc_car, lc_name in lapchart_by_lap[int(clean_lap_val)]:
                        norm_lc_name = str(lc_name).rstrip("0123456789").strip().lower()
                        clean_lc_car = str(lc_car).replace("#", "").strip()
                        matched_label = driver_by_norm_name.get(norm_lc_name)
                        if not matched_label and clean_lc_car:
                            matched_label = driver_by_car_num.get(clean_lc_car)
                        if matched_label and matched_label not in seen_auto:
                            seen_auto.add(matched_label)
                            auto_picks.append(matched_label)
                        if len(auto_picks) >= len(active_stage_map):
                            break
                    sig = (clean_lap_val, lapchart_file.name if lapchart_file is not None else "", tuple(excluded_drivers), is_superspeedway)
                    if st.session_state.get(f"_stage_autosig_{s_idx}") != sig:
                        for pos in active_stage_map:
                            st.session_state[f"stage_{s_idx}_p{pos}"] = auto_picks[pos - 1] if (pos - 1) < len(auto_picks) else "-- Select Driver --"
                        st.session_state[f"_stage_autosig_{s_idx}"] = sig
                else:
                    st.session_state.pop(f"_stage_autosig_{s_idx}", None)
                for pos in active_stage_map:
                    sel_k = f"stage_{s_idx}_p{pos}"
                    if sel_k in st.session_state and st.session_state[sel_k] not in driver_choices:
                        st.session_state[sel_k] = "-- Select Driver --"

            if not is_superspeedway:
                c_lap, c_p1, c_p2, c_p3 = st.columns([1, 1.5, 1.5, 1.5])
                with c_lap:
                    stage_lap = st.text_input(
                        f"Stage {s_idx} Lap # *",
                        placeholder="e.g., 40",
                        key=f"stage_lap_{s_idx}"
                    )
                clean_lap = stage_lap.strip()
                sync_stage_autofill(clean_lap)
                for col, (pos, pts) in zip((c_p1, c_p2, c_p3), active_stage_map.items()):
                    with col:
                        pt_label = "pt" if pts == 1 else "pts"
                        pick = st.selectbox(
                            f"{ordinal_map[pos]} (+{pts} {pt_label})",
                            options=driver_choices,
                            key=f"stage_{s_idx}_p{pos}"
                        )
                        picks.append((pos, pick, pts))
            else:
                stage_lap = st.text_input(
                    f"Stage {s_idx} Lap # *",
                    placeholder="e.g., 40",
                    key=f"stage_lap_{s_idx}"
                )
                clean_lap = stage_lap.strip()
                sync_stage_autofill(clean_lap)
                stage_cols = st.columns(5)
                for col, (pos, pts) in zip(stage_cols, active_stage_map.items()):
                    with col:
                        pt_label = "pt" if pts == 1 else "pts"
                        pick = st.selectbox(
                            f"{ordinal_map[pos]} (+{pts} {pt_label})",
                            options=driver_choices,
                            key=f"stage_{s_idx}_p{pos}"
                        )
                        picks.append((pos, pick, pts))

            if not clean_lap or not clean_lap.isdigit() or int(clean_lap) <= 0:
                stage_validation_errors.append(f"Stage {s_idx}: Enter a valid Stage Lap number.")

            chosen_names_in_stage = []
            stage_line_parts = []

            for rank, pick_label, bonus_pts in picks:
                if pick_label == "-- Select Driver --":
                    stage_validation_errors.append(f"Stage {s_idx}: Select the {ordinal_map[rank]} place finisher.")
                else:
                    d_name = choice_to_name[pick_label]
                    d_car = choice_to_car[pick_label]
                    if d_name in chosen_names_in_stage:
                        stage_validation_errors.append(f"Stage {s_idx}: {d_name} cannot finish in two positions in the same stage.")
                    chosen_names_in_stage.append(d_name)
                    stage_bonus_by_driver[d_name] = stage_bonus_by_driver.get(d_name, 0) + bonus_pts
                    stage_line_parts.append(f"{rank}. #{d_car} {d_name} (+{bonus_pts})")

            if clean_lap.isdigit() and len(stage_line_parts) == len(active_stage_map):
                stage_summary_lines.append(f"> 🏁 **Stage {s_idx} (Lap {clean_lap}):** " + " | ".join(stage_line_parts))

        if stage_validation_errors:
            for err in stage_validation_errors:
                st.warning(f"⚠️ {err}")

    # --- COMPUTE RACE RESULTS & AWARDS ---
    total_starters = len(drivers)
    for d in drivers:
        d["pos_diff"] = d["start_pos"] - d["pos"]

    hard_charger = max(drivers, key=lambda d: d["pos_diff"], default=None)
    biggest_drop = min(drivers, key=lambda d: d["pos_diff"], default=None)

    hc_name = hard_charger["name"][:15] if hard_charger else "None"
    hc_gain = f"+{hard_charger['pos_diff']}" if hard_charger and hard_charger["pos_diff"] > 0 else "0"

    bd_name = biggest_drop["name"][:15] if biggest_drop else "None"
    bd_loss = f"{biggest_drop['pos_diff']}" if biggest_drop and biggest_drop["pos_diff"] < 0 else "0"

    most_led = max(drivers, key=lambda d: d["led"], default=None)
    led_name = most_led["name"][:15] if most_led else "None"
    led_count = most_led["led"] if most_led else 0

    fast_candidates = [d for d in drivers if d.get("fast_lap") and parse_lap_time_str(d["fast_lap"]) < 999999.0]
    if fast_candidates:
        fast_driver = min(fast_candidates, key=lambda d: parse_lap_time_str(d["fast_lap"]))
        fast_str = f"{fast_driver['fast_lap']} ({fast_driver['name'][:12]})"
    else:
        fast_str = "N/A"

    p2 = drivers[1] if len(drivers) > 1 else None
    mov_str = p2["interval"] if p2 else "N/A"
    if mov_str.startswith("-"):
        mov_str = f"+{mov_str.lstrip('-')}"
    if not mov_str.endswith("s") and "." in mov_str:
        mov_str = f"{mov_str}s"

    leader_laps = max((d["laps"] for d in drivers), default=0)
    finishers = [d for d in drivers if d["laps"] > 0 and d["laps"] >= (leader_laps * 0.50)]
    if finishers:
        min_inc = min(d["inc"] for d in finishers)
        clean_finishers = [d["name"][:14] for d in finishers if d["inc"] == min_inc]
        clean_str = f"{clean_finishers[0]} ({min_inc}x)"
    else:
        clean_str = "None"

    header_lines = ["```text", "P   #   DRIVER            LAPS  INTERVAL  INC", "-" * 43]
    row_lines = []
    char_count = sum(len(x) + 1 for x in header_lines) + 10

    for idx, d in enumerate(drivers):
        pos = str(d["pos"])
        num = str(d["car_num"])
        name = str(d["name"])[:16]
        laps = str(d["laps"])
        raw_int = str(d["interval"]).strip()

        if pos == "1" or raw_int in ["0.000", "-00.000", "0", ""]:
            interval = "WINNER"
        elif raw_int.endswith("L") or "lap" in raw_int.lower():
            interval = raw_int.replace(" ", "")
        elif raw_int.replace(".", "").replace("-", "").isdigit():
            interval = f"+{raw_int.lstrip('-')}s"[:8]
        else:
            interval = raw_int[:8]

        inc = f"{d['inc']}x"
        row_str = f"{pos:<3} #{num:<3} {name:<17} {laps:<5} {interval:<9} {inc}"

        if char_count + len(row_str) + 35 > 1000:
            remaining = len(drivers) - idx
            row_lines.append(f"... +{remaining} more drivers")
            break

        row_lines.append(row_str)
        char_count += len(row_str) + 1

    standings_block = "\n".join(header_lines + row_lines + ["```"])

    starters_content = f"> 🟢 **{total_starters} Drivers** took the green flag."
    awards_content = (
        f"> ⚡ **Hard Charger:** {hc_name} (`{hc_gain}`)\n"
        f"> 👑 **Most Laps Led:** {led_name} (`{led_count} laps`)\n"
        f"> 🔻 **Biggest Drop:** {bd_name} (`{bd_loss}`)\n"
        f"> ⏱️ **Fastest Lap:** `{fast_str}`\n"
        f"> ⏱️ **Margin of Victory:** `{mov_str}`\n"
        f"> 🛡️ **Cleanest Driver:** {clean_str}"
    )

    # --- SECTION 1: RACE RESULTS ---
    st.divider()
    st.subheader("1️⃣ Official Race Results")

    with st.expander("📋 Preview Race Results Embed", expanded=False):
        st.markdown(f"**Title:** 🏁 Official Results — Subsession `{subsession_id}`")
        st.markdown(awards_content)
        if stage_summary_lines:
            st.markdown("\n".join(stage_summary_lines))
        st.markdown(standings_block)

    def dispatch_results():
        if has_stages and stage_validation_errors:
            st.error("❌ Please complete all required Stage Lap and Stage Finisher fields above before posting!")
            return False

        config = SERIES_CONFIG[selected_series]
        webhook_url = config.get("results_webhook", "")
        if not webhook_url:
            st.error(f"❌ Missing results webhook for {selected_series} in Streamlit Secrets!")
            return False

        logo_target = config["logo_file"]
        banner_target = chosen_hosted_banner if chosen_hosted_banner else config["banner_file"]

        logo_path = os.path.join(BASE_DIR, logo_target)
        if not os.path.exists(logo_path):
            logo_target = "DHR_League_Banner31.jpg"
            logo_path = os.path.join(BASE_DIR, logo_target)

        banner_path = os.path.join(BASE_DIR, banner_target)
        if not os.path.exists(banner_path):
            banner_target = "DHR_League_Banner31.jpg"
            banner_path = os.path.join(BASE_DIR, banner_target)

        author_obj = {"name": f"Draft House Racing League • {selected_series}"}
        if os.path.exists(logo_path):
            author_obj["icon_url"] = f"attachment://{logo_target}"

        fields = [
            {"name": "🏁 Field Starters", "value": starters_content[:1024], "inline": False},
            {"name": "🏆 Race Awards & Highlights", "value": awards_content[:1024], "inline": False},
        ]
        if stage_summary_lines:
            fields.append({
                "name": "🏁 Stage Results (5-4-3-2-1 Bonus Pts)" if is_superspeedway else "🏁 Stage Results (3-2-1 Bonus Pts)",
                "value": "\n".join(stage_summary_lines)[:1024],
                "inline": False
            })
        fields.append({"name": "📋 Official Standings", "value": standings_block[:1024], "inline": False})

        embed = {
            "author": author_obj,
            "title": f"🏁 Official Results — Subsession `{subsession_id}`",
            "color": config["color"],
            "fields": fields,
            "footer": {"text": "Draft House Racing League • Official Session Results"},
        }

        if os.path.exists(banner_path):
            embed["image"] = {"url": f"attachment://{banner_target}"}

        def get_mime(fname):
            return "image/png" if fname.lower().endswith(".png") else "image/jpeg"

        files_list = []
        if logo_target == banner_target:
            if os.path.exists(logo_path):
                files_list.append((logo_target, logo_path, get_mime(logo_target)))
        else:
            if os.path.exists(logo_path):
                files_list.append((logo_target, logo_path, get_mime(logo_target)))
            if os.path.exists(banner_path):
                files_list.append((banner_target, banner_path, get_mime(banner_target)))

        status_code, err_text = post_discord_multipart(webhook_url, {"embeds": [embed]}, files_list)
        if status_code in (200, 204):
            st.success(f"🏁 KA-CHOW!! Race Results dispatched to **{selected_series}**!")
            return True
        else:
            st.error(f"❌ Discord Error {status_code}: {err_text[:150]}")
            return False

    if st.button("🚦 Post Race Results Only", use_container_width=True):
        with st.spinner("Dispatching Race Results..."):
            dispatch_results()

    # --- SECTION 2: CHAMPIONSHIP STANDINGS (1 PINNED POST EDITED IN-PLACE) ---
    config = SERIES_CONFIG[selected_series]
    standings_webhook = config.get("standings_webhook", "")

    if standings_webhook:
        st.divider()
        st.subheader(f"2️⃣ {selected_series} Standings Update")

        col_s1, col_s2 = st.columns([2, 1])
        with col_s1:
            existing_msg_id = st.text_input(
                "Pinned Standings Message ID (Edits that 1 post week-to-week):",
                value=config.get("standings_msg_id", ""),
                help="Once set in Streamlit Secrets (TRUCKS_STANDINGS_MSG_ID), this edits your single Standings post automatically every week."
            )
        with col_s2:
            score_zero_laps = st.checkbox(
                "Award points to 0-lap DNS?",
                value=True,
                help="Checked = 0-lap entries still receive finishing position points. Unchecked = 0 pts."
            )

        prior_desc = fetch_discord_standings_message(standings_webhook, existing_msg_id) if existing_msg_id.strip() else ""
        if existing_msg_id.strip() and prior_desc is None:
            st.warning("⚠️ Could not fetch that Message ID from Discord—paste prior standings in the Advanced box below so non-racers aren't dropped.")

        with st.expander("🛠️ Advanced: View / Paste Prior Standings Text (Optional)", expanded=False):
            manual_prior = st.text_area(
                "Loaded from your pinned Discord post (or paste prior standings here to merge):",
                value=prior_desc or "",
                height=160
            )

        base_drivers, base_winners = parse_existing_standings_text(manual_prior)
        race_num = len(base_winners) + 1
        race_label = st.text_input("Race Label for Winners List:", value=f"Race {race_num} — {track_display}")

        with st.expander("⚖️ Optional: One-Time Base Points Override (keeps stage points)", expanded=False):
            col_ov1, col_ov2 = st.columns([2, 1])
            with col_ov1:
                override_driver = st.selectbox(
                    "Driver to override base race points:",
                    options=["None"] + [d["name"] for d in drivers],
                    index=0
                )
            with col_ov2:
                override_base_pts = st.number_input(
                    "Replacement base pts:",
                    min_value=0,
                    max_value=100,
                    value=nascar_points(3),
                    step=1
                )

        if override_driver != "None":
            st.info(f"⚖️ Override active: **{override_driver}** base race points set to **{int(override_base_pts)}** (stage points still added).")

        with st.expander("🗑️ Optional: Remove Driver from Standings", expanded=False):
            removable_drivers = sorted(set(base_drivers.keys()) | {d["name"] for d in drivers})
            remove_driver = st.selectbox(
                "Driver to remove from standings (all others unchanged):",
                options=["None"] + removable_drivers,
                index=0
            )

        if remove_driver != "None":
            st.warning(f"🗑️ Removal active: **{remove_driver}** will be removed from the posted standings (all other drivers unchanged).")

        updated_drivers = {k: dict(v) for k, v in base_drivers.items()}
        winner_entry = None

        for d in drivers:
            name = d["name"]
            if name not in updated_drivers:
                updated_drivers[name] = {
                    "car_num": d["car_num"],
                    "wins": 0,
                    "starts": 0,
                    "pts": 0,
                    "last_fin": 99
                }

            if override_driver != "None" and name == override_driver:
                base_pts = int(override_base_pts)
            else:
                base_pts = 0 if (d["laps"] == 0 and not score_zero_laps) else nascar_points(d["pos"])
            bonus_pts = stage_bonus_by_driver.get(name, 0) if has_stages else 0

            updated_drivers[name]["car_num"] = d["car_num"]
            updated_drivers[name]["starts"] += 1
            updated_drivers[name]["pts"] += (base_pts + bonus_pts)
            updated_drivers[name]["last_fin"] = d["pos"]

            if d["pos"] == 1:
                updated_drivers[name]["wins"] += 1
                tag = format_car_tag(d["car_num"])
                winner_entry = f"🏆 **{race_label}**\n{tag} {name}"

        if remove_driver != "None":
            updated_drivers.pop(remove_driver, None)

        sorted_drivers = sorted(
            updated_drivers.items(),
            key=lambda x: (-x[1]["pts"], -x[1]["wins"], x[1].get("last_fin", 99), x[1]["starts"])
        )

        std_lines = ["**POS | DRIVER | WINS | STARTS | PTS**  "]
        for idx, (d_name, d_info) in enumerate(sorted_drivers, 1):
            tag = format_car_tag(d_info["car_num"])
            std_lines.append(
                f"{idx} | {tag} **{d_name}** | {d_info['wins']} | {d_info['starts']} | **{d_info['pts']}**  "
            )

        std_lines.append("\n━━━━━━━━━━━━━━━━━━━━\n")
        std_lines.append("🏁 **Season 2 Race Winners**  \n")
        for wb in base_winners:
            std_lines.append(f"{wb}  \n")
        if winner_entry:
            std_lines.append(f"{winner_entry}  \n")

        today_str = datetime.now().strftime("%b %d, %Y")
        current_as_of_line = f"🕒 **Current as of:** {race_label} ({today_str})"
        std_lines.append(f"\n{current_as_of_line}")

        final_standings_desc = "\n".join(std_lines).strip()

        with st.expander("📊 Preview Updated Championship Standings (1-Post View)", expanded=True):
            st.markdown(final_standings_desc)

        update_in_place = st.checkbox(
            "Edit existing Discord standings post in-place (Recommended: keeps 1 single standings post)",
            value=bool(existing_msg_id.strip())
        )

        def dispatch_standings():
            if has_stages and stage_validation_errors:
                st.error("❌ Please complete all required Stage Lap and Stage Finisher fields above before posting!")
                return False

            embed_payload = {
                "embeds": [
                    {
                        "author": {"name": f"Draft House Racing League • {selected_series}"},
                        "title": config["standings_title"],
                        "description": final_standings_desc[:4096],
                        "color": config["color"],
                        "footer": {"text": f"Draft House Racing League • Current as of {race_label}"}
                    }
                ]
            }
            target_edit_id = existing_msg_id.strip() if update_in_place else ""
            s_code, new_msg_id, err = send_json_webhook(standings_webhook, embed_payload, target_edit_id)
            if s_code in (200, 204):
                st.success(f"🏆 Standings updated in **{selected_series}** ({current_as_of_line})!")
                if new_msg_id and not target_edit_id:
                    st.info(
                        f"📌 **Lock In Your 1-Post Standings ID:** `{new_msg_id}`\n\n"
                        f"Add `TRUCKS_STANDINGS_MSG_ID = \"{new_msg_id}\"` to Streamlit Secrets so every future week automatically edits this exact post!"
                    )
                return True
            else:
                st.error(f"❌ Standings Dispatch Error {s_code}: {err[:150]}")
                return False

        col_btn1, col_btn2 = st.columns(2)
        with col_btn1:
            if st.button("🏆 Post / Update Standings Only", use_container_width=True):
                with st.spinner("Updating Standings..."):
                    dispatch_standings()
        with col_btn2:
            if st.button("🚀 FINISH RACE CONTROL (Results + Standings)", type="primary", use_container_width=True):
                with st.spinner("Dispatching Results & Updating Standings..."):
                    ok1 = dispatch_results()
                    ok2 = dispatch_standings()
                    if ok1 and ok2:
                        st.balloons()

# --- STANDALONE: REMOVE DRIVER ONLY (NO RACE CSV / NO POINTS ADDED) ---
config = SERIES_CONFIG[selected_series]
_std_webhook = config.get("standings_webhook", "")
if _std_webhook:
    st.divider()
    with st.expander("🗑️ Remove Driver Only (No Race Points Added)", expanded=False):
        st.caption("Edits the pinned Discord standings post in-place to remove one driver. No race CSV required and no points, wins, or starts are added to anyone else.")
        rm_msg_id = st.text_input(
            "Pinned Standings Message ID (Remove Only):",
            value=config.get("standings_msg_id", ""),
            key="rm_only_msg_id",
        )
        rm_prior = fetch_discord_standings_message(_std_webhook, rm_msg_id) if rm_msg_id.strip() else ""
        if rm_msg_id.strip() and rm_prior is None:
            st.warning("⚠️ Could not fetch that Message ID from Discord.")
        elif rm_prior:
            rm_drivers, rm_winners = parse_existing_standings_text(rm_prior)
            if not rm_drivers:
                st.warning("No drivers found in the pinned standings message.")
            else:
                rm_target = st.selectbox(
                    "Driver to remove:",
                    options=["None"] + sorted(rm_drivers.keys()),
                    index=0,
                    key="rm_only_driver",
                )
                if rm_target != "None":
                    kept_drivers = {k: dict(v) for k, v in rm_drivers.items() if k != rm_target}
                    kept_sorted = sorted(
                        kept_drivers.items(),
                        key=lambda x: (-x[1]["pts"], -x[1]["wins"], x[1].get("last_fin", 99), x[1]["starts"])
                    )
                    rm_lines = ["**POS | DRIVER | WINS | STARTS | PTS**  "]
                    for idx, (d_name, d_info) in enumerate(kept_sorted, 1):
                        tag = format_car_tag(d_info["car_num"])
                        rm_lines.append(
                            f"{idx} | {tag} **{d_name}** | {d_info['wins']} | {d_info['starts']} | **{d_info['pts']}**  "
                        )
                    rm_lines.append("\n━━━━━━━━━━━━━━━━━━━━\n")
                    rm_lines.append("🏁 **Season 2 Race Winners**  \n")
                    for wb in rm_winners:
                        rm_lines.append(f"{wb}  \n")
                    as_of_match = re.search(r"🕒\s*\*\*Current as of:\*\*[^\n]*", rm_prior)
                    if as_of_match:
                        rm_lines.append(f"\n{as_of_match.group(0)}")
                    rm_final_desc = "\n".join(rm_lines).strip()

                    st.warning(f"Removing **{rm_target}** only. All other drivers keep their exact wins, starts, and points.")
                    st.markdown(rm_final_desc)

                    if st.button("🗑️ Remove Driver & Update Standings Post", type="primary", key="rm_only_btn"):
                        embed_payload = {
                            "embeds": [
                                {
                                    "author": {"name": f"Draft House Racing League • {selected_series}"},
                                    "title": config["standings_title"],
                                    "description": rm_final_desc[:4096],
                                    "color": config["color"],
                                }
                            ]
                        }
                        with st.spinner(f"Removing {rm_target} from standings..."):
                            s_code, _, err = send_json_webhook(_std_webhook, embed_payload, rm_msg_id.strip())
                        if s_code in (200, 204):
                            st.success(f"✅ Removed **{rm_target}** from **{selected_series}** standings!")
                        else:
                            st.error(f"❌ Standings Update Error {s_code}: {err[:150]}")
