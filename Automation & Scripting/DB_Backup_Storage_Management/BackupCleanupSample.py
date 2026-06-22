import os
import shutil
import time
from datetime import datetime, timedelta

# Root directory to scan
ROOT_DIR = r"Sample\Directory"

# Age threshold (in days)
DAYS_THRESHOLD = 7

def is_older_than(path: str, days: int) -> bool:
    """
    Returns True if the directory at 'path' is older than 'days' days
    based on its last modification time.
    """
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        # If we can't get mtime, treat as not old (skip)
        return False

    dir_date = datetime.fromtimestamp(mtime)
    cutoff = datetime.now() - timedelta(days=days)
    return dir_date < cutoff

def main():
    if not os.path.isdir(ROOT_DIR):
        print(f"Directory does not exist: {ROOT_DIR}")
        return

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{now_str}] Starting cleanup in: {ROOT_DIR}")

    # List only immediate subdirectories
    try:
        entries = os.listdir(ROOT_DIR)
    except OSError as ex:
        print(f"Error listing directory '{ROOT_DIR}': {ex}")
        return

    for name in entries:
        full_path = os.path.join(ROOT_DIR, name)

        # Only handle directories
        if not os.path.isdir(full_path):
            continue

        # Skip folders starting with "zz" (case-insensitive)
        if name.lower().startswith("zz"):
            print(f"Skipping protected folder: {name}")
            continue

        # Check age
        if is_older_than(full_path, DAYS_THRESHOLD):
            print(f"Deleting folder (older than {DAYS_THRESHOLD} days): {name}")
            try:
                shutil.rmtree(full_path)
            except Exception as ex:
                print(f"Error deleting '{full_path}': {ex}")
        else:
            print(f"Keeping folder (not old enough): {name}")

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{now_str}] Cleanup completed.")

if __name__ == "__main__":
    # Small delay is sometimes useful when running under Agent, but not required
    time.sleep(1)
    main()
