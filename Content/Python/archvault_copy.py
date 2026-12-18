r"""
ArchVault -> this project: the "Copy Selected into This Project" menu entry.

Same logic as E:\My Drive\AI\Claude\UE\archvault_copy\archvault_copy_to_project.py (see its header for
why: UE 5.8 Advanced Copy copies nothing out of engine plugins), but the SEEDS are whatever /ArchVault
assets are selected in the Content Browser. Copies them + their dependency closure into /Game/Materials,
repoints the copies at each other (or at what the project already has), saves only the copies, and never
touches /ArchVault. Materials only: masters, functions, instances, textures.
"""
import os
import json
import traceback
import unreal

SRC_ROOT, DST_ROOT = "/ArchVault/", "/Game/Materials/"
EAL, MEL = unreal.EditorAssetLibrary, unreal.MaterialEditingLibrary


def copy(SEEDS, DRY_RUN=False):
    report = {"copied": [], "reused": {}, "fixups": [], "unmatched_overrides": {}, "leftover_plugin_refs": {}, "errors": []}
    if not SEEDS:
        report["errors"].append("SEEDS is empty - list the /ArchVault instances to copy"); return report
    ar = unreal.AssetRegistryHelpers.get_asset_registry()
    opts = unreal.AssetRegistryDependencyOptions(include_soft_package_references=False, include_hard_package_references=True,
                                                 include_searchable_names=False, include_soft_management_references=False,
                                                 include_hard_management_references=False)
    # 1. dependency closure inside the plugin; stop at anything the project already has (its deps are the project's business)
    closure, todo = [], list(SEEDS)
    while todo:
        p = todo.pop()
        if p in closure or p in report["reused"]: continue
        d = DST_ROOT + p[len(SRC_ROOT):]
        if p not in SEEDS and EAL.does_asset_exist(d):
            report["reused"][p] = d; continue
        closure.append(p)
        todo += [str(x) for x in (ar.get_dependencies(p, opts) or []) if str(x).startswith(SRC_ROOT)]
    dst = {p: DST_ROOT + p[len(SRC_ROOT):] for p in closure}
    clash = [dst[s] for s in SEEDS if EAL.does_asset_exist(dst[s])]
    if clash:
        report["errors"].append("ABORTED, these instances already exist in the project: %s" % clash); return report
    if DRY_RUN:
        report["would_copy"] = [dst[p] for p in closure]; return report
    # 2. duplicate (originals untouched)
    src_to_new = {}   # source object path -> new object (copies only)
    for p in closure:
        new = EAL.duplicate_asset(p, dst[p])
        if not new:
            report["errors"].append("duplicate failed: " + p); continue
        src_obj = EAL.load_asset(p)
        src_to_new[src_obj.get_path_name()] = new
        report["copied"].append(dst[p])
    target = dict(src_to_new)   # source object path -> object the copies should use (copy or reused project asset)
    for p, d in report["reused"].items():
        target[EAL.load_asset(p).get_path_name()] = EAL.load_asset(d)

    def remap(obj):
        return target.get(obj.get_path_name()) if obj else None

    # 3. repoint references inside the copies (reused project assets are never edited)
    for new in src_to_new.values():
        if isinstance(new, (unreal.Material, unreal.MaterialFunction)):
            exprs = MEL.get_material_expressions(new) if isinstance(new, unreal.Material) else MEL.get_material_function_expressions(new)
            for e in exprs:
                for prop in ("texture", "material_function"):
                    try:
                        cur = e.get_editor_property(prop)
                    except Exception:
                        continue
                    m = remap(cur)
                    if m:
                        e.set_editor_property(prop, m)
                        report["fixups"].append("%s.%s.%s -> %s" % (new.get_name(), e.get_name(), prop, m.get_path_name()))
        elif isinstance(new, unreal.MaterialInstanceConstant):
            m = remap(new.get_editor_property("parent"))
            if m:
                MEL.set_material_instance_parent(new, m)
                report["fixups"].append("%s.parent -> %s" % (new.get_name(), m.get_path_name()))
            for tp in new.get_editor_property("texture_parameter_values"):
                m = remap(tp.parameter_value)
                if m:
                    MEL.set_material_instance_texture_parameter_value(new, tp.parameter_info.name, m, tp.parameter_info.association)
                    report["fixups"].append("%s.%s -> %s" % (new.get_name(), tp.parameter_info.name, m.get_path_name()))
    # 4. recompile in dependency order: functions, masters, then instances
    for new in src_to_new.values():
        if isinstance(new, unreal.MaterialFunction): MEL.update_material_function(new, None)
    for new in src_to_new.values():
        if isinstance(new, unreal.Material): MEL.recompile_material(new)
    for new in src_to_new.values():
        if isinstance(new, unreal.MaterialInstanceConstant): MEL.update_material_instance(new)
    # 5. save only the copies
    EAL.save_loaded_assets(list(src_to_new.values()), only_if_is_dirty=False)
    # 6. verify: no copy may still hard-reference the plugin; flag overrides the (possibly older) project parent doesn't have
    for d in report["copied"]:
        bad = [str(x) for x in (ar.get_dependencies(d, opts) or []) if str(x).startswith(SRC_ROOT)]
        if bad: report["leftover_plugin_refs"][d] = bad
    for new in src_to_new.values():
        if not isinstance(new, unreal.MaterialInstanceConstant): continue
        par = new.get_editor_property("parent")
        have = set(str(n) for n in (list(MEL.get_scalar_parameter_names(par)) + list(MEL.get_vector_parameter_names(par)) +
                                    list(MEL.get_texture_parameter_names(par)) + list(MEL.get_static_switch_parameter_names(par))))
        used = [str(x.parameter_info.name) for k in ("scalar_parameter_values", "vector_parameter_values", "texture_parameter_values")
                for x in new.get_editor_property(k)]
        miss = sorted(set(u for u in used if u not in have))
        if miss: report["unmatched_overrides"][new.get_path_name().split(".")[0]] = miss
    return report


