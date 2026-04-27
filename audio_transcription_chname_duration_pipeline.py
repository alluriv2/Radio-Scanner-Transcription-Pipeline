import json
import os
from pathlib import Path

import paramiko
import whisper


BASE_DIR = Path(__file__).resolve().parent

with open(BASE_DIR / "data_server_config.json", "r") as f:
    config = json.load(f)

HOST = config["sftp"]["host"]
PORT = config["sftp"]["port"]
USERNAME = config["sftp"]["username"]
PASSWORD = config["sftp"]["password"]

  
def safe_name(name):
    return name.strip().replace(" ", "_").replace("/", "_")


def get_local_metadata_dir(station):
    return BASE_DIR / "data" / f"{station}_data"


def get_filtered_output_file(station, channel):
    output_dir = BASE_DIR / "filtered_json" / station
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir / f"{channel}_filtered.txt"


def get_final_output_file(station, channel):
    output_dir = BASE_DIR / "appended_json" / station
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir / f"{channel}.txt"


def get_recordings_dir(station, channel):
    local_dir = BASE_DIR / "recordings" / station / channel
    local_dir.mkdir(parents=True, exist_ok=True)
    return local_dir


# ---------- LIST CHANNELS ----------
def list_channels(local_dir):
    channels = set()

    for file in os.listdir(local_dir):
        if not file.endswith(".txt"):
            continue

        file_path = os.path.join(local_dir, file)
        with open(file_path, "r", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue

                try:
                    data = json.loads(line)
                except Exception:
                    continue

                ch = data.get("chname")
                if ch and len(ch.strip()) >= 3:
                    channels.add(ch.strip())

    return sorted(channels)


# ---------- FILTER METADATA TO NDJSON ----------
def filter_metadata_to_ndjson(local_dir, selected_ch, min_duration, min_avgrf, filtered_output_file):
    count = 0

    with open(filtered_output_file, "w", encoding="utf-8") as out_f:
        for file in os.listdir(local_dir):
            if not file.endswith(".txt"):
                continue

            file_path = os.path.join(local_dir, file)

            with open(file_path, "r", encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue

                    try:
                        data = json.loads(line)
                    except Exception:
                        continue

                    if data.get("chname") != selected_ch:
                        continue

                    path_val = data.get("path")
                    dur = data.get("duration")
                    avgrf = data.get("avgrf")

                    if path_val is None or dur is None or avgrf is None:
                        continue

                    try:
                        if float(dur) >= min_duration and float(avgrf) >= min_avgrf:
                            out_f.write(json.dumps(data, ensure_ascii=False) + "\n")
                            count += 1
                    except Exception:
                        continue

    print(f"\nFiltered records: {count}")
    print(f"Filtered NDJSON saved to: {filtered_output_file}")


# ---------- DOWNLOAD ONE FILE ----------
def download_one_recording(record, station, channel, sftp, recordings_dir):
    path_val = record.get("path")
    if not path_val:
        return None

    remote_path = f"/{station}/vox/{path_val}"
    local_file = recordings_dir / Path(path_val).name

    try:
        if not local_file.exists():
            sftp.get(remote_path, str(local_file))
            print(f"Downloaded: {local_file.name}")
    except Exception as e:
        print(f"Download failed: {remote_path}")
        print(e)
        return None

    return local_file


# ---------- TRANSCRIBE FROM FILTERED NDJSON ----------
def transcribe_from_filtered_ndjson(filtered_output_file, final_output_file, station, channel, model_size="base"):
    model = whisper.load_model(model_size)
    recordings_dir = get_recordings_dir(station, channel)

    transport = paramiko.Transport((HOST, PORT))
    transport.connect(username=USERNAME, password=PASSWORD)
    sftp = paramiko.SFTPClient.from_transport(transport)

    success_count = 0

    with open(filtered_output_file, "r", encoding="utf-8") as in_f, \
         open(final_output_file, "w", encoding="utf-8") as out_f:

        for idx, line in enumerate(in_f, start=1):
            if not line.strip():
                continue

            try:
                record = json.loads(line)
            except Exception:
                continue

            print(f"\nProcessing record {idx}")

            local_file = download_one_recording(record, station, channel, sftp, recordings_dir)
            if local_file is None:
                continue

            print(f"Transcribing: {local_file.name}")

            try:
                size = local_file.stat().st_size
                print(f"File size: {size} bytes")
            except Exception as e:
                print(f"File access failed: {local_file}")
                print(e)
                continue

            if size == 0:
                print(f"Skipping empty file: {local_file}")
                continue

            try:
                result = model.transcribe(str(local_file))
            except Exception as e:
                print(f"Transcription failed: {local_file}")
                print(e)
                continue

            record["transcript"] = result["text"].strip()
            record["whisper_output"] = result

            out_f.write(json.dumps(record, ensure_ascii=False) + "\n")
            success_count += 1

    sftp.close()
    transport.close()

    print(f"\nFinal NDJSON saved to: {final_output_file}")
    print(f"Total successful records: {success_count}")


# ---------- MAIN ----------
if __name__ == "__main__":
    station = input("\nEnter station (ct0 or ny0): ").strip().lower()

    if station not in ["ct0", "ny0"]:
        print("Invalid station.")
        raise SystemExit

    local_dir = get_local_metadata_dir(station)

    if not local_dir.exists():
        print("Run download_metadata.py first.")
        raise SystemExit

    print("\nGetting available channels...")
    channels = list_channels(str(local_dir))
    for ch in channels:
        print(ch)

    selected_ch = input("\nEnter channel name: ").strip()

    if selected_ch not in channels:
        print("Invalid channel.")
        raise SystemExit

    dur_input = input("Enter minimum duration (default 10): ").strip()
    avgrf_input = input("Enter minimum avgrf (default 0.05): ").strip()

    min_duration = float(dur_input) if dur_input else 10.0
    min_avgrf = float(avgrf_input) if avgrf_input else 0.05

    safe_ch = safe_name(selected_ch)

    filtered_output_file = get_filtered_output_file(station, safe_ch)
    final_output_file = get_final_output_file(station, safe_ch)

    print("\nFiltering metadata...")
    filter_metadata_to_ndjson(
        local_dir=str(local_dir),
        selected_ch=selected_ch,
        min_duration=min_duration,
        min_avgrf=min_avgrf,
        filtered_output_file=filtered_output_file
    )

    print("\nDownloading and transcribing from filtered NDJSON...")
    transcribe_from_filtered_ndjson(
        filtered_output_file=filtered_output_file,
        final_output_file=final_output_file,
        station=station,
        channel=safe_ch,
        model_size="base"
    )