#!/usr/bin/env python3
"""生成并签名「剪贴板历史」快捷指令：退出 App 时把剪贴板存入备忘录「剪贴板历史」，最多保留 10 条。

历史以文本文件（快捷指令文件夹/clipboard-history.txt）为数据源，每次整篇重写备忘录：
删除旧备忘录 -> 创建新备忘录。备忘录第一行固定为标题，便于下次按名称查找。
"""
import os, plistlib, sys, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "pickup-code"))
from sign import sign

NAME = "剪贴板历史"
NOTE_TITLE = "剪贴板历史"
FILE_PATH = "clipboard-history.txt"
MAX_ITEMS = 10
SEP = "\n=====\n"

# Notes 的「删除备忘录 / 创建备忘录」是新版 App Intent，标识符为推测值，
# 若导入后动作显示为空白/未知，需在手机里手动重新选择这两个动作
CREATE_NOTE_ID = "is.workflow.actions.createnote"
DELETE_NOTES_ID = "is.workflow.actions.deletenotes"


def uid():
    return str(uuid.uuid4()).upper()


def output_ref(output_uuid, output_name):
    return {"Type": "ActionOutput", "OutputUUID": output_uuid, "OutputName": output_name}


def var_ref(name):
    return {"Type": "Variable", "VariableName": name}


def attachment(value):
    return {"Value": value, "WFSerializationType": "WFTextTokenAttachment"}


def token_string(template, refs):
    """template 中用 \uFFFC 占位，refs 按顺序对应每个占位符"""
    ranges, pos, i = {}, 0, 0
    for ch in template:
        if ch == "\uFFFC":
            ranges[f"{{{pos},1}}"] = refs[i]
            i += 1
        pos += len(ch.encode("utf-16-le")) // 2
    return {
        "Value": {"string": template, "attachmentsByRange": ranges},
        "WFSerializationType": "WFTextTokenString",
    }


def act(identifier, **params):
    return {"WFWorkflowActionIdentifier": f"is.workflow.actions.{identifier}",
            "WFWorkflowActionParameters": params}


def if_begin(group, condition, value_ref, string=None):
    params = {"GroupingIdentifier": group, "WFControlFlowMode": 0, "WFCondition": condition,
              "WFInput": {"Type": "Variable", "Variable": attachment(value_ref)}}
    if string is not None:
        params["WFConditionalActionString"] = string
    return act("conditional", **params)


def if_else(group):
    return act("conditional", GroupingIdentifier=group, WFControlFlowMode=1)


def if_end(group):
    return act("conditional", GroupingIdentifier=group, WFControlFlowMode=2)


# 条件：100=有任何值 101=没有任何值 4=是
HAS_VALUE, NO_VALUE, IS = 100, 101, 4

(u_clip, u_file, u_old, u_split_old, u_first, u_merged, u_first_only,
 u_split, u_range, u_joined, u_body, u_notes) = (uid() for _ in range(12))
g_empty, g_old, g_dup = uid(), uid(), uid()

clip = output_ref(u_clip, "剪贴板")
file_ = output_ref(u_file, "文件")
old = output_ref(u_old, "文本")
split_old = output_ref(u_split_old, "已拆分文本")
first = output_ref(u_first, "列表中的项目")
merged = output_ref(u_merged, "文本")
first_only = output_ref(u_first_only, "文本")
split = output_ref(u_split, "已拆分文本")
trimmed = output_ref(u_range, "列表中的项目")
joined = output_ref(u_joined, "组合文本")
notes = output_ref(u_notes, "备忘录")

