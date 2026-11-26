"""仅按可信拒绝原因及已接受状态选择固定反馈，不回显失败响应。"""


def repair_plan_feedback(reason: str, work: dict) -> str:
    """失败响应中的新计划可能已局部重置写入标记，调用方必须传原活动状态。"""
    if len(work.get("completed", [])) == len(work.get("issues", [])):
        return "所有问题均已声明待验证。不要重复completedIssueIndex或新增计划/工具，仅返回空toolCalls交回原构建与审查。"
    if not work.get("active") and "pre_read_count" in work:
        return (
            "上一轮整批未执行。建计划前仅可在preReadRemaining内用file_read读取allowedFiles内必要依赖，"
            "不能混入写入、目录或图片工具；预读额度为零或无需预读时，按第一个未完成问题返回repairPlan，最多3个清单内文件。"
            "写入只允许在已接受的工作集内完成；剩余工具不足时不能继续纯读或制造无效写入。"
        )
    if reason == "TOOL_OUTSIDE_WORKSET":
        boundary = (
            "上一轮整批工具未执行。allowedFiles只是建立计划的候选清单，"
            "当前工具只能操作repairWork.activePlan.files；候选清单内但活动工作集外的文件也不能直接读写。"
        )
        if work.get("active_write") is True:
            return boundary + (
                "当前活动工作集已有成功写入。若当前问题已处理，单独返回completedIssueIndex声明该项待验证，"
                "本轮不带工具或新计划；声明后仍须原构建与审查。"
                "仍需其他文件时，显式返回同一issueIndex的repairPlan，从allowedFiles选择最多3个必要文件，"
                "同批工具路径必须全部属于该新计划。若继续操作原活动工作集，省略repairPlan。"
                "不得把成功写入或完成声明当成问题已经验收通过。"
            )
        return boundary + (
            "当前活动工作集尚无成功写入。下一轮省略repairPlan和completedIssueIndex，"
            "沿用活动工作集完成必要读取及最小有效写入，不增删或重排计划。"
            "确需其他依赖时仍受写入后换集协议约束；无法安全修改则不能制造无效写入取得换集或完成资格。"
        )
    if reason == "WORKSET_SWITCH_BEFORE_WRITE":
        return (
            "上一轮整批未执行，当前活动计划尚无成功写入。下一轮省略repairPlan和completedIssueIndex，"
            "沿用repairWork.activePlan.files进行必要读取和最小有效写入，不增删或重排活动计划。"
            "成功写入后才可按原协议单独声明当前项待验证或切换工作集；禁止为取得资格制造无效写入。"
        )
    return (
        "上一轮修复计划未执行。按repairWork中第一个未完成问题返回repairPlan(issueIndex,files)，"
        "files仅从allowedFiles选择最多3个；整批工具只能操作活动文件，禁止目录扫描。"
        "已有计划直接继续必要读取及写入；连续三个完整纯读批次后必须先写入。"
        "成功写入后用completedIssueIndex单独声明当前项待验证，不能跳项或仅声称全部完成。"
        "若剩余工具不足以继续纯读取，请依据当前完整可见结果完成最小有效写入，禁止无效写入凑资格。"
    )
