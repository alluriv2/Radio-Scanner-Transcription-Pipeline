import json
import posixpath
from pathlib import Path

import paramiko


BASE_DIR = Path(__file__).resolve().parent

with open(BASE_DIR / "data_server_config.json", "r") as f:
    config = json.load(f)

HOST = config["sftp"]["host"]
PORT = config["sftp"]["port"]
USERNAME = config["sftp"]["username"]
PASSWORD = config["sftp"]["password"]


def download_folder_sftp(remote_dir, base_local_dir="data"):
    folder_name = remote_dir.strip("/").replace("/", "_")
    local_dir = BASE_DIR / base_local_dir / folder_name
    local_dir.mkdir(parents=True, exist_ok=True)

    transport = paramiko.Transport((HOST, PORT))
    transport.connect(username=USERNAME, password=PASSWORD)
    sftp = paramiko.SFTPClient.from_transport(transport)

    try:
        files = sftp.listdir(remote_dir)

        for file in files:
            remote_path = posixpath.join(remote_dir, file)
            local_path = local_dir / file

            if local_path.exists():
                print(f"Skipping existing metadata: {file}")
                continue

            sftp.get(remote_path, str(local_path))
            print(f"Downloaded metadata: {file}")

    finally:
        sftp.close()
        transport.close()

    print(f"Saved metadata to: {local_dir}")
    return str(local_dir)


if __name__ == "__main__":
    for remote_dir in ["/ct0/data", "/ny0/data"]:
        print(f"\nProcessing {remote_dir}")
        download_folder_sftp(remote_dir)