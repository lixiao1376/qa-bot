
import json
import re
from pathlib import Path
from collections import Counter


# 项目根目录
BASE_DIR = Path(__file__).resolve().parent.parent

# 图片元数据文件
METADATA_PATH = (
    BASE_DIR / "knowledge_base/processed/image_metadata.json"
)

# 各字段权重。
#
# 图片检索的第一依据应该是“图片实际内容”，所以 description 和 keywords
# 占主要权重；heading_path 只用于辅助判断业务上下文。
# section/subsection 与 heading_path 存在重复信息，只保留较小权重。
WEIGHTS = {
    "description": 0.45,
    "keywords": 0.30,
    "heading_path": 0.15,
    "subsection": 0.05,
    "section": 0.05,
}

# 无描述的图片无法参与内容检索，只能被误召回。
MIN_DESCRIPTION_LENGTH = 20

# 当前字段覆盖率打分下，0.50 过高
DEFAULT_THRESHOLD = 0.30

# 默认只按相关性阈值返回图片。
# top_k 不作为默认限制；需要控制上下文长度时可以显式传入。
DEFAULT_TOP_K = None

# 手册里存在多个相似产品，扩展安装这类操作词无法区分它们。
# 当用户问题或上下文明确指定某个产品时，过滤掉其他产品的图片。
PRODUCT_ALIASES = {
    "codex": (
        "codex",
        "openai.chatgpt",
        "openai chatgpt",
        "chatgpt",
    ),
    "pi_agent": (
        "pi agent",
        "pi-agent",
        "pendant",
        "pi for vscode",
        "pi for vscodium",
        "pi",
    ),
}


