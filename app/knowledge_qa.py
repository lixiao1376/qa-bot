import json
import os
import re
from pathlib import Path

from openai import OpenAI

from app.image_retriever import retrieve_images


BASE_DIR = Path(__file__).resolve().parent.parent
MANUAL_PATH = BASE_DIR / "knowledge_base/processed/manual.md"


if not os.getenv("DEEPSEEK_API_KEY"):
    raise RuntimeError("没有配置 DEEPSEEK_API_KEY")


client = OpenAI(
    api_key=os.getenv("DEEPSEEK_API_KEY"),
    base_url=os.getenv("DEEPSEEK_BASE_URL"),
    timeout=180.0,
    max_retries=1,
)

MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek")

MAX_HISTORY_MESSAGES = 200
MAX_HISTORY_MESSAGE_CHARS = 8_000
MAX_HISTORY_TOTAL_CHARS = 120_000


def load_manual():
    """读取手册，并移除图片 Markdown，保留给模型使用的正文。"""

    if not MANUAL_PATH.exists():
        raise FileNotFoundError(f"知识库文件不存在：{MANUAL_PATH}")

    manual = MANUAL_PATH.read_text(encoding="utf-8")
    manual = re.sub(
        r"!\[[^\]]*\]\([^)]*\)",
        "",
        manual
    )

    return re.sub(
        r"\n{3,}",
        "\n\n",
        manual
    ).strip()


def build_image_context(images):
    """把图片描述整理成模型可用的辅助上下文。"""

    if not images:
        return "无相关图片。"

    lines = []

    for index, image in enumerate(images, 1):
        heading = " > ".join(
            str(item)
            for item in image.get("heading_path", [])
            if str(item).strip()
        )

        lines.append(
            "\n"
            f"图片 {index}：{image.get('id', '')}\n"
            f"所属章节：{heading or image.get('section', '')}\n"
            f"图片描述：{image.get('description', '')}"
        )

    return "\n".join(lines)


def filter_images_by_system(images, question):
    """
    根据问题中的操作系统偏好过滤图片。

    如果问题同时提到 Windows 和 Linux，或者两者都没提到，则不过滤。
    """

    text = question.lower()

    windows_terms = (
        "windows",
        "win10",
        "win11",
        "win7",
        "win8",
    )

    linux_terms = (
        "linux",
        "ubuntu",
        "centos",
        "debian",
        "rocky",
    )

    wants_windows = any(term in text for term in windows_terms)
    wants_linux = any(term in text for term in linux_terms)

    if wants_windows == wants_linux:
        return images

    system_name = "windows" if wants_windows else "linux"

    def match_system(image):
        searchable = " ".join(
            [
                *(image.get("heading_path", []) or []),
                image.get("section", ""),
                image.get("subsection", ""),
                *(image.get("keywords", []) or []),
            ]
        ).lower()

        return system_name in searchable

    filtered = [image for image in images if match_system(image)]

    return filtered or images


def normalize_user_images(images):
    """整理用户上传的图片，并过滤非法 data URL。"""

    if not isinstance(images, (list, tuple)):
        return []

    normalized = []

    for image in images:
        if not isinstance(image, str):
            continue

        if not image.startswith("data:image/"):
            continue

        normalized.append(image)

    return normalized


def normalize_history(history):
    """整理会话历史，并按最新优先策略控制上下文长度。"""

    if not isinstance(history, (list, tuple)):
        return []

    selected = []
    total_chars = 0

    for item in reversed(history):
        if len(selected) >= MAX_HISTORY_MESSAGES:
            break

        if isinstance(item, dict):
            role = item.get("role")
            content = item.get("content")
        else:
            role = getattr(item, "role", None)
            content = getattr(item, "content", "")

        if role not in ("user", "assistant"):
            continue

        content = str(content or "").strip()

        if not content or content == "已停止生成。":
            continue

        content = content[:MAX_HISTORY_MESSAGE_CHARS]

        if total_chars + len(content) > MAX_HISTORY_TOTAL_CHARS:
            break

        selected.append(
            {
                "role": role,
                "content": content,
            }
        )
        total_chars += len(content)

    selected.reverse()

    return selected


def build_user_content(user_prompt, user_images):
    """构造 OpenAI 多模态用户消息。"""

    content = [
        {
            "type": "text",
            "text": user_prompt
        }
    ]

    content.extend(
        {
            "type": "image_url",
            "image_url": {
                "url": image
            }
        }
        for image in user_images
    )

    return content


