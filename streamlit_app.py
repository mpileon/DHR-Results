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
        "color": 0xD92525,
        "standings_title": "🏆 SEASON 2 — MOTIVE TRUCK SERIES STANDINGS"
    },
    "Reno Wraps Series": {
        "results_webhook": get_secret("WEBHOOK_RENO"),
        "standings_webhook": get_secret("WEBHOOK_RENO_STANDINGS"),
        "standings_msg_id": get_secret("RENO_STANDINGS_MSG_ID", ""),
        "logo_file": "Reno_WrapsSeries_Logo.png",
        "banner_file": "Reno_WrapsSeries_Logo.png",
        "color": 0x10B981,
        "standings_title": "🏆 RENO WRAPS SERIES STANDINGS"
    },
    "DHR Cup Series": {
        "results_webhook": get_secret("WEBHOOK_CUP"),
        "standings_webhook": get_secret("WEBHOOK_CUP_STANDINGS"),
        "standings_msg_id": get_secret("CUP_STANDINGS_MSG_ID", ""),
        "logo_file": "DHR_CupSeries_Logo.jpg",
        "banner_file": "DHR_League_Banner31.jpg",
        "color": 0x2563EB,
        "standings_title": "🏆 DHR CUP SERIES STANDINGS"
    },
    "Hosted Results": {
        "results_webhook": get_secret("WEBHOOK_HOSTED"),
        "standings_webhook": "",
        "standings_msg_id": "",
        "logo_file": "DHR_League_Banner31.jpg",
        "banner_file": "DHR_League_Banner31.jpg",
        "color": 0xF59E0B,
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
    "9":  "<:9_:1566653069662494813>",
    "11": "<:11:1574295954922930236>",
    "12": "<:12:1566653171483545651>",
    "13": "<:13:1562378213886267433>",
    "16": "<:16:1574295956655050772>",
    "17": "<:17:1566653111584694432>",
    "18": "<:18:1566660026947608636>",
    "21": "<:21_chrome:1555418568471085086>",
    "22": "<:22:1566652856105439413>",
    "26": "<:26:1574295958638821386>",
    "27": "<:27:1574300419612483594>",
    "30": "<:30:1486897167133180106>",
    "31": "<:31:1566652973625638932>",
    "41": "<:41:1566652901265514586>",
    "42": "<:42:1574295960547500163>",
    "45": "<:45:1574295962208178357>",
    "49": "<:49:1576801577656918036>",
    "55": "<:55:1566652782562377779>",
    "64": "<:64:1558281363210113125>",
    "69": "<:69_:1574296146539708447>",
    "77": "<:77:1566653027664793680>",
    "79": "<:79:1574295977236369499>",
    "80": "<:80:1574295946467086396>",
    "81": "<:81:1574295948585205850>",
    "82": "<:82:1574295950355079278>",
    "97": "<:97:1566652935096508606>",
    "99": "<:99:1574295951844311121>",
}

STAGE_POINTS_SCALE = [10, 9, 8, 7, 6, 5, 4, 3, 2, 1]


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


def format_iracing_interval(raw_int, pos: int, leader_laps: int, driver_laps: int) -> str:
    if pos == 1:
        return "WINNER"
    if leader_laps > 0 and driver_laps < leader_laps:
        diff_laps = leader_laps - driver_laps
        return f"-{diff_laps}L"
    if isinstance(raw_int, (int, float)):
        if raw_int <= 0:
            return "--"
        # iRacing JSON stores interval in 1/10,000th seconds (e.g., 286 -> 0.028s)
        return f"+{raw_int / 10000.0:.3f}s"[:8]
    s = str(raw_int).strip()
    if s in ["0.000", "-00.000", "0", ""]:
        return "WINNER"
    if s.endswith("L") or "lap" in s.lower():
        return s.replace(" ", "")
    if s.replace(".", "").replace("-", "").isdigit():
        return f"+{s.lstrip('-')}s"[:8]
    return s[:8]


def parse_csv_text(text: str):
    raw_lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not raw_lines:
        return [], "", "Unknown Track", "", None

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
    return drivers, meta_blob, track_name, "", None


