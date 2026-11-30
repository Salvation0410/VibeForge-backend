"""将可信检查器的有界结构化证据转成私有修复问题，不解析自由错误文本。"""

import re

from ai_service.models.vue_repair import safe_repair_path, snapshot_file_manifest


def valid_component_issues(build):
    """旧网关无证据时保持原路径；非法或其他类型错误不提升成工作集任务。"""
    if build.get("built") is not False or build.get("errorCode") != "VUE_COMPONENT_CONTRACT_FAILED":
        return False
    issues = build.get("componentIssues")
    return (isinstance(issues, list) and 1 <= len(issues) <= 4
            and all(isinstance(issue, dict) and set(issue) == {"file", "component", "prop"}
                    and safe_repair_path(issue["file"]) and len(issue["file"]) <= 180
                    and issue["file"].endswith(".vue")
                    and all(isinstance(issue[key], str)
                            and re.fullmatch(r"[$A-Za-z_][\w$-]{0,79}", issue[key], re.ASCII)
                            for key in ("component", "prop")) for issue in issues))


def valid_source_issues(build):
    """只接受构建失败且版本契约中定义的两类来源证据。"""
    code = build.get("errorCode")
    issues = build.get("sourceIssues")
    if (build.get("built") is not False or code not in {"VUE_NPM_BUILD_FAILED", "VUE_DUPLICATE_ID"}
            or not isinstance(issues, list) or not 1 <= len(issues) <= 4):
        return False
    is_export = code == "VUE_NPM_BUILD_FAILED"
    symbol = r"[$A-Za-z_][$A-Za-z_0-9]{0,79}" if is_export else r"[A-Za-z][A-Za-z0-9_-]{0,79}"
    suffix = ".js" if is_export else ".vue"
    return all(isinstance(issue, dict) and set(issue) == {"file", "relatedFile", "symbol"}
               and all(safe_repair_path(issue[key]) and len(issue[key]) <= 180
                       and re.fullmatch(r"[A-Za-z0-9_./-]+", issue[key])
                       for key in ("file", "relatedFile"))
               and issue["file"].endswith(".vue") and issue["relatedFile"].endswith(suffix)
               and isinstance(issue["symbol"], str) and re.fullmatch(symbol, issue["symbol"]) for issue in issues)


def component_repair_issues(build, snapshot):
    """仅用当前完整有界快照形成路径白名单；不会把快照源码整体送给修复模型。"""
    is_source = valid_source_issues(build)
    if not is_source and not valid_component_issues(build):
        return [], []
    manifest = snapshot_file_manifest(snapshot)
    if (not manifest or snapshot.get("truncated") is not False
            or type(snapshot.get("omittedFileCount")) is not int or snapshot["omittedFileCount"] != 0
            or type(snapshot.get("includedFileCount")) is not int or snapshot["includedFileCount"] != len(manifest)
            or type(snapshot.get("eligibleFileCount")) is not int or snapshot["eligibleFileCount"] != len(manifest)
            or any(not isinstance(item.get("content"), str) or item.get("truncated") is not False
                   for item in snapshot["files"])):
        return [], []
    if is_source:
        evidence = build["sourceIssues"]
        if any(item["file"] not in manifest or item["relatedFile"] not in manifest for item in evidence):
            return [], []
        exports = build["errorCode"] == "VUE_NPM_BUILD_FAILED"
        summary = "本地具名导入缺少对应导出" if exports else "同时渲染的模板含重复 ID"
        hint = ("对照导入和导出修复现有模块接口，保留现有数据和功能。" if exports else
                "让一个组件负责该标题和 ID，确保相关 aria-labelledby 仍准确指向标题。")
        return [{"code": "TECHNICAL_ERROR", "summary": summary,
                 "evidence": f"{item['file']} 与 {item['relatedFile']}：{item['symbol']}",
                 "repair_hint": hint} for item in evidence], manifest
    if any(issue["file"] not in manifest for issue in build["componentIssues"]):
        return [], []
    grouped = {}
    for item in build["componentIssues"]:
        grouped.setdefault(item["file"], []).append(f"{item['component']}.{item['prop']}")
    issues = []
    for path, entries in grouped.items():
        prefix = f"可信必填属性检查：{path} -> "
        evidence = prefix
        for entry in entries:
            candidate = evidence + ("；" if evidence != prefix else "") + entry
            # 保留每个完整属性证据；极限标识符超出原反馈上限时按条目拆分。
            if len(candidate) > 600:
                issues.append(_repair_issue(evidence))
                evidence = prefix + entry
            else:
                evidence = candidate
        issues.append(_repair_issue(evidence))
    return issues, manifest


def _repair_issue(evidence):
    return {
        "code": "TECHNICAL_ERROR",
        "summary": "同一调用文件缺少必填属性，需核对本项列出的全部属性",
        "evidence": evidence,
        "repair_hint": "先读取调用方，优先在该文件补齐本项全部属性；只把当前确有必要核对的直接子组件纳入最多3文件工作集，勿为穷举依赖在写入前换集。按实际声明核对对象字段；沿用现有功能和数据，不删除必填声明规避检查。",
    }
