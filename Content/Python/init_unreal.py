"""
ArchVault startup script.

Adds a top-level "ArchVault" menu to the Unreal Editor main menu bar so the
library is always one click away in any project that has this plugin enabled.
Runs automatically on editor startup (requires the Python Editor Script Plugin).
"""
import os
import sys
import unreal

# Make this folder importable so menu commands can `import archvault_sync`.
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if _THIS_DIR not in sys.path:
    sys.path.append(_THIS_DIR)

_SUBMENU = "LevelEditor.MainMenu.ArchVaultMenu"


def _build_menu():
    menus = unreal.ToolMenus.get()
    # Already added this session? Don't duplicate.
    if menus.is_menu_registered(_SUBMENU):
        return True
    main = menus.find_menu("LevelEditor.MainMenu")
    if not main:
        return False

    sub = main.add_sub_menu(main.menu_name, "", "ArchVaultMenu", "ArchVault",
                            "ArchVault material library")

    browse = unreal.ToolMenuEntry(name="ArchVault_Browse",
                                  type=unreal.MultiBlockType.MENU_ENTRY)
    browse.set_label("Browse ArchVault Library")
    browse.set_tool_tip("Jump the Content Browser to the ArchVault materials")
    browse.set_string_command(
        unreal.ToolMenuStringCommandType.PYTHON, "",
        "import archvault_menu; archvault_menu.browse()")
    sub.add_menu_entry("ArchVault", browse)

    master = unreal.ToolMenuEntry(name="ArchVault_OpenMaster",
                                  type=unreal.MultiBlockType.MENU_ENTRY)
    master.set_label("Open Master Material")
    master.set_tool_tip("Open the ArchVault master material in the Material Editor")
    master.set_string_command(
        unreal.ToolMenuStringCommandType.PYTHON, "",
        "import archvault_menu; archvault_menu.open_master()")
    sub.add_menu_entry("ArchVault", master)

    cp = unreal.ToolMenuEntry(name="ArchVault_CopyToProject",
                              type=unreal.MultiBlockType.MENU_ENTRY)
    cp.set_label("Copy Selected into This Project")
    cp.set_tool_tip("Select ArchVault materials/instances in the Content Browser (in a JOB project): copies them "
                    "+ their masters/textures into /Game/Materials, so the job never references /ArchVault")
    cp.set_string_command(
        unreal.ToolMenuStringCommandType.PYTHON, "",
        "import importlib, archvault_copy; importlib.reload(archvault_copy); archvault_copy.run()")
    sub.add_menu_entry("Materials", cp)

    fill = unreal.ToolMenuEntry(name="ArchVault_FillMI",
                                type=unreal.MultiBlockType.MENU_ENTRY)
    fill.set_label("Fill MI from Textures")
    fill.set_tool_tip("Select ONE material instance + its textures (or their folder) in the "
                      "Content Browser: fills the maps, ticks switches + overrides, fixes sRGB")
    fill.set_string_command(
        unreal.ToolMenuStringCommandType.PYTHON, "",
        "import mi_fill_from_textures; mi_fill_from_textures.run()")
    sub.add_menu_entry("Materials", fill)

    check = unreal.ToolMenuEntry(name="ArchVault_CheckMITextures",
                                 type=unreal.MultiBlockType.MENU_ENTRY)
    check.set_label("Check MI Texture Settings")
    check.set_tool_tip("Select material instances (or a folder of them): fixes sRGB/compression on any "
                       "texture that doesn't match its slot in the master (e.g. maps dropped on by hand)")
    check.set_string_command(
        unreal.ToolMenuStringCommandType.PYTHON, "",
        "import importlib, mi_fill_from_textures; importlib.reload(mi_fill_from_textures); mi_fill_from_textures.check_run()")
    sub.add_menu_entry("Materials", check)

    push = unreal.ToolMenuEntry(name="ArchVault_Push",
                                type=unreal.MultiBlockType.MENU_ENTRY)
    push.set_label("Snapshot to GitHub  (backup)")
    push.set_tool_tip("ArchVault lives on Google Drive; this saves a restore point of it to GitHub")
    push.set_string_command(unreal.ToolMenuStringCommandType.PYTHON, "",
                            "import archvault_sync; archvault_sync.push()")
    sub.add_menu_entry("Sync", push)

    menus.refresh_all_widgets()
    unreal.log("ArchVault: registered top-level menu")
    return True


def _register():
    try:
        if _build_menu():
            return
    except Exception as e:
        unreal.log_warning("ArchVault menu: first attempt failed (%s); will retry" % e)

    # Menus may not be ready yet at startup -> retry on slate ticks until they are.
    state = {"handle": None}

    def _retry(delta_seconds):
        try:
            if _build_menu():
                unreal.unregister_slate_post_tick_callback(state["handle"])
        except Exception:
            unreal.unregister_slate_post_tick_callback(state["handle"])

    state["handle"] = unreal.register_slate_post_tick_callback(_retry)


_register()


# ---- In-use flag (ArchVault lives live on Google Drive since 2026-12-18) ----
# Each machine writes its own flag file next to the library while an editor is open,
# and warns if another machine's flag is there: two machines saving the same asset
# through Drive = the last save silently wins.
import socket
import datetime

_LIB = os.path.dirname(os.path.realpath(os.path.join(_THIS_DIR, "..", "..")))
_FLAGS = os.path.join(_LIB, "_InUse")
_HOST = socket.gethostname()


def _in_use_start():
    cmd = unreal.SystemLibrary.get_command_line().lower()
    if "-run=" in cmd or os.path.basename(_LIB) != "CraydlLibrary":
        return  # headless runs, or an install that isn't the Drive library
    os.makedirs(_FLAGS, exist_ok=True)
    mine = os.path.join(_FLAGS, _HOST + ".txt")
    with open(mine, "w") as fh:
        fh.write("UE open on %s since %s (%s)\n" % (_HOST, datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                                                  unreal.Paths.get_project_file_path()))
    unreal.register_python_shutdown_callback(lambda: os.path.exists(mine) and os.remove(mine))
    others = []
    for n in os.listdir(_FLAGS):
        if n.endswith(".txt") and n[:-4] != _HOST:
            try:
                others.append(open(os.path.join(_FLAGS, n)).read().strip())
            except Exception:
                others.append(n)
    if not others:
        return
    msg = ("ArchVault is also open on another machine:\n\n%s\n\nDon't save library assets here until UE is closed "
           "there and Google Drive says it's up to date.\n\nIf UE isn't really open there, it probably crashed: "
           "delete that machine's file in\n%s" % ("\n".join(others), _FLAGS))
    state = {}

    def _warn(dt):
        unreal.unregister_slate_post_tick_callback(state["h"])
        unreal.EditorDialog.show_message("ArchVault in use elsewhere", msg, unreal.AppMsgType.OK)
    state["h"] = unreal.register_slate_post_tick_callback(_warn)


try:
    _in_use_start()
except Exception as e:
    unreal.log_warning("ArchVault in-use flag: %s" % e)
