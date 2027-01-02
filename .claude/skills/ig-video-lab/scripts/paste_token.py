"""Ask for a new Instagram token without showing it, and only accept one that can read stats."""
import getpass
import os
import sys
from pathlib import Path

os.chdir(Path(__file__).resolve().parents[4])   # the project folder, where .env is

from ig_analytics import cli, config
from ig_analytics.graph import GraphError, connect

NEED = "instagram_manage_insights"
while True:
    tok = getpass.getpass("\nPaste your new token here (it stays hidden), then press Enter: ").strip()
    if not tok:
        continue
    try:
        gc, me = connect(tok, config.IG_GRAPH_VERSION, config.IG_UNIFIED_GRAPH_VERSION, config.IG_USERNAME)
        if gc.unified:
            granted = [p["permission"] for p in gc.get("me/permissions").get("data", []) if p.get("status") == "granted"]
            if NEED not in granted:
                print(f"This token works for @{me.get('username')}, but it can't read stats: {NEED} is missing.")
                print("Add it under Edit permissions, save, then generate another token.")
                continue
    except GraphError as e:
        print(e)
        continue
    sys.argv = ["igvid", "auth", "--token", tok]
    cli.main()
    print("\nAll set. This token can read stats.")
    break
