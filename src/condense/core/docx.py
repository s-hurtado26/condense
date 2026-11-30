"""A small Word (.docx) writer: headings, paragraphs of styled runs, a quote with a bar at its left, shaded text,
pictures side by side with a caption under each. Enough for Condense's reports, with nothing to install: a .docx is
a zip of a few XML files. Word, Pages, LibreOffice and Google Docs open it.
"""
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple, Union
from xml.sax.saxutils import escape

EMU_PER_CM = 360000
PAGE_W_CM, MARGIN_CM = 21.0, 2.0          # A4
TEXT_W_CM = PAGE_W_CM - 2 * MARGIN_CM
FONT = "Calibri"

NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
      'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"')

Run = Union[str, Tuple[str, Dict]]  # text, or (text, {"bold", "italic", "color": "#rrggbb", "size": pt})


def _twips(cm: float) -> int:
    return int(round(cm * 567))


def _clean(text: str) -> str:
    """Only characters XML 1.0 allows (a stray control character would make Word refuse the file)."""
    return "".join(ch for ch in str(text) if ch in "\t\n" or ord(ch) >= 0x20 and ch not in "￾￿")


def _run(text: str, fmt: Optional[Dict] = None) -> str:
    fmt = fmt or {}
    props = []
    if fmt.get("bold"):
        props.append("<w:b/>")
    if fmt.get("italic"):
        props.append("<w:i/>")
    if fmt.get("color"):
        props.append(f'<w:color w:val="{str(fmt["color"]).lstrip("#")}"/>')
    if fmt.get("size"):
        props.append(f'<w:sz w:val="{int(round(float(fmt["size"]) * 2))}"/>')
    rpr = f"<w:rPr>{''.join(props)}</w:rPr>" if props else ""
    parts = []
    for i, line in enumerate(_clean(text).split("\n")):
        if i:
            parts.append("<w:br/>")
        for j, chunk in enumerate(line.split("\t")):
            if j:
                parts.append("<w:tab/>")
            if chunk:
                parts.append(f'<w:t xml:space="preserve">{escape(chunk)}</w:t>')
    return f"<w:r>{rpr}{''.join(parts)}</w:r>"


def _runs(runs: Sequence[Run]) -> str:
    return "".join(_run(r) if isinstance(r, str) else _run(r[0], r[1]) for r in runs)


