# Radio Scanner Transcription Pipeline

This project implements a pipeline for extracting structured subsets from radio scanner data collected across multiple stations (New York and Connecticut). The source data consists of continuous multi-channel recordings accompanied by metadata describing each transmission.

For a given channel, the pipeline filters metadata based on simple quality thresholds (such as duration and RF signal strength), retrieves the corresponding audio segments, and performs transcription using Whisper. The processing is incremental, allowing metadata, audio, and transcription stages to be executed independently.

The output is a structured NDJSON dataset where each record retains the original transmission metadata and includes the corresponding transcript and full transcription output. This format keeps each record self-contained and easy to work with.

The resulting dataset serves as a foundation for downstream analysis, including search, temporal pattern analysis, and future modeling or NLP tasks.

---

## System Architecture

The pipeline follows a simple staged design that separates metadata processing from audio retrieval. Rather than downloading all recordings upfront, filtering is performed on metadata first, and only the corresponding audio segments are retrieved.

At a high level, the pipeline operates in two stages: metadata-driven filtering followed by selective audio processing and transcription.

```
  ┌─────────────────────────────────────────────────┐
  │                   SFTP Server                   │
  │         /station/data/     /station/vox/        │
  │         metadata logs      MP3 archive          │
  └──────────────┬──────────────────────┬───────────┘
                 │                      │
          pull all logs          fetch on demand
                 │                      │
                 ▼                      │
         ┌──────────────┐               │
         │    data/     │               │
         │  NDJSON logs │               │
         └──────┬───────┘               │
                │                       │
        filter: channel,                │
        duration, avgrf                 │
                │                       │
                ▼                       │
         ┌──────────────┐               │
         │filtered_json/├───────────────┘
         │  qualifying  │
         │   records    │
         └──────┬───────┘
                │
                ▼
         ┌──────────────┐
         │ recordings/  │
         │  local MP3s  │
         └──────┬───────┘
                │
         Whisper (base)
                │
                ▼
    ┌────────────────────────────┐
    │       appended_json/       │
    │  metadata + transcript +   │
    │  whisper_output  (NDJSON)  │
    └────────────────────────────┘
```
### Design Considerations

These design choices reflect how the pipeline is structured for efficient data handling and scalability:

- **Metadata-first filtering**  
  Filtering is applied prior to audio retrieval, reducing network transfer and downstream processing overhead.

- **Separation of concerns**  
  Metadata ingestion, filtering, audio retrieval, and transcription are implemented as distinct stages, improving modularity and maintainability.

- **Selective data retrieval**  
  Audio is retrieved only for records that satisfy filtering criteria, minimizing unnecessary I/O operations.

- **Streaming-oriented output format**  
  Output is written in NDJSON format, enabling incremental processing and scalability without requiring full dataset loading.

---

## Repository Structure

This architecture is reflected directly in the repository layout, where each directory corresponds to a stage in the pipeline.

```
.
├── download_metadata.py                                # metadata ingestion
├── audio_transcription_chname_duration_pipeline.py     # filtering, audio retrieval, transcription
├── data_server_config.json.example                     # credential template
├── requirements.txt
│
├── data/                                               # raw metadata logs by station 
├── filtered_json/                                      # channel-filtered NDJSON records 
├── recordings/                                         # downloaded MP3s by station/channel 
└── appended_json/                                      # final output with transcripts
```

Data directories are excluded from version control due to their size and are reproducible from the source system. The structure mirrors the pipeline flow: raw metadata → filtered subsets → audio retrieval → final transcribed dataset.

---

## Dependencies

With the structure in place, the pipeline requires only a minimal set of dependencies to run.

### macOS

```bash
pip install -r requirements.txt
brew install ffmpeg
```

---

## Configuration

To connect the pipeline to the data source, SFTP access is configured through a local configuration file.

```json
{
  "sftp": {
    "host": "your.sftp.host",
    "port": 22,
    "username": "your_username",
    "password": "your_password"
  }
}
```

| Field | Description | Example |
|---|---|---|
| `host` | SFTP server hostname or IP address | `scanner.example.com` or `192.168.1.10` |
| `port` | SFTP port (default is typically 22) | `22` |
| `username` | Username used to authenticate with the server | `scanner_user` |
| `password` | Password associated with the username | `s3cr3t` |

Both scripts read this configuration file at runtime, allowing the pipeline to operate without additional setup once credentials are provided.

---

## Running

With dependencies installed and configuration in place, the pipeline can be executed in two stages.

### Download metadata

```bash
python download_metadata.py
```

Retrieves daily NDJSON metadata logs from `/ct0/data` and `/ny0/data` and stores them locally. The script skips files that already exist, so it can be run repeatedly without duplicating downloads.

---

### Build the transcribed dataset

```bash
python audio_transcription_chname_duration_pipeline.py
```

The pipeline operates in two stages: filtering and transcription.

Execution begins by selecting a station (`ct0` or `ny0`) and enumerating available channels from the metadata. After choosing a channel, filtering thresholds can be specified for duration and RF signal strength.

Filtering scans all metadata files and selects records that match the chosen channel and satisfy required fields (duration, avgrf, path). The resulting subset is written to a filtered dataset, which serves as a stable intermediate representation.

Transcription then proceeds over this filtered set. For each record, the corresponding audio file is retrieved from the SFTP server (if not already available locally) and processed using the Whisper base model. The generated transcript, along with the full Whisper output, is appended to the original metadata record.

The final output is written as an NDJSON file, where each entry combines the original transmission metadata with its transcription. Invalid or unreadable audio files are skipped, allowing the pipeline to continue without interruption.

---

## Record Schema

Each output record retains the original metadata with two additional fields:

- `transcript` — plain-text output from Whisper  
- `whisper_output` — full transcription result including segments and detected language  

A representative record is shown below:

```json
{
  "chname": "canton sheriff",
  "freq": 155115000,
  "started": 1708495359.77,
  "ended": 1708495373.61,
  "duration": 14.2065,
  "avgrf": 0.4704,
  "path": "155_115000/20240221/20240221010239_20240221010253_1_2.mp3",
  "tones": { "ctcss": 164.0625, "tones": [] },
  "transcript": "He had a caller with me...",
  "whisper_output": {
    "text": "...",
    "segments": [...],
    "language": "en"
  }
}

```
---

## Target Channels

The following channel names were selected to extract focused subsets from the `ny0` station. These channels represent the primary sources of interest for building the transcribed dataset.

| Channel | Agency |
|---|---|
| `Potsdam PD` | Potsdam Police Department |
| `canton sheriff` | Canton Sheriff's Office |
| `ptd fd` | Potsdam Fire Department |
| `trp B base` | NY State Police — Troop B |

---

## Limitations

As implemented, the pipeline reflects a minimal end-to-end design with the following constraints:
- Transcription quality depends on audio clarity; low signal recordings can reduce accuracy.
- The pipeline runs sequentially and does not currently support parallel execution.
- Filtering is based on simple thresholds and may exclude short but relevant transmissions.

## Future Work

Several extensions can improve transcription quality and make the dataset more useful for downstream analysis:

- Improve transcription performance on radio audio by exploring fine-tuning or domain adaptation for Whisper on noisy, low-SNR data.
- Focus evaluation on location names, addresses, agency names, and person names, since these entities are especially important in public safety radio traffic.
- Build a small labeled validation set to compare Whisper outputs against manually corrected transcripts.
- Explore post-processing methods such as entity correction, domain-specific dictionaries, or geocoding-based validation for addresses and place names.
