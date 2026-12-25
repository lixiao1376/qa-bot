import json
import mimetypes
import re
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from docx.table import Table
from docx.oxml.text.paragraph import CT_P
from docx.oxml.table import CT_Tbl


# 项目根目录
BASE_DIR = Path(__file__).resolve().parent.parent

# Word 原始文件
SOURCE_FILE = BASE_DIR / "knowledge_base/source/manual.docx"

# 解析结果目录
OUTPUT_DIR = BASE_DIR / "knowledge_base/processed"

# 图片保存目录
IMAGE_DIR = BASE_DIR / "knowledge_base/images"


def get_blocks(parent):
    """按照原始顺序遍历文档中的段落和表格。"""

    element = (
        parent.element.body
        if hasattr(parent.element, "body")
        else parent._tc
    )

    for child in element.iterchildren():
        if isinstance(child, CT_P):
            yield Paragraph(child, parent)

        elif isinstance(child, CT_Tbl):
            yield Table(child, parent)


def get_image_extension(image_part):
    """根据图片 MIME 类型获取扩展名。"""

    extension = mimetypes.guess_extension(
        image_part.content_type
    )

    return extension or ".png"


def get_heading_level(paragraph):
    """
    获取 Word 标题级别。

    支持：
    Heading 1、Heading 2、Heading 3
    标题 1、标题 2、标题 3

    如果不是标题，返回 None。
    """

    style_name = (
        paragraph.style.name
        if paragraph.style else ""
    )

    match = re.search(
        r"(?:Heading|标题)\s*(\d+)",
        style_name,
        re.IGNORECASE
    )

    if match:
        return int(match.group(1))

    return None


STEP_TITLE_RE = re.compile(
    r"^步骤[一二三四五六七八九十]+[：:]\s*"
)

STEP_SPLIT_RE = re.compile(
    r"(?=步骤[一二三四五六七八九十]+[：:])"
)

SHELL_COMMAND_RE = re.compile(
    r"^(?:module\s+load|code|source|export|cd|ls|pwd|python3?|pip3?|npm|docker)\b"
)


def normalize_text(text):
    """整理文本中的空白字符，保留有意义的换行。"""

    return re.sub(
        r"[ \t\r]+",
        " ",
        str(text or "")
    ).strip()


def normalize_inline_text(text):
    """将文本压缩成适合单行展示的格式。"""

    return re.sub(
        r"\s+",
        " ",
        str(text or "")
    ).strip()


def split_json_blocks(text):
    """把正文和 JSON 配置拆开，便于 JSON 使用代码块展示。"""

    decoder = json.JSONDecoder()
    result = []
    cursor = 0
    search_start = 0

    while search_start < len(text):
        start = text.find("{", search_start)

        if start == -1:
            break

        try:
            value, end = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            search_start = start + 1
            continue

        if end - start < 80:
            search_start = start + 1
            continue

        before = text[cursor:start].strip()

        if before:
            result.append(("text", before))

        result.append(("json", value))
        cursor = end
        search_start = end

    tail = text[cursor:].strip()

    if tail:
        result.append(("text", tail))

    return result


def is_shell_block(text):
    """判断文本是否是一段 Shell 命令。"""

    lines = [
        normalize_text(line)
        for line in str(text or "").splitlines()
        if normalize_text(line)
    ]

    return bool(lines) and all(
        SHELL_COMMAND_RE.match(line)
        for line in lines
    )


def format_step_list(text):
    """把“步骤一 / 步骤二”格式的说明拆成编号列表。"""

    parts = [
        part.strip()
        for part in STEP_SPLIT_RE.split(text)
        if part.strip()
    ]

    if len(parts) <= 1:
        return [normalize_inline_text(text)]

    items = []

    for part in parts:
        content = STEP_TITLE_RE.sub(
            "",
            normalize_inline_text(part)
        )

        if content:
            items.append(content)

    return [
        f"{index}. {item}"
        for index, item in enumerate(items, 1)
    ]


def format_text_block(text):
    """将一段 Word 文本转换成更清晰的 Markdown。"""

    text = normalize_text(text)

    if not text:
        return []

    if is_shell_block(text):
        command_lines = [
            normalize_text(line)
            for line in text.splitlines()
            if normalize_text(line)
        ]

        return [
            "```bash\n"
            + "\n".join(command_lines)
            + "\n```"
        ]

    blocks = []

    for kind, value in split_json_blocks(text):
        if kind == "json":
            blocks.append(
                "```json\n"
                + json.dumps(
                    value,
                    ensure_ascii=False,
                    indent=2
                )
                + "\n```"
            )
            continue

        if STEP_SPLIT_RE.search(value):
            blocks.extend(format_step_list(value))
        else:
            blocks.append(normalize_text(value))

    return blocks