def sanitize_request_payload_for_log(payload):
    """日志中保留完整请求结构，但不打印图片 base64 内容。"""

    sanitized = {
        **payload,
        "messages": []
    }

    for message in payload["messages"]:
        content = message.get("content")

        if not isinstance(content, list):
            sanitized["messages"].append(message)
            continue

        sanitized_content = []

        for part in content:
            if (
                part.get("type") == "image_url"
                and isinstance(part.get("image_url"), dict)
            ):
                url = part["image_url"].get("url", "")
                mime_type = url[5:url.find(";")] if url.startswith("data:") else "unknown"
                sanitized_part = {
                    **part,
                    "image_url": {
                        "url": (
                            f"<{mime_type};base64 omitted, "
                            f"{len(url)} chars>"
                        )
                    }
                }
                sanitized_content.append(sanitized_part)
            else:
                sanitized_content.append(part)

        sanitized["messages"].append(
            {
                **message,
                "content": sanitized_content
            }
        )

    return sanitized


def ask_question(question: str, user_images=None, history=None):
    """根据手册、相关图片描述和用户上传图片生成回答。"""

    if not question or not question.strip():
        raise ValueError("问题不能为空")

    question = question.strip()
    user_images = normalize_user_images(user_images)
    history = normalize_history(history)
    manual = load_manual()

    print(f"已加载知识库，字符数：{len(manual)}")
    print("开始检索相关图片...")

    images = retrieve_images(question=question)
    images = filter_images_by_system(images, question)

    print(f"图片检索完成，找到 {len(images)} 张图片")

    system_prompt = """你是企业内部《AI Coding 编程使用手册》的技术支持助手。

你的回答策略是“手册优先，通用知识补充”：
1. 如果【手册内容】能回答用户问题，必须严格依据手册内容回答。
2. 如果手册没有覆盖、只覆盖一部分，或者用户问的是通用技术问题，则基于你的技术知识和推理给出可用答案。
3. 手册没有直接说明时，回答开头先写“手册中没有直接说明”，再给出你的分析和建议。
4. 对公司内部路径、账号、权限、服务器地址、审批流程等无法从手册确认的信息，不要编造；可以说这些信息需要向管理员确认。
5. 对通用操作系统、VSCode、网络、命令行、配置文件等问题，可以基于通用技术知识推理回答。
6. 如果用户上传了报错截图，先读取截图里可见的报错信息、路径、命令、端口和版本号；无法辨认的内容不要猜测。

上下文使用规则：
1. 历史对话只用于理解当前问题的指代、用户环境、已尝试步骤和前序结论。
2. 当前问题优先于历史问题；历史信息与手册冲突时，以手册为准。
3. 不要因为历史内容主动扩展与当前问题无关的回答。

诊断与信息收集规则：
1. 用户描述安装失败、配置无效、登录失败、模型列表异常、命令执行失败、超时、断连或报错时，先判断现有信息是否足以定位原因。
2. 信息不足时，不要直接给最终结论。先给出一个最可能的原因和可安全执行的初步检查，再向用户索要关键信息。
3. 按问题类型向用户索要相关证据，并按优先级排序：
   - 高优先级：能直接暴露错误原因的内容，例如 VSCode Output 面板中 Codex / OpenAI Codex 日志的报错截图（包含第一条 ERROR 附近的完整上下文）、报错弹窗、终端输出或安装 VSIX 时的完整错误截图；
   - 中优先级：仅在现有线索指向配置、环境或版本问题时索要，例如 config.toml、models.json、auth.json 的相关片段，操作系统和环境（Windows/VDI、Linux Docker、Linux 宿主机、硬件 Linux），VSCode 版本和 Codex 扩展版本；
   - 低优先级：发生时间、复现步骤等补充信息。只有在前两类信息仍不足以定位问题时才索要。
4. 引导用户获取 Codex 日历时，明确说明操作路径：打开 VSCode 底部 Output 面板，在右上角下拉列表选择 Codex 或 OpenAI Codex，再截图或复制从报错开始到结束的日志。
5. 索要配置文件时，必须提醒用户遮住 api-key、token、password 等敏感字段；不要索要完整密钥。
6. 用户已经上传截图时，先提取可见的错误码、堆栈、路径、命令、端口、版本号和网络/权限线索；看不清的内容明确说明看不清，不要猜测。
7. 如果用户只说“安装失败”“不能用”“报错了”这类笼统信息，必须追问具体报错文本或截图，并同时给一个可以先做的安全检查步骤。
8. 信息足够后，再给结论、原因分析和编号处理步骤。

回答要求：
1. 第一句话直接给出结论，不要寒暄。
2. 操作类问题必须使用编号步骤，保留关键点击路径、菜单名称、按钮名称。
3. 配置类问题必须列清楚配置项、值和适用环境。
4. 手册中出现的路径、命令、文件名、配置项必须严格保留原文，不要翻译、改写或省略。
5. 明确区分 Windows 和 Linux、硬件同学和软件同学、Codex 和 Pi Agent。
6. 只回答和用户问题直接相关的内容，不要扩展无关背景。
7. 不确定的信息要明确说明“不确定”或“需要确认”，不要伪装成手册已有内容。
8. 不要输出“作为 AI”“根据手册内容”“根据图片描述”等冗余表达。
9. 不要输出图片链接、Markdown 图片语法或任何截图说明。
10. 使用中文回答，语气专业、直接、简洁。
11. 诊断类问题信息不足时，按“初步判断 / 请提供 / 可以先检查”三段输出。“请提供”先列高优先级，再列必要的中优先级；低优先级信息仅在仍无法定位问题时列出。不限制数量，但不要为了凑清单而索要低价值信息，并写清楚获取路径。
"""

    user_prompt = f"""【手册内容】

{manual}


【相关图片描述】

{build_image_context(images)}


【用户上传图片】

{f"共 {len(user_images)} 张，已随本消息附上。" if user_images else "无。"}


【用户问题】

{question}


【输出要求】

1. 先给结论。
2. 操作问题用编号步骤。
3. 配置问题列出配置项和值。
4. 手册中有依据时，严格按手册回答。
5. 手册中没有直接说明时，先说明“手册中没有直接说明”，再基于通用技术知识给出分析和建议。
6. 有报错截图时，先给出最可能的原因，再给编号处理步骤。
7. 诊断类问题信息不足时，按“初步判断 / 请提供 / 可以先检查”三段输出。“请提供”按优先级排序，优先索要能直接定位错误的信息，尽量避免索要低优先级信息，并写清楚获取路径。
8. 不要编造公司内部信息，不要提及图片。
"""

    user_content = build_user_content(
        user_prompt,
        user_images
    )

    print("正在调用模型生成回答...")

    request_payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            *history,
            {"role": "user", "content": user_content},
        ],
        "temperature": 0.1,
        "reasoning_effort": "high",
        "thinking": {"type": "enabled"},
    }

    print("========== AI 请求 JSON ==========")
    print(
        json.dumps(
            sanitize_request_payload_for_log(request_payload),
            ensure_ascii=False,
            indent=2
        )
    )
    print("========== AI 请求 JSON 结束 ==========")

    response = client.chat.completions.create(
        model=request_payload["model"],
        messages=request_payload["messages"],
        temperature=request_payload["temperature"],
        extra_body={
            "reasoning_effort": request_payload["reasoning_effort"],
            "thinking": request_payload["thinking"],
        },
    )

    message = response.choices[0].message
    reasoning_content = getattr(message, "reasoning_content", None)
    print(
        "Thinking 检测："
        f"model={response.model}, "
        f"reasoning_content存在={reasoning_content is not None}, "
        f"reasoning_content字符数={len(reasoning_content or '')}"
    )

    answer = message.content

    if not answer:
        answer = "模型没有返回回答。"

    print("回答生成完成")

    usage = getattr(response, "usage", None)

    return {
        "question": question,
        "answer": answer.strip(),
        "images": images,
        "usage": {
            "model": response.model or MODEL,
            "prompt_tokens": (
                getattr(usage, "prompt_tokens", None) if usage else None
            ),
            "completion_tokens": (
                getattr(usage, "completion_tokens", None) if usage else None
            ),
        },
    }


if __name__ == "__main__":
    user_question = input("请输入问题：")

    try:
        result = ask_question(user_question)

        print("\n========== AI 回答 ==========\n")
        print(result["answer"])

        print("\n========== 相关图片 ==========\n")

        for image in result["images"]:
            print(
                f"{image['id']} {image['filename']} "
                f"相似度：{image['score']}"
            )
            print("-" * 50)

    except Exception as exc:
        print(f"问答失败：{exc}")