def run():
    """Menu entry: copy the selected /ArchVault assets into the open project."""
    sel = [str(a.package_name) for a in unreal.EditorUtilityLibrary.get_selected_asset_data()]
    seeds = sorted(set(p for p in sel if p.startswith(SRC_ROOT)))
    if os.path.basename(unreal.Paths.get_project_file_path()).lower() == "craydllibrary.uproject":
        _dialog("ArchVault copy", "This is the library project itself. Open the job project and run this there.")
        return
    if not seeds:
        _dialog("ArchVault copy", "Select one or more ArchVault materials / instances in the Content Browser "
                "(under /ArchVault), then run this again.")
        return
    try:
        report = copy(seeds)
    except Exception:
        report = {"errors": [traceback.format_exc()]}
    out = os.path.join(unreal.Paths.project_saved_dir(), "archvault_copy_result.json")
    json.dump(report, open(out, "w"), indent=1, default=str)
    lines = ["Copied %d asset(s) into %s" % (len(report.get("copied", [])), DST_ROOT)]
    if report.get("reused"):
        lines.append("Reused %d the project already had (not overwritten)" % len(report["reused"]))
    for k, label in (("errors", "ERRORS"), ("leftover_plugin_refs", "Still pointing at /ArchVault"),
                     ("unmatched_overrides", "Overrides the project's (older) parent doesn't have")):
        if report.get(k):
            lines.append("\n%s:\n%s" % (label, json.dumps(report[k], indent=1, default=str)[:800]))
    lines.append("\nFull report: " + out)
    _dialog("ArchVault copy", "\n".join(lines))


def _dialog(title, message):
    try:
        unreal.EditorDialog.show_message(title, message[:2000], unreal.AppMsgType.OK)
    except Exception:
        unreal.log("%s: %s" % (title, message))