def format_table_cell(text):
    """把单元格内容整理成合法的 Markdown 表格单元格。"""

    text = normalize_text(text)
    text = re.sub(
        r"\s*\n\s*",
        "<br>",
        text
    )

    return text.replace("|", "\\|")


def format_markdown_table(rows):
    """生成带表头分隔行的 Markdown 表格。"""

    width = max(len(row) for row in rows)
    normalized_rows = [
        [
            format_table_cell(cell)
            for cell in row
        ] + [""] * (width - len(row))
        for row in rows
    ]

    lines = [
        "| " + " | ".join(normalized_rows[0]) + " |",
        "| " + " | ".join(["---"] * width) + " |"
    ]

    lines.extend(
        "| " + " | ".join(row) + " |"
        for row in normalized_rows[1:]
    )

    return "\n".join(lines)


class DocumentParser:

    def __init__(self, source_file):

        self.source_file = Path(source_file)

        self.image_counter = 0
        self.images = []
        self.chunks = []
        self.markdown_lines = []
        self.image_markdowns = {}
        self.existing_image_metadata = self.load_existing_image_metadata()

        # 保存当前标题层级
        self.heading_stack = {}

    def load_existing_image_metadata(self):
        """读取已有图片描述，避免重新解析时丢失人工或模型生成的信息。"""

        metadata_path = OUTPUT_DIR / "image_metadata.json"

        if not metadata_path.exists():
            return {}

        try:
            metadata = json.loads(
                metadata_path.read_text(encoding="utf-8")
            )

            return {
                item.get("id"): item
                for item in metadata
                if isinstance(item, dict) and item.get("id")
            }
        except (json.JSONDecodeError, OSError):
            return {}

    def get_heading_info(self):
        """获取当前图片所在的标题路径。"""

        heading_path = [
            self.heading_stack[level]
            for level in sorted(self.heading_stack)
        ]

        section = (
            heading_path[0]
            if heading_path else "未分类"
        )

        subsection = (
            heading_path[1]
            if len(heading_path) > 1 else ""
        )

        return {
            "section": section,
            "subsection": subsection,
            "heading_path": heading_path
        }

    def extract_images(self, paragraph, append_markdown=True):
        """提取当前段落中的图片。"""

        image_ids = []

        blips = paragraph._p.xpath(".//a:blip")

        for blip in blips:

            relationship_id = blip.get(
                qn("r:embed")
            )

            if not relationship_id:
                continue

            image_part = (
                paragraph.part.related_parts.get(
                    relationship_id
                )
            )

            if image_part is None:
                continue

            self.image_counter += 1

            image_id = f"img_{self.image_counter:03d}"

            extension = get_image_extension(
                image_part
            )

            filename = image_id + extension

            image_path = IMAGE_DIR / filename

            # 保存原始图片；内容未变化时避免重复写入
            if (
                not image_path.exists()
                or image_path.read_bytes() != image_part.blob
            ):
                image_path.write_bytes(image_part.blob)

            # 获取当前章节信息
            heading_info = self.get_heading_info()

            previous_image = self.existing_image_metadata.get(
                image_id,
                {}
            )

            image_info = {
                "id": image_id,
                "filename": filename,
                "path": f"knowledge_base/images/{filename}",

                "section": heading_info["section"],
                "subsection": heading_info["subsection"],
                "heading_path": heading_info["heading_path"],

                "description": previous_image.get("description", ""),
                "keywords": previous_image.get("keywords", []),

                "content_type": image_part.content_type
            }

            self.images.append(image_info)
            image_ids.append(image_id)

            image_markdown = f"![{image_id}](../images/{filename})"
            self.image_markdowns[image_id] = image_markdown

            if append_markdown:
                self.markdown_lines.append(image_markdown)

        return image_ids

    def add_chunk(self, text, image_ids):
        """保存文字块和图片关联。"""

        if not text and not image_ids:
            return

        heading_info = self.get_heading_info()

        chunk = {
            "chunk_id": f"chunk_{len(self.chunks) + 1:03d}",
            "title": heading_info["section"],
            "section": heading_info["section"],
            "subsection": heading_info["subsection"],
            "heading_path": heading_info["heading_path"],
            "content": "\n\n".join(format_text_block(text)),
            "image_ids": image_ids
        }

        self.chunks.append(chunk)

    def process_paragraph(self, paragraph):
        """处理一个段落及其图片。"""

        text = paragraph.text.strip()

        # 获取 Word 标题级别
        heading_level = get_heading_level(paragraph)

        if heading_level is not None and text:

            # 更新当前标题层级
            self.heading_stack[heading_level] = text

            # 删除比当前标题更低的层级
            for level in list(self.heading_stack):
                if level > heading_level:
                    del self.heading_stack[level]

            # 按实际标题层级生成 Markdown
            markdown_prefix = "#" * min(
                heading_level, 6
            )

            self.markdown_lines.append(
                f"{markdown_prefix} {normalize_inline_text(text)}"
            )

        elif text:

            self.markdown_lines.extend(
                format_text_block(text)
            )

        # 提取该段落中的图片
        image_ids = self.extract_images(paragraph)

        # 保存文字块
        self.add_chunk(text, image_ids)

    def collect_table_rows(self, table):
        """收集表格内容，并支持单元格中的嵌套表格。"""

        rows = []
        image_ids = []

        for row in table.rows:

            row_text = []

            for cell in row.cells:

                cell_text = []

                for paragraph in cell.paragraphs:

                    text = paragraph.text.strip()
                    paragraph_image_ids = self.extract_images(
                        paragraph,
                        append_markdown=False
                    )

                    image_ids.extend(paragraph_image_ids)

                    if text:
                        cell_text.append(text)

                    if paragraph_image_ids:
                        cell_text.extend(
                            f"见图 {image_id}"
                            for image_id in paragraph_image_ids
                        )

                    self.add_chunk(
                        text,
                        paragraph_image_ids
                    )

                for nested_table in cell.tables:
                    nested_rows, nested_image_ids = (
                        self.collect_table_rows(nested_table)
                    )

                    image_ids.extend(nested_image_ids)

                    nested_content = "\n\n".join(
                        cell
                        for nested_row in nested_rows
                        for cell in nested_row
                        if cell.strip()
                    )

                    if nested_content:
                        cell_text.append(nested_content)

                row_text.append(
                    "\n".join(cell_text)
                )

            rows.append(row_text)

        return rows, image_ids

    def process_table(self, table):
        """提取表格中的文字和图片。"""

        rows, table_image_ids = self.collect_table_rows(table)

        if not rows:
            return

        if len(rows[0]) == 1:
            content = "\n\n".join(
                cell
                for row in rows
                for cell in row
                if cell.strip()
            )

            self.markdown_lines.extend(
                format_text_block(content)
            )
        else:
            self.markdown_lines.append(
                format_markdown_table(rows)
            )

        for image_id in table_image_ids:
            self.markdown_lines.append(
                self.image_markdowns[image_id]
            )

    def parse(self):
        """执行完整文档解析。"""

        if not self.source_file.exists():
            raise FileNotFoundError(
                f"找不到 Word 文件: {self.source_file}"
            )

        OUTPUT_DIR.mkdir(
            parents=True,
            exist_ok=True
        )

        IMAGE_DIR.mkdir(
            parents=True,
            exist_ok=True
        )

        print(f"开始解析: {self.source_file}")

        document = Document(str(self.source_file))

        # 按照文档原始顺序处理段落和表格
        for block in get_blocks(document):

            if isinstance(block, Paragraph):
                self.process_paragraph(block)

            elif isinstance(block, Table):
                self.process_table(block)

        # 保存 Markdown
        markdown_file = OUTPUT_DIR / "manual.md"

        markdown_content = "\n\n".join(
            self.markdown_lines
        )
        markdown_content = re.sub(
            r"\n{3,}",
            "\n\n",
            markdown_content
        ).strip() + "\n"

        markdown_file.write_text(
            markdown_content,
            encoding="utf-8"
        )

        # 保存图片元数据
        image_metadata_file = (
            OUTPUT_DIR / "image_metadata.json"
        )

        image_metadata_file.write_text(
            json.dumps(
                self.images,
                ensure_ascii=False,
                indent=2
            ),
            encoding="utf-8"
        )

        # 保存文字块
        chunks_file = OUTPUT_DIR / "chunks.json"

        chunks_file.write_text(
            json.dumps(
                self.chunks,
                ensure_ascii=False,
                indent=2
            ),
            encoding="utf-8"
        )

        print("\n文档解析完成！")
        print(f"文字块数量: {len(self.chunks)}")
        print(f"图片数量: {len(self.images)}")
        print(f"Markdown: {markdown_file}")
        print(f"图片索引: {image_metadata_file}")
        print(f"文字块索引: {chunks_file}")


if __name__ == "__main__":

    parser = DocumentParser(SOURCE_FILE)

    parser.parse()