def parse_json_text(text: str):
    raw_obj = json.loads(text)
    data = raw_obj.get("data", raw_obj) if isinstance(raw_obj, dict) else raw_obj
    meta_blob = ""
    track_name = "Unknown Track"
    sub_id_from_json = ""
    lap_chart_rows = None
    race_results = []

    if isinstance(data, dict):
        if data.get("subsession_id"):
            sub_id_from_json = str(data.get("subsession_id"))

        # FORMAT A: iRacing Desktop App Lap-Chart JSON (contains "lapData")
        if "lapData" in data and isinstance(data["lapData"], list):
            lap_chart_rows = data["lapData"]
            meta_blob = "dhrl motive truck series"
            for row in lap_chart_rows:
                if isinstance(row, dict) and "finishing_position" in row:
                    race_results.append(row["finishing_position"])

        # FORMAT B: iRacing Web Portal Event Result JSON (contains "session_results")
        else:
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
        raw_interval = d.get("interval", "--")

        best_time_raw = d.get("best_lap_time", 0)
        fast_lap_str = f"{best_time_raw / 10000.0:.3f}" if isinstance(best_time_raw, (int, float)) and best_time_raw > 0 else ""

        drivers.append({
            "pos": int(pos),
            "start_pos": int(start_pos),
            "car_num": car_num,
            "name": clean_name,
            "laps": int(laps) if str(laps).isdigit() else 0,
            "interval": raw_interval,
            "inc": int(inc) if str(inc).isdigit() else 0,
            "led": int(led) if str(led).isdigit() else 0,
            "fast_lap": fast_lap_str
        })

    drivers.sort(key=lambda d: d["pos"])
    return drivers, meta_blob, track_name, sub_id_from_json, lap_chart_rows


def parse_any_payload(raw_text: str):
    stripped = raw_text.lstrip()
    if stripped.startswith("{") or stripped.startswith("["):
        return parse_json_text(stripped)
    return parse_csv_text(raw_text)


def extract_stage_top10_from_lap_chart(lap_chart_rows: list, target_lap: int):
    """Reads P1 through P10 running order at `lap_{target_lap}` directly from iRacing lapData."""
    if not lap_chart_rows or target_lap <= 0:
        return []
    lap_key = f"lap_{target_lap}"
    ordered_drivers = []
    for row in lap_chart_rows[:10]:
        entry = row.get(lap_key)
        if isinstance(entry, dict):
            raw_name = entry.get("display_name") or entry.get("name") or ""
            clean_name = re.sub(r"\d+$", "", raw_name).strip()
            car_num = str(entry.get("car_number", "??")).strip()
            if clean_name:
                ordered_drivers.append((clean_name, car_num))
    return ordered_drivers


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


def parse_existing_standings_text(desc_text: str):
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
            emoji_match = re.search(r"<:([a-zA-Z0-9_~]+):\d+>", tag_raw)
            if emoji_match:
                resolved_car = emoji_match.group(1).split("_")[0]
            else:
                resolved_car = tag_raw.replace("#", "").strip() or "??"

            drivers_state[name.strip()] = {
                "car_num": resolved_car,
                "wins": int(wins),
                "starts": int(starts),
                "pts": int(pts)
            }

    if winners_part:
        cleaned_winners = winners_part.strip().replace(" 🏆", "\n\n🏆")
        blocks = [b.strip() for b in cleaned_winners.split("\n\n") if b.strip() and "Pending" not in b]
        winners_blocks.extend(blocks)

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
        "Drag the iRacing CSV or Lap-Chart JSON file here (or click Browse files)",
        type=["csv", "json"],
        key="file_uploader_input"
    )
    if uploaded_file is not None:
        raw_input_text = uploaded_file.getvalue().decode("utf-8-sig", errors="ignore")
        for part in re.split(r"[_.-]", uploaded_file.name):
            if part.isdigit() and len(part) >= 7:
                detected_sub_id = part
                break

