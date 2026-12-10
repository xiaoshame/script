#!/usr/bin/env python3
"""生成并签名「取件码提取」快捷指令：从短信中提取 X-X-XXXX 格式取件码并弹通知"""
import os, plistlib, uuid
from sign import sign

NAME = "取件码提取"
PATTERN = r"\d+-\d+-\d{4}"
HERE = os.path.dirname(os.path.abspath(__file__))

text_uuid = str(uuid.uuid4()).upper()
match_uuid = str(uuid.uuid4()).upper()
combine_uuid = str(uuid.uuid4()).upper()
if_group = str(uuid.uuid4()).upper()


def output_ref(output_uuid, output_name):
    return {"Type": "ActionOutput", "OutputUUID": output_uuid, "OutputName": output_name}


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


sms_text = output_ref(text_uuid, "文本")
matches = output_ref(match_uuid, "匹配")
codes = output_ref(combine_uuid, "组合文本")

actions = [
    {
        "WFWorkflowActionIdentifier": "is.workflow.actions.comment",
        "WFWorkflowActionParameters": {
            "WFCommentActionText": "由「信息」自动化触发，从触发的短信（快捷指令输入）中"
                                   "提取 X-X-XXXX 格式取件码。",
        },
    },
    # 从输入中获取文本：把自动化传入的「信息」对象转成短信正文
    {
        "WFWorkflowActionIdentifier": "is.workflow.actions.detect.text",
        "WFWorkflowActionParameters": {
            "UUID": text_uuid,
            "WFInput": attachment({"Type": "ExtensionInput"}),
        },
    },
    # 匹配文本：在短信正文中查找取件码
    {
        "WFWorkflowActionIdentifier": "is.workflow.actions.text.match",
        "WFWorkflowActionParameters": {
            "UUID": match_uuid,
            "WFMatchTextPattern": PATTERN,
            "WFMatchTextCaseSensitive": False,
            "text": token_string("\uFFFC", [sms_text]),
        },
    },
    # 如果 匹配 有任何值
    {
        "WFWorkflowActionIdentifier": "is.workflow.actions.conditional",
        "WFWorkflowActionParameters": {
            "GroupingIdentifier": if_group,
            "WFControlFlowMode": 0,
            "WFCondition": 100,
            "WFInput": {"Type": "Variable", "Variable": attachment(matches)},
        },
    },
    # 多个取件码用空格拼接
    {
        "WFWorkflowActionIdentifier": "is.workflow.actions.text.combine",
        "WFWorkflowActionParameters": {
            "UUID": combine_uuid,
            "text": attachment(matches),
            "WFTextSeparator": "Spaces",
        },
    },
    {
        "WFWorkflowActionIdentifier": "is.workflow.actions.setclipboard",
        "WFWorkflowActionParameters": {"WFInput": attachment(codes)},
    },
    {
        "WFWorkflowActionIdentifier": "is.workflow.actions.notification",
        "WFWorkflowActionParameters": {
            "WFNotificationActionTitle": token_string("📦 取件码 \uFFFC", [codes]),
            "WFNotificationActionBody": "已复制到剪贴板，解锁后可直接粘贴",
            "WFNotificationActionSound": True,
        },
    },
    # 否则：未识别到取件码，显示收到的内容便于排查
    {
        "WFWorkflowActionIdentifier": "is.workflow.actions.conditional",
        "WFWorkflowActionParameters": {
            "GroupingIdentifier": if_group,
            "WFControlFlowMode": 1,
        },
    },
    {
        "WFWorkflowActionIdentifier": "is.workflow.actions.notification",
        "WFWorkflowActionParameters": {
            "WFNotificationActionTitle": "未识别到取件码",
            "WFNotificationActionBody": token_string("收到内容：\uFFFC", [sms_text]),
        },
    },
    # 结束如果
    {
        "WFWorkflowActionIdentifier": "is.workflow.actions.conditional",
        "WFWorkflowActionParameters": {
            "GroupingIdentifier": if_group,
            "WFControlFlowMode": 2,
        },
    },
]

# 接收任意类型输入（自动化传入的是「信息」对象，而不是纯文本）
INPUT_CLASSES = [
    "WFAppContentItem", "WFAppStoreAppContentItem", "WFArticleContentItem",
    "WFContactContentItem", "WFDateContentItem", "WFEmailAddressContentItem",
    "WFFolderContentItem", "WFGenericFileContentItem", "WFImageContentItem",
    "WFiTunesProductContentItem", "WFLocationContentItem", "WFDCMapsLinkContentItem",
    "WFAVAssetContentItem", "WFPDFContentItem", "WFPhoneNumberContentItem",
    "WFRichTextContentItem", "WFSafariWebPageContentItem", "WFStringContentItem",
    "WFURLContentItem",
]

shortcut = {
    "WFWorkflowClientVersion": "3107.0.8.2",
    "WFWorkflowClientRelease": "22.1",
    "WFWorkflowMinimumClientVersion": 900,
    "WFWorkflowMinimumClientVersionString": "900",
    "WFWorkflowTypes": [],
    "WFWorkflowIcon": {
        "WFWorkflowIconStartColor": 4292093695,
        "WFWorkflowIconGlyphNumber": 59511,
    },
    "WFWorkflowImportQuestions": [],
    "WFWorkflowInputContentItemClasses": INPUT_CLASSES,
    "WFWorkflowOutputContentItemClasses": [],
    "WFWorkflowHasShortcutInputVariables": True,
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