class Document:
    def __init__(self, title: str = ""):
        self.title = title
        self.body: List[str] = []
        self.media: List[Tuple[bytes, str]] = []  # (picture, "jpeg" or "png")

    # ----- blocks -----
    def heading(self, text: str, level: int = 1) -> None:
        style = "Title" if level == 0 else f"Heading{max(1, min(3, level))}"
        self.body.append(f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr>{_run(text)}</w:p>')

    def paragraph(self, runs: Sequence[Run], after: float = 6, before: float = 0, keep_next: bool = False,
                  indent_cm: float = 0, border_left: Optional[str] = None, shade: Optional[str] = None,
                  border_bottom: Optional[str] = None) -> None:
        """runs: plain strings or (text, format). after/before: space in points."""
        ppr = []
        if keep_next:
            ppr.append("<w:keepNext/>")
        borders = []
        if border_left:
            borders.append(f'<w:left w:val="single" w:sz="18" w:space="8" w:color="{border_left.lstrip("#")}"/>')
        if border_bottom:
            borders.append(f'<w:bottom w:val="single" w:sz="4" w:space="6" w:color="{border_bottom.lstrip("#")}"/>')
        if borders:
            ppr.append(f"<w:pBdr>{''.join(borders)}</w:pBdr>")
        if shade:
            ppr.append(f'<w:shd w:val="clear" w:color="auto" w:fill="{shade.lstrip("#")}"/>')
        ppr.append(f'<w:spacing w:before="{int(before * 20)}" w:after="{int(after * 20)}"/>')
        if indent_cm:
            ppr.append(f'<w:ind w:left="{_twips(indent_cm)}" w:right="{_twips(indent_cm) if shade else 0}"/>')
        self.body.append(f"<w:p><w:pPr>{''.join(ppr)}</w:pPr>{_runs(runs)}</w:p>")

    def pictures(self, items: Sequence[Tuple[bytes, float, str]], width_cm: float = TEXT_W_CM, gap_cm: float = 0.4,
                 caption_size: float = 8.5, caption_color: str = "#6b7280") -> None:
        """JPEG pictures side by side across width_cm, each with a caption under it. items: (jpeg, height/width, caption)."""
        if not items:
            return
        n = len(items)
        cell_w = (width_cm - gap_cm * (n - 1)) / n
        cells = []
        for k, (jpeg, aspect, caption) in enumerate(items):
            drawing = self._drawing(jpeg, cell_w, cell_w * float(aspect))
            right = _twips(gap_cm) if k < n - 1 else 0
            cells.append(
                f'<w:tc><w:tcPr><w:tcW w:w="{_twips(cell_w) + right}" w:type="dxa"/>'
                f'<w:tcMar><w:left w:w="0" w:type="dxa"/><w:right w:w="{right}" w:type="dxa"/></w:tcMar></w:tcPr>'
                f'<w:p><w:pPr><w:keepNext/><w:spacing w:before="0" w:after="0"/></w:pPr>{drawing}</w:p>'
                f'<w:p><w:pPr><w:spacing w:before="40" w:after="0"/></w:pPr>'
                f'{_run(caption, {"size": caption_size, "color": caption_color})}</w:p></w:tc>')
        grid = "".join(f'<w:gridCol w:w="{_twips(cell_w) + (_twips(gap_cm) if k < n - 1 else 0)}"/>' for k in range(n))
        none = "".join(f'<w:{side} w:val="nil"/>' for side in ("top", "left", "bottom", "right", "insideH", "insideV"))
        self.body.append(
            f'<w:tbl><w:tblPr><w:tblW w:w="{_twips(width_cm)}" w:type="dxa"/><w:tblLayout w:type="fixed"/>'
            f'<w:tblBorders>{none}</w:tblBorders><w:tblCellMar><w:left w:w="0" w:type="dxa"/>'
            f'<w:right w:w="0" w:type="dxa"/></w:tblCellMar></w:tblPr><w:tblGrid>{grid}</w:tblGrid>'
            f'<w:tr><w:trPr><w:cantSplit/></w:trPr>{"".join(cells)}</w:tr></w:tbl>')
        self.paragraph([""], after=2)  # (Word needs a paragraph after a table; it also gives a little space)

    def _drawing(self, data: bytes, w_cm: float, h_cm: float) -> str:
        ext = "png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "jpeg"
        self.media.append((data, ext))
        num = len(self.media)
        cx, cy = int(w_cm * EMU_PER_CM), int(h_cm * EMU_PER_CM)
        return (f'<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/>'
                f'<wp:docPr id="{num}" name="Picture {num}"/><wp:cNvGraphicFramePr>'
                f'<a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr>'
                f'<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic>'
                f'<pic:nvPicPr><pic:cNvPr id="{num}" name="image{num}.{ext}"/><pic:cNvPicPr/></pic:nvPicPr>'
                f'<pic:blipFill><a:blip r:embed="rIdImg{num}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
                f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
                f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic>'
                f'</wp:inline></w:drawing></w:r>')

    def picture(self, data: bytes, aspect: float, width_cm: float = TEXT_W_CM, before: float = 0, after: float = 4,
                keep_next: bool = False) -> None:
        """A picture (PNG or JPEG) on a line of its own — a timeline, say. aspect: height/width."""
        kn = "<w:keepNext/>" if keep_next else ""
        self.body.append(f'<w:p><w:pPr>{kn}<w:spacing w:before="{int(before * 20)}" w:after="{int(after * 20)}" '
                         f'w:line="240" w:lineRule="auto"/></w:pPr>{self._drawing(data, width_cm, width_cm * float(aspect))}</w:p>')

    def page_break(self) -> None:
        self.body.append('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')

    # ----- the file -----
    def save(self, path: Path) -> Path:
        path = Path(path)
        tmp = path.with_name(path.name + ".tmp")
        sect = (f'<w:sectPr><w:pgSz w:w="{_twips(PAGE_W_CM)}" w:h="{_twips(29.7)}"/>'
                f'<w:pgMar w:top="{_twips(MARGIN_CM)}" w:right="{_twips(MARGIN_CM)}" w:bottom="{_twips(MARGIN_CM)}" '
                f'w:left="{_twips(MARGIN_CM)}" w:header="567" w:footer="567" w:gutter="0"/></w:sectPr>')
        document = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:document {NS}><w:body>'
                    f'{"".join(self.body)}{sect}</w:body></w:document>')
        rels = "".join(f'<Relationship Id="rIdImg{k}" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                       f'relationships/image" Target="media/image{k}.{ext}"/>' for k, (_d, ext) in enumerate(self.media, 1))
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml", CONTENT_TYPES)
            z.writestr("_rels/.rels", ROOT_RELS)
            z.writestr("word/document.xml", document)
            z.writestr("word/styles.xml", STYLES)
            z.writestr("word/_rels/document.xml.rels",
                       '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.'
                       'openxmlformats.org/package/2006/relationships"><Relationship Id="rIdStyles" Type="http://schemas.'
                       'openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>' + rels +
                       '</Relationships>')
            z.writestr("docProps/core.xml", CORE.format(title=escape(_clean(self.title)), now=now))
            z.writestr("docProps/app.xml", APP)
            for k, (data, ext) in enumerate(self.media, 1):
                z.writestr(f"word/media/image{k}.{ext}", data, compress_type=zipfile.ZIP_STORED)
        tmp.replace(path)
        return path


CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Default Extension="jpeg" ContentType="image/jpeg"/>'
    '<Default Extension="png" ContentType="image/png"/>'
    '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.'
    'wordprocessingml.document.main+xml"/>'
    '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.'
    'wordprocessingml.styles+xml"/>'
    '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
    '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.'
    'extended-properties+xml"/></Types>')