def load_image_metadata():
    """读取图片元数据"""

    if not METADATA_PATH.exists():
        raise FileNotFoundError(
            f"图片元数据不存在：{METADATA_PATH}"
        )

    with open(METADATA_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def tokenize(text):
    """
    中英文混合分词。

    中文：连续中文字符生成二元词。
    英文和数字：保留完整单词。
    """

    if isinstance(text, list):
        text = " ".join(str(x) for x in text)

    text = str(text).lower()

    english_words = re.findall(
        r"[a-z0-9_]+",
        text
    )

    chinese_parts = re.findall(
        r"[\u4e00-\u9fff]+",
        text
    )

    words = list(english_words)

    for part in chinese_parts:
        if len(part) == 1:
            words.append(part)
        else:
            for i in range(len(part) - 1):
                words.append(part[i:i + 2])

    return words


def detect_products(text):
    """识别文本中明确提到的产品实体。"""

    if isinstance(text, list):
        text = " ".join(str(x) for x in text)

    text = str(text).lower()
    products = set()

    for product, aliases in PRODUCT_ALIASES.items():
        for alias in aliases:
            pattern = (
                rf"(?<![a-z0-9]){re.escape(alias)}"
                rf"(?![a-z0-9])"
            )

            if re.search(pattern, text):
                products.add(product)
                break

    return products


def get_image_products(image):
    """
    获取图片的主要产品。

    只使用标题路径、章节和 keywords 判断主产品；
    description 中可能只是顺带提到其他产品，例如 Codex 目录里也列出了 Pi Agent 的 VSIX。
    """

    heading_parts = []
    heading_parts.extend(image.get("heading_path", []) or [])
    heading_parts.append(image.get("section", ""))
    heading_parts.append(image.get("subsection", ""))

    heading_products = detect_products(heading_parts)

    # 章节能确定主产品时优先使用章节，避免 keywords 中顺带出现的
    # 其他产品名造成误判，例如 Pi Agent 截图里也显示了 Codex Audio。
    if heading_products:
        return heading_products

    return detect_products(image.get("keywords", []) or [])


def field_similarity(question_words, field_text):
    """
    计算用户问题与某个元数据字段的匹配程度。
    返回 0~1 的分数。
    """

    if isinstance(field_text, list):
        field_text = " ".join(str(x) for x in field_text)

    if not field_text:
        return 0.0, []

    field_words = tokenize(field_text)

    if not field_words:
        return 0.0, []

    question_counter = Counter(question_words)
    field_counter = Counter(field_words)

    common_words = question_counter & field_counter

    matched_count = sum(common_words.values())
    total_count = sum(question_counter.values())

    if total_count == 0:
        return 0.0, []

    score = matched_count / total_count

    matched_words = list(common_words.keys())

    return min(score, 1.0), matched_words


def calculate_similarity(question, image):
    """
    按照不同字段的权重计算综合匹配分数。
    """

    question_words = tokenize(question)

    if not question_words:
        return 0.0, {}

    # 图片元数据字段
    fields = {
        "heading_path": image.get("heading_path", []),
        "subsection": image.get("subsection", ""),
        "description": image.get("description", ""),
        "keywords": image.get("keywords", []),
        "section": image.get("section", ""),
    }

    total_score = 0.0
    details = {}

    for field_name, weight in WEIGHTS.items():

        field_score, matched_words = field_similarity(
            question_words,
            fields[field_name]
        )

        weighted_score = field_score * weight

        total_score += weighted_score

        details[field_name] = {
            "raw_score": round(field_score, 4),
            "weight": weight,
            "weighted_score": round(weighted_score, 4),
            "matched_words": matched_words
        }

    return round(total_score, 4), details


def retrieve_images(
    question,
    threshold=DEFAULT_THRESHOLD,
    top_k=DEFAULT_TOP_K,
    context=""
):
    """
    根据相似度阈值检索图片。

    筛选规则：
    1. 必须已有有效的图片描述；
    2. 综合分数必须达到 threshold；
    3. top_k 仅作为可选上限，默认不启用。

    context 可以传入当前命中的文本片段、章节标题或会话上下文。
    当问题本身没有写明 Codex / Pi Agent 时，上下文中的产品名也可以用来过滤图片。
    """

    images = load_image_metadata()

    results = []
    query_products = detect_products(
        f"{question} {context}"
    )

    for image in images:

        image_path = BASE_DIR / image.get("path", "")

        # 不返回本地已经缺失的图片，避免问答时引用失效资源。
        if not image_path.is_file():
            continue

        # 图片描述是主要检索依据。没有描述的图片会被大量误召回。
        if len(image.get("description", "").strip()) < MIN_DESCRIPTION_LENGTH:
            continue

        image_products = get_image_products(image)

        # 明确指定产品时，排除其他产品的图片。
        # 如果问题和上下文同时提到多个产品，则不过滤，交给分数排序。
        if (
            query_products
            and image_products
            and not (query_products & image_products)
        ):
            continue

        score, details = calculate_similarity(
            question,
            image
        )

        # 只保留达到阈值的图片
        if score >= threshold:
            results.append({
                "id": image.get("id"),
                "filename": image.get("filename"),
                "path": str(image_path),
                "section": image.get("section", ""),
                "subsection": image.get("subsection", ""),
                "heading_path": image.get("heading_path", []),
                "description": image.get("description", ""),
                "keywords": image.get("keywords", []),
                "products": sorted(image_products),
                "score": score,
                "score_details": details,
            })

    # 按相似度从高到低排序，并限制返回数量
    results.sort(
        key=lambda x: x["score"],
        reverse=True
    )

    if top_k is not None:
        results = results[:top_k]

    return results


if __name__ == "__main__":

    print("========== 图片检索测试 ==========")

    question = input("请输入问题：")

    results = retrieve_images(
        question=question,
        threshold=DEFAULT_THRESHOLD,
        top_k=DEFAULT_TOP_K
    )

    if not results:
        print("\n没有找到相关图片。")

    else:
        print(f"\n找到 {len(results)} 张相关图片：\n")

        for index, image in enumerate(results, 1):

            print(f"第 {index} 张图片")
            print(f"图片 ID：{image['id']}")
            print(f"文件名：{image['filename']}")
            print(f"所属章节：{image['section']}")
            print(f"小标题：{image['subsection']}")
            print(f"标题路径：{' > '.join(image['heading_path'])}")
            print(f"综合匹配分数：{image['score']}")
            print(f"图片描述：{image['description']}")

            print("\n各字段匹配详情：")

            for field, detail in image["score_details"].items():
                print(
                    f"{field}: "
                    f"原始分数={detail['raw_score']}, "
                    f"权重={detail['weight']}, "
                    f"加权分数={detail['weighted_score']}, "
                    f"命中词={detail['matched_words']}"
                )

            print(f"\n图片路径：{image['path']}")
            print("-" * 60)
