"""
ArchVault Git sync — push/pull the library from inside the Unreal Editor.

Called by the "ArchVault" editor menu entries (see init_unreal.py).
Runs git as a subprocess against this plugin's own folder (the Git repo),
so it works regardless of where the plugin is installed on a given machine.
"""
import os
import socket
import datetime
import subprocess
import unreal


def _repo():
    # .../ArchVault/Content/Python/archvault_sync.py -> .../ArchVault
    here = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    if os.path.isdir(os.path.join(here, ".git")):
        return here
    # Live on Google Drive (2026-12-18): git can't sit on the Drive mount, so each machine keeps
    # the history in D:\Tools\ArchVault with core.worktree pointing at the Drive folder.
    return r"D:\Tools\ArchVault"


_GIT = None
def _git_exe():
    for cand in ("git", r"C:\Program Files\Git\cmd\git.exe"):
        try:
            subprocess.run([cand, "--version"], capture_output=True, text=True, timeout=20)
            return cand
        except Exception:
            continue
    return "git"


def _git(args, timeout=600):
    global _GIT
    if _GIT is None:
        _GIT = _git_exe()
    return subprocess.run([_GIT, "-C", _repo()] + list(args),
                          capture_output=True, text=True, timeout=timeout)


def _dialog(title, message):
    try:
        unreal.EditorDialog.show_message(title, message[:2000], unreal.AppMsgType.OK)
    except Exception:
        unreal.log("%s: %s" % (title, message))


# ArchVault is authored in UE 5.8 (team moved to 5.8, 2026-11-05; last 5.6-saved state = tag `last-5.6`).
# An asset saved by a newer engine can't be opened by an older one, so pushes from any other version are blocked.
AUTHORING_VERSION = "5.8"


def push():
    """Stage everything, auto-commit if there are changes, and push to GitHub."""
    ver = unreal.SystemLibrary.get_engine_version()
    if not ver.startswith(AUTHORING_VERSION + "."):
        _dialog("ArchVault — Push blocked",
                "ArchVault is authored in UE %s; this editor is %s.\n\nAssets saved here can't be opened by %s. "
                "Make the change in %s and push from there." % (AUTHORING_VERSION, ver.split("-")[0],
                                                                AUTHORING_VERSION, AUTHORING_VERSION))
        return
    unreal.log("ArchVault: push starting (" + _repo() + ")")
    if not os.path.isdir(os.path.join(_repo(), ".git")):
        _dialog("ArchVault — Snapshot not set up", "No git history at %s on this machine." % _repo())
        return
    # The Drive folder is the truth: move this machine's history to GitHub's latest first
    # (keeps the files as they are), so a snapshot from either machine never needs a merge.
    _git(["fetch", "-q"])
    _git(["reset", "-q", "origin/main"])
    _git(["add", "-A"])
    changed = _git(["status", "--porcelain"]).stdout.strip()
    if changed:
        host = socket.gethostname()
        stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        _git(["commit", "-m", "ArchVault update from %s (%s)" % (host, stamp)])
    res = _git(["push"])
    out = (res.stdout + res.stderr).strip()
    if res.returncode == 0:
        _dialog("ArchVault — Pushed", ("Library pushed to GitHub.\n\n" + out) if out else "Library pushed to GitHub (nothing new).")
    else:
        _dialog("ArchVault — Push FAILED", out or "Unknown git error")


def pull():
    """Pull the latest library from GitHub."""
    if not os.path.isdir(os.path.join(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")), ".git")):
        _dialog("ArchVault — Pull not needed", "ArchVault lives on Google Drive now, so it's always current. "
                "(A pull here could overwrite live files, so it's switched off.)")
        return
    unreal.log("ArchVault: pull starting (" + _repo() + ")")
    res = _git(["pull"])
    out = (res.stdout + res.stderr).strip()
    if res.returncode == 0:
        _dialog("ArchVault — Pulled", (out + "\n\nIf assets changed, restart the editor to load them.") if out else "Already up to date.")
    else:
        _dialog("ArchVault — Pull FAILED", out or "Unknown git error")