ROOT_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
    'Target="word/document.xml"/>'
    '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" '
    'Target="docProps/core.xml"/>'
    '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" '
    'Target="docProps/app.xml"/></Relationships>')

CORE = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
    'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
    'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><dc:title>{title}</dc:title><dc:creator>Condense</dc:creator>'
    '<dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created>'
    '<dcterms:modified xsi:type="dcterms:W3CDTF">{now}</dcterms:modified></cp:coreProperties>')

APP = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
       '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
       '<Application>Condense</Application></Properties>')


def _style(sid: str, name: str, size: float, bold: bool = False, color: str = "1f2328", before: float = 0,
           after: float = 6, keep_next: bool = False, outline: Optional[int] = None) -> str:
    ppr = (("<w:keepNext/>" if keep_next else "") + f'<w:spacing w:before="{int(before * 20)}" w:after="{int(after * 20)}"/>'
           + (f'<w:outlineLvl w:val="{outline}"/>' if outline is not None else ""))
    rpr = ("<w:b/>" if bold else "") + f'<w:color w:val="{color}"/><w:sz w:val="{int(size * 2)}"/>'
    return (f'<w:style w:type="paragraph" w:styleId="{sid}"><w:name w:val="{name}"/><w:basedOn w:val="Normal"/>'
            f'<w:next w:val="Normal"/><w:qFormat/><w:pPr>{ppr}</w:pPr><w:rPr>{rpr}</w:rPr></w:style>')


STYLES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
    f'<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}" w:eastAsia="{FONT}" w:cs="{FONT}"/>'
    '<w:sz w:val="22"/><w:szCs w:val="22"/><w:lang w:val="en-GB"/></w:rPr></w:rPrDefault>'
    '<w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="264" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
    '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>'
    + _style("Title", "Title", 22, bold=True, after=4)
    + _style("Heading1", "heading 1", 16, bold=True, before=18, after=6, keep_next=True, outline=0)
    + _style("Heading2", "heading 2", 13, bold=True, color="374151", before=12, after=4, keep_next=True, outline=1)
    + _style("Heading3", "heading 3", 11.5, bold=True, color="4b5563", before=10, after=4, keep_next=True, outline=2)
    + '<w:style w:type="table" w:default="1" w:styleId="TableNormal"><w:name w:val="Normal Table"/>'
      '<w:tblPr><w:tblCellMar><w:left w:w="0" w:type="dxa"/><w:right w:w="0" w:type="dxa"/></w:tblCellMar></w:tblPr>'
      '</w:style></w:styles>')