with tab_paste:
    pasted_text = st.text_area(
        "Paste raw CSV or JSON text directly below:",
        height=180,
        placeholder='Paste iRacing CSV or iracing-lap-chart-*.json contents here...',
        key="raw_text_input"
    )
    if pasted_text.strip() and not raw_input_text:
        raw_input_text = pasted_text

if raw_input_text.strip():
    try:
        drivers, meta_blob, detected_track, sub_from_json, lap_chart_rows = parse_any_payload(raw_input_text)
    except Exception as parse_err:
        st.error(f"❌ Error reading CSV/JSON data: {parse_err}")
        st.stop()

    if not drivers:
        st.error("❌ Could not parse any driver results from that input.")
        st.stop()

    if sub_from_json:
        detected_sub_id = sub_from_json

    if lap_chart_rows is not None:
        st.success(f"✅ **iRacing Lap-Chart JSON detected!** ({len(drivers)} drivers • Full lap-by-lap stage data ready)")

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

    # --- COMPUTE RACE RESULTS & AWARDS ---
    total_starters = len(drivers)
    leader_laps = max((d["laps"] for d in drivers), default=0)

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
    mov_str = format_iracing_interval(p2["interval"], 2, leader_laps, p2["laps"]) if p2 else "N/A"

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
        interval = format_iracing_interval(d["interval"], d["pos"], leader_laps, d["laps"])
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
        st.markdown(standings_block)

    def dispatch_results():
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

        embed = {
            "author": author_obj,
            "title": f"🏁 Official Results — Subsession `{subsession_id}`",
            "color": config["color"],
            "fields": [
                {"name": "🏁 Field Starters", "value": starters_content[:1024], "inline": False},
                {"name": "🏆 Race Awards & Highlights", "value": awards_content[:1024], "inline": False},
                {"name": "📋 Official Standings", "value": standings_block[:1024], "inline": False},
            ],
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

        # --- REQUIRED STAGE LAPS & STAGE POINTS (SECTION 11.2) ---
        stage_bonus = {}
        stage_validation_error = ""

        st.markdown("#### 🏁 Stage Breaks & Stage Points (Section 11.2)")
        has_stages = st.checkbox("This race ran with Stage Breaks (Required for official points races)", value=True)

        if has_stages:
            col_lap1, col_lap2 = st.columns(2)
            with col_lap1:
                s1_lap = st.number_input(
                    "Stage 1 End Lap (Required) *:",
                    min_value=0,
                    max_value=max(leader_laps, 500),
                    value=0,
                    step=1,
                    help="Enter the exact lap Stage 1 ended (e.g., 30). Must be greater than 0."
                )
            with col_lap2:
                s2_lap = st.number_input(
                    "Stage 2 End Lap (Required) *:",
                    min_value=0,
                    max_value=max(leader_laps, 500),
                    value=0,
                    step=1,
                    help="Enter the exact lap Stage 2 ended (e.g., 60). Must be greater than Stage 1 Lap."
                )

            if s1_lap <= 0 or s2_lap <= 0:
                stage_validation_error = "⚠️ **Required:** Enter both **Stage 1 End Lap** and **Stage 2 End Lap** above (e.g., `30` and `60`) before posting Standings."
                st.warning(stage_validation_error)
            elif s2_lap <= s1_lap:
                stage_validation_error = "⚠️ **Stage 2 End Lap** must be greater than **Stage 1 End Lap**."
                st.warning(stage_validation_error)
            else:
                # CASE A: Lap-Chart JSON uploaded -> Auto-extract Stage 1 & Stage 2 Top 10!
                if lap_chart_rows is not None:
                    s1_auto = extract_stage_top10_from_lap_chart(lap_chart_rows, int(s1_lap))
                    s2_auto = extract_stage_top10_from_lap_chart(lap_chart_rows, int(s2_lap))

                    if not s1_auto or not s2_auto:
                        stage_validation_error = f"⚠️ Lap {s1_lap} or Lap {s2_lap} was not found in the uploaded lap chart (race completed {leader_laps} laps)."
                        st.error(stage_validation_error)
                    else:
                        col_preview_s1, col_preview_s2 = st.columns(2)
                        with col_preview_s1:
                            s1_lines = [f"**Stage 1 (Lap {int(s1_lap)}) Top 10:**"]
                            for idx, (d_name, c_num) in enumerate(s1_auto):
                                pts_award = STAGE_POINTS_SCALE[idx]
                                stage_bonus[d_name] = stage_bonus.get(d_name, 0) + pts_award
                                s1_lines.append(f"{idx+1}. `#{c_num}` {d_name} (**+{pts_award}**)")
                            st.info("\n".join(s1_lines))

                        with col_preview_s2:
                            s2_lines = [f"**Stage 2 (Lap {int(s2_lap)}) Top 10:**"]
                            for idx, (d_name, c_num) in enumerate(s2_auto):
                                pts_award = STAGE_POINTS_SCALE[idx]
                                stage_bonus[d_name] = stage_bonus.get(d_name, 0) + pts_award
                                s2_lines.append(f"{idx+1}. `#{c_num}` {d_name} (**+{pts_award}**)")
                            st.info("\n".join(s2_lines))

                # CASE B: Plain CSV uploaded -> Manual Top-10 Selector for those two laps
                else:
                    st.caption(f"Select the Top 10 finishers in order (P1 = 10 pts → P10 = 1 pt) for **Lap {int(s1_lap)}** and **Lap {int(s2_lap)}** (or upload `iracing-lap-chart-*.json` to auto-fill):")
                    driver_choices = [f"#{d['car_num']} {d['name']}" for d in drivers]
                    choice_to_name = {f"#{d['car_num']} {d['name']}": d["name"] for d in drivers}
                    col_st1, col_st2 = st.columns(2)

                    with col_st1:
                        s1_top10 = st.multiselect(
                            f"Stage 1 (Lap {int(s1_lap)}) Top 10:",
                            options=driver_choices,
                            max_selections=10,
                            key="stage1_top10"
                        )
                        for idx, label_choice in enumerate(s1_top10):
                            d_name = choice_to_name[label_choice]
                            stage_bonus[d_name] = stage_bonus.get(d_name, 0) + STAGE_POINTS_SCALE[idx]

                    with col_st2:
                        s2_top10 = st.multiselect(
                            f"Stage 2 (Lap {int(s2_lap)}) Top 10:",
                            options=driver_choices,
                            max_selections=10,
                            key="stage2_top10"
                        )
                        for idx, label_choice in enumerate(s2_top10):
                            d_name = choice_to_name[label_choice]
                            stage_bonus[d_name] = stage_bonus.get(d_name, 0) + STAGE_POINTS_SCALE[idx]

        # Start from ALL existing drivers so anyone who didn't race this week stays on the board!
        base_drivers, base_winners = parse_existing_standings_text(manual_prior)
        race_num = len(base_winners) + 1
        race_label = st.text_input("Race Label for Winners List:", value=f"Race {race_num} — {track_display}")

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

            pts_earned = 0 if (d["laps"] == 0 and not score_zero_laps) else nascar_points(d["pos"])
            pts_earned += stage_bonus.get(name, 0)

            updated_drivers[name]["car_num"] = d["car_num"]
            updated_drivers[name]["starts"] += 1
            updated_drivers[name]["pts"] += pts_earned
            updated_drivers[name]["last_fin"] = d["pos"]

            if d["pos"] == 1:
                updated_drivers[name]["wins"] += 1
                tag = format_car_tag(d["car_num"])
                winner_entry = f"🏆 **{race_label}**\n{tag} {name}"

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
            if stage_validation_error:
                st.error(stage_validation_error)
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
            if st.button("🏆 Post / Update Standings Only", use_container_width=True, disabled=bool(stage_validation_error)):
                with st.spinner("Updating Standings..."):
                    dispatch_standings()
        with col_btn2:
            if st.button("🚀 FINISH RACE CONTROL (Results + Standings)", type="primary", use_container_width=True, disabled=bool(stage_validation_error)):
                with st.spinner("Dispatching Results & Updating Standings..."):
                    ok1 = dispatch_results()
                    ok2 = dispatch_standings()
                    if ok1 and ok2:
                        st.balloons()
