
import os
import json
import base64
import mimetypes
import re
from pathlib import Path

from openai import OpenAI


# 项目根目录
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# 图片元数据文件
METADATA_PATH = (
    PROJECT_ROOT / "knowledge_base/processed/image_metadata.json"
)

# DeepSeek API
client = OpenAI(
    api_key=os.getenv("DEEPSEEK_API_KEY"),
    base_url=os.getenv("DEEPSEEK_BASE_URL")
)

MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek")


def describe_image(
    image_path: Path,
    heading_path: list,
    section: str = "",
    subsection: str = ""
) -> dict:
    """结合图片所属章节，生成图片描述和检索关键词"""

    # 读取图片并转换为 Base64
    with open(image_path, "rb") as f:
        image_data = base64.b64encode(
            f.read()
        ).decode("utf-8")

    # 获取图片 MIME 类型
    mime_type = mimetypes.guess_type(
        image_path.name
    )[0] or "image/png"

    image_url = f"data:{mime_type};base64,{image_data}"

    # 清理标题中的多余分隔符
    clean_heading_path = [
        re.sub(r"^\s*[|｜]\s*", "", str(x)).strip()
        for x in heading_path
        if str(x).strip()
    ]

    heading_text = " > ".join(clean_heading_path)

    prompt = f"""
你是一个专业的技术文档图片分析助手。

这张图片来自《AI Coding 编程使用手册》。

【图片所属章节】
{section}

【图片所属小节】
{subsection}

【完整标题路径】
{heading_text}

请结合图片实际内容和所属章节，分析这张图片。

特别注意：

1. 必须明确图片涉及的软件或工具，例如 Codex、Pi Agent、VSCode。
2. 必须结合所属章节判断图片的业务背景。
3. 不要将 Codex 的配置图片描述成 Pi Agent 的配置图片。
4. 不要仅根据章节标题猜测图片内容，必须以图片实际内容为依据。
5. 识别图片中的关键菜单、按钮、配置项、命令和参数。
6. 说明图片展示的具体操作，以及能帮助用户解决什么问题。
7. 如果图片中的文字无法辨认，不要编造。

请返回 JSON 格式，结构如下：

{{
    "description": "具体、准确的中文图片描述",
    "keywords": [
        "软件名称",
        "操作名称",
        "关键配置项",
        "其他检索关键词"
    ]
}}

关键词要求：
- 关键词应当与图片实际内容有关。
- 软件名称和所属功能应优先保留。
- 不要添加图片中没有依据的功能。
- 只返回 JSON，不要输出其他解释。
"""

    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": prompt
                    },
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": image_url,
                            "detail": "high"
                        }
                    }
                ]
            }
        ],
        temperature=0.2
    )

    result = response.choices[0].message.content

    if not result:
        raise ValueError("模型没有返回图片描述")

    # 兼容模型返回 Markdown JSON 代码块的情况
    result = result.strip()
    result = re.sub(r"^```json\s*", "", result)
    result = re.sub(r"^```\s*", "", result)
    result = re.sub(r"\s*```$", "", result)

    data = json.loads(result)

    description = data.get("description", "").strip()
    keywords = data.get("keywords", [])

    if not description:
        raise ValueError("模型返回的图片描述为空")

    return {
        "description": description,
        "keywords": keywords
    }


def main():

    if not os.getenv("DEEPSEEK_API_KEY"):
        raise RuntimeError(
            "没有配置 DEEPSEEK_API_KEY"
        )

    if not METADATA_PATH.exists():
        raise FileNotFoundError(
            f"图片元数据不存在：{METADATA_PATH}"
        )

    # 读取图片元数据
    with open(
        METADATA_PATH,
        "r",
        encoding="utf-8"
    ) as f:
        images = json.load(f)

    print(f"发现 {len(images)} 张图片，开始生成描述...\n")

    success = 0
    failed = 0

    for index, item in enumerate(images, 1):

        image_id = item["id"]
        image_path = PROJECT_ROOT / item["path"]

        # 已经有描述的图片跳过
        if item.get("description", "").strip():
            print(f"[跳过] {image_id} 已有描述")
            continue

        if not image_path.exists():
            print(
                f"[失败] {image_id} 图片不存在：{image_path}"
            )
            failed += 1
            continue

        print(
            f"[{index}/{len(images)}] 正在分析 {image_id}..."
        )

        heading_path = item.get("heading_path", [])

        try:
            result = describe_image(
                image_path=image_path,
                heading_path=heading_path,
                section=item.get("section", ""),
                subsection=item.get("subsection", "")
            )

            item["description"] = result["description"]
            item["keywords"] = result["keywords"]

            print(f"[成功] {image_id}")
            print(f"章节：{heading_path}")
            print(f"描述：{result['description']}")
            print(f"关键词：{result['keywords']}\n")

            success += 1

        except Exception as e:

            print(f"[失败] {image_id}: {e}\n")
            failed += 1

        finally:
            # 每处理一张图片就保存一次
            with open(
                METADATA_PATH,
                "w",
                encoding="utf-8"
            ) as f:
                json.dump(
                    images,
                    f,
                    ensure_ascii=False,
                    indent=2
                )

    print("\n图片描述生成完成！")
    print(f"成功：{success}")
    print(f"失败：{failed}")
    print(f"元数据文件：{METADATA_PATH}")


if __name__ == "__main__":
    main()