actions = [
    act("comment", WFCommentActionText=(
        f"配合「个人自动化 → App → 已关闭」使用：退出 App 时把剪贴板存入备忘录「{NOTE_TITLE}」，"
        f"最多保留 {MAX_ITEMS} 条，超过时删除最旧的。")),
    act("getclipboard", UUID=u_clip),
    # 剪贴板为空则结束
    if_begin(g_empty, NO_VALUE, clip),
    act("exit"),
    if_end(g_empty),
    # 读取已有历史（文件不存在时不报错，视为空）
    act("documentpicker.open", UUID=u_file, WFGetFilePath=FILE_PATH,
        WFFileErrorIfNotFound=False, WFShowFilePicker=False),
    act("gettext", UUID=u_old, WFTextActionText=token_string("\uFFFC", [file_])),
    if_begin(g_old, HAS_VALUE, old),
    # 与最新一条相同则不重复记录
    act("text.split", UUID=u_split_old, text=token_string("\uFFFC", [old]),
        WFTextSeparator="Custom", WFTextCustomSeparator=SEP),
    act("getitemfromlist", UUID=u_first, WFInput=attachment(split_old),
        WFItemSpecifier="First Item"),
    if_begin(g_dup, IS, first, string=token_string("\uFFFC", [clip])),
    act("exit"),
    if_end(g_dup),
    act("gettext", UUID=u_merged, WFTextActionText=token_string(f"\uFFFC{SEP}\uFFFC", [clip, old])),
    act("setvariable", WFVariableName="newHistory", WFInput=attachment(merged)),
    if_else(g_old),
    act("gettext", UUID=u_first_only, WFTextActionText=token_string("\uFFFC", [clip])),
    act("setvariable", WFVariableName="newHistory", WFInput=attachment(first_only)),
    if_end(g_old),
    # 只保留最新 MAX_ITEMS 条
    act("text.split", UUID=u_split, text=token_string("\uFFFC", [var_ref("newHistory")]),
        WFTextSeparator="Custom", WFTextCustomSeparator=SEP),
    act("getitemfromlist", UUID=u_range, WFInput=attachment(split),
        WFItemSpecifier="Items in Range", WFItemRangeStart=1, WFItemRangeEnd=MAX_ITEMS),
    act("text.combine", UUID=u_joined, text=attachment(trimmed),
        WFTextSeparator="Custom", WFTextCustomSeparator=SEP),
    act("documentpicker.save", WFFileDestinationPath=FILE_PATH, WFAskWhereToSave=False,
        WFSaveFileOverwrite=True, WFInput=attachment(joined)),
    # 整篇重写备忘录：先删旧的，再创建新的
    act("filter.notes", UUID=u_notes, WFContentItemFilter={
        "Value": {
            "WFActionParameterFilterPrefix": 1,
            "WFContentPredicateBoundedDate": False,
            "WFActionParameterFilterTemplates": [{
                "Property": "Name", "Operator": 4, "Removable": True,
                "Values": {"Unit": 4, "String": NOTE_TITLE},
            }],
        },
        "WFSerializationType": "WFContentPredicateTableTemplate",
    }),
    act("gettext", UUID=u_body,
        WFTextActionText=token_string(f"{NOTE_TITLE}\n\n\uFFFC", [joined])),
    {"WFWorkflowActionIdentifier": DELETE_NOTES_ID,
     "WFWorkflowActionParameters": {"WFInput": attachment(notes)}},
    {"WFWorkflowActionIdentifier": CREATE_NOTE_ID,
     "WFWorkflowActionParameters": {"WFCreateNoteInput": attachment(output_ref(u_body, "文本"))}},
]

shortcut = {
    "WFWorkflowClientVersion": "3107.0.8.2",
    "WFWorkflowClientRelease": "22.1",
    "WFWorkflowMinimumClientVersion": 900,
    "WFWorkflowMinimumClientVersionString": "900",
    "WFWorkflowTypes": [],
    "WFWorkflowIcon": {
        "WFWorkflowIconStartColor": 4282601983,
        "WFWorkflowIconGlyphNumber": 59511,
    },
    "WFWorkflowImportQuestions": [],
    "WFWorkflowInputContentItemClasses": [],
    "WFWorkflowOutputContentItemClasses": [],
    "WFWorkflowHasShortcutInputVariables": False,
    "WFWorkflowActions": actions,
}

if __name__ == "__main__":
    unsigned = os.path.join(HERE, f"{NAME}.shortcut")
    with open(unsigned, "wb") as f:
        plistlib.dump(shortcut, f, fmt=plistlib.FMT_BINARY)
    print(f"unsigned: {unsigned}")

    signed = os.path.join(HERE, f"{NAME}.signed.shortcut")
    data = sign(shortcut, NAME)
    with open(signed, "wb") as f:
        f.write(data)
    print(f"signed:   {signed} ({len(data)}B)")
