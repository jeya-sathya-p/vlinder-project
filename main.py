"""Interactive coach. Usage: python main.py [--profile path.json] ;  --show prints the stored profile ; --forget deletes it."""
import argparse, json, os
from pathlib import Path
from coach.io import ConsoleIO
from coach.profile import Profile
from coach.session import Session


def load_env(path):
    env_path = Path(path)
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


load_env(Path(__file__).resolve().parent / ".env")

ap = argparse.ArgumentParser()
ap.add_argument("--profile", default=os.path.expanduser("~/.prep_coach/profile.json"))
ap.add_argument("--show", action="store_true", help="print everything the coach has stored about you")
ap.add_argument("--forget", action="store_true", help="delete your profile")
a = ap.parse_args()
prof = Profile(a.profile)
if a.show:
    print(json.dumps(prof.data, indent=2))
elif a.forget:
    prof.forget()
    print("Profile deleted.")
else:
    Session(prof, ConsoleIO()).run()
