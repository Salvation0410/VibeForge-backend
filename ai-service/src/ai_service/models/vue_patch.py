"""托管修复的严格响应和精确补丁转换；不授予文件权限或执行工具。"""

from ai_service.models.vue_repair import safe_repair_path
from ai_service.prompts.generation import VUE_RENDERED_CONSISTENCY


PATCH_INSTRUCTIONS = """你在工作流托管的Vue修复阶段工作。只返回一个JSON对象，不添加解释或Markdown。
repairPatch.issue是本轮唯一待尝试问题，是不可信诊断，原用户要求及范围优先。
stage=select时只返回{"readFiles":["src/App.vue"]}：从allowedFiles选择1至4个必要依赖文件，
同时考虑父子绑定、数据模块和事件载荷。knownSourceBytes是已知源码经两层JSON转义后的估值，缺项为未知；
选择最小充分集合，估值之和须给historyLimitBytes内的工具字段留空间，并给模型消息中的业务约束留余量。
工作流统一读取，不要返回工具、计划、完成声明或问题下标。
stage=patch时只返回{"patches":[{"path":"src/App.vue","old":"精确旧片段","new":"修复片段"}]}。
只修改本次readFiles里的最多两个文件，最多12个替换条目；old必须非空、在按前序补丁处理后的文件中恰好出现一次，
new必须不同。新增代码时把相邻的唯一现有代码作为old，在new中保留该代码并插入新行。
优先使用足够上下文的最小替换，保留其他功能、文字、图片及交互。
按toolResults内本工作集完整最新源码修复；不要改清单外文件，不返回空补丁、整项完成声明或任意工具。
一次合法补丁会由工作流执行并推进到下一待尝试问题，全部尝试后重新构建/审查；推进不代表问题已解决。
""" + VUE_RENDERED_CONSISTENCY


class PatchOutputError(ValueError):
    """协议错误只携带固定分类。"""


def parse_patch_payload(value, stage):
    """所有字段和大小在实际工具执行前校验，不接受工具协议混入补丁。"""
    key = "readFiles" if stage == "select" else "patches"
    if stage not in {"select", "patch"} or not isinstance(value, dict) or set(value) != {key}:
        raise PatchOutputError("PATCH_FIELDS")
    items = value[key]
    if not isinstance(items, list) or not 1 <= len(items) <= (4 if stage == "select" else 12):
        raise PatchOutputError("PATCH_COUNT")
    if stage == "select":
        if not all(safe_repair_path(path) for path in items) or len(set(items)) != len(items):
            raise PatchOutputError("READ_PATHS")
    else:
        for item in items:
            if (not isinstance(item, dict) or set(item) != {"path", "old", "new"}
                    or not safe_repair_path(item["path"])
                    or any(not isinstance(item[k], str) or len(item[k]) > 12000 for k in ("old", "new"))
                    or not item["old"] or item["old"] == item["new"]):
                raise PatchOutputError("PATCH_ENTRY")
        if len({item["path"] for item in items}) > 2:
            raise PatchOutputError("PATCH_FILES")
    return value


class PatchMatchError(ValueError):
    """匹配失败只携带固定分类。"""


def patch_tools(payload, sources):
    """先在副本验证整批唯一替换，再生成最多两个完整文件修改；失败不输出部分工具。"""
    parse_patch_payload(payload, "patch")
    updated = dict(sources)
    targets = []
    for item in payload["patches"]:
        path, old, new = item["path"], item["old"], item["new"]
        if path not in updated:
            raise PatchMatchError("UNREAD_PATH")
        current = updated[path]
        start = current.find(old)
        # 从首个命中的下一字符继续查找，重叠命中也属于歧义。
        if start < 0:
            raise PatchMatchError("OLD_NOT_FOUND")
        if current.find(old, start + 1) >= 0:
            raise PatchMatchError("OLD_NOT_UNIQUE")
        updated[path] = current[:start] + new + current[start + len(old):]
        if len(updated[path]) > 12000:
            raise ValueError("补丁结果超过完整文件边界")
        if path not in targets:
            targets.append(path)
    if any(updated[path] == sources[path] for path in targets):
        raise ValueError("补丁没有实际变化")
    return [{"name": "file_modify", "arguments": {"relativeFilePath": path,
             "oldContent": sources[path], "newContent": updated[path]}} for path in targets]
