"""Build the UO Capital PowerPoint template (templates/UO_Capital_Template.pptx).

    python app/make_template.py

The template carries the brand: theme colours and fonts, a slide master with the
header band, logo text and page numbers, and named layouts whose placeholders
mark where titles, tables, charts and text go. build_reports.py fills those
placeholders, so every generated deck stays fully editable, and new slides
added in PowerPoint (Home > New Slide) pick up the same layouts.

You can also open the template in PowerPoint (View > Slide Master), restyle it,
and save it: the reports will follow your changes.
"""
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn
from pptx.util import Inches

BASE = Path(__file__).resolve().parent           # app/ (the template is code, kept with it)
TEMPLATE = BASE / "templates" / "UO_Capital_Template.pptx"

FIRM = "UO CAPITAL"
THEME_COLORS = {  # PowerPoint theme slots
    "dk1": "1F2933", "lt1": "FFFFFF", "dk2": "0B2545", "lt2": "F2F4F7",
    "accent1": "0B2545", "accent2": "3E6C9C", "accent3": "C9A227",
    "accent4": "8DA9C4", "accent5": "13315C", "accent6": "E3C86F",
    "hlink": "3E6C9C", "folHlink": "5C6B7A",
}
FONT = "Calibri"
GREY, PALE_BLUE = "5C6B7A", "8DA9C4"

NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')


def emu(inches):
    return int(Inches(inches))


def xfrm(x, y, w, h):
    return (f'<a:xfrm><a:off x="{emu(x)}" y="{emu(y)}"/>'
            f'<a:ext cx="{emu(w)}" cy="{emu(h)}"/></a:xfrm>')


def fill(color):
    """A theme colour name (tx2, accent3...) or a hex colour."""
    if len(color) == 6 and color.isalnum() and not color.startswith(("tx", "bg", "ac")):
        return f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
    return f'<a:solidFill><a:schemeClr val="{color}"/></a:solidFill>'


def run_props(size, color, bold=False):
    return f'<a:rPr lang="en-US" sz="{size * 100}" b="{int(bold)}" dirty="0">{fill(color)}</a:rPr>'


def lvl1(size, color, bold=False, align="l"):
    return (f'<a:lvl1pPr marL="0" indent="0" algn="{align}"><a:buNone/>'
            f'<a:defRPr sz="{size * 100}" b="{int(bold)}">{fill(color)}</a:defRPr></a:lvl1pPr>')


def el(xml):
    return etree.fromstring(f'<root {NS}>{xml}</root>')[0]


# ---------- Shape XML ----------
def rect(sid, name, x, y, w, h, color):
    return el(f'''<p:sp><p:nvSpPr><p:cNvPr id="{sid}" name="{name}"/><p:cNvSpPr/><p:nvPr userDrawn="1"/></p:nvSpPr>
      <p:spPr>{xfrm(x, y, w, h)}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>{fill(color)}<a:ln><a:noFill/></a:ln></p:spPr>
      <p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="en-US"/></a:p></p:txBody></p:sp>''')


def textbox(sid, name, x, y, w, h, paragraph_xml, anchor="ctr"):
    return el(f'''<p:sp><p:nvSpPr><p:cNvPr id="{sid}" name="{name}"/><p:cNvSpPr txBox="1"/><p:nvPr userDrawn="1"/></p:nvSpPr>
      <p:spPr>{xfrm(x, y, w, h)}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>
      <p:txBody><a:bodyPr wrap="square" lIns="0" rIns="0" anchor="{anchor}"/><a:lstStyle/>{paragraph_xml}</p:txBody></p:sp>''')


def placeholder(sid, name, ph, x, y, w, h, prompt, lst="", anchor="t"):
    return el(f'''<p:sp><p:nvSpPr><p:cNvPr id="{sid}" name="{name}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>
      <p:nvPr><p:ph {ph}/></p:nvPr></p:nvSpPr><p:spPr>{xfrm(x, y, w, h)}</p:spPr>
      <p:txBody><a:bodyPr anchor="{anchor}"/><a:lstStyle>{lst}</a:lstStyle>
      <a:p><a:r><a:rPr lang="en-US" dirty="0"/><a:t>{prompt}</a:t></a:r></a:p></p:txBody></p:sp>''')


def title_ph():
    return placeholder(2, "Title", 'type="title"', 0.5, 0.15, 9.2, 0.65, "Slide title", anchor="ctr")


def footer_ph():
    return placeholder(3, "Footer Text", 'type="body" sz="quarter" idx="20"', 0.5, 7.0, 8.0, 0.3,
                       "Portfolio name  |  As of date", lvl1(9, GREY), anchor="ctr")


def chart_ph(sid, idx, x, y, w, h, prompt="Chart"):
    return placeholder(sid, f"Chart {idx}", f'type="chart" sz="half" idx="{idx}"', x, y, w, h, prompt)


def table_ph(sid, idx, x, y, w, h, prompt="Table"):
    return placeholder(sid, f"Table {idx}", f'type="tbl" sz="half" idx="{idx}"', x, y, w, h, prompt)


def body_ph(sid, idx, x, y, w, h, prompt, size, color, bold=False, anchor="t"):
    return placeholder(sid, f"Text {idx}", f'type="body" sz="quarter" idx="{idx}"', x, y, w, h,
                       prompt, lvl1(size, color, bold), anchor=anchor)


# ---------- Layouts (name -> shapes) ----------
LAYOUTS = {
    "UO Cover": lambda: [
        textbox(10, "Firm", 0.8, 1.6, 10, 0.6, f'<a:p><a:r>{run_props(20, "accent3", True)}<a:t>{FIRM}</a:t></a:r></a:p>'),
        placeholder(2, "Title", 'type="ctrTitle"', 0.8, 2.1, 11, 0.9, "Portfolio Review",
                    lvl1(40, "bg1", True), anchor="t"),
        rect(11, "Accent Bar", 0.8, 3.1, 1.2, 0.06, "accent3"),
        placeholder(3, "Subtitle", 'type="subTitle" idx="1"', 0.8, 3.3, 11, 0.6, "Portfolio name",
                    lvl1(22, "bg1")),
        body_ph(4, 10, 0.8, 4.0, 11, 0.5, "Prepared for client", 16, PALE_BLUE),
        body_ph(5, 11, 0.8, 4.5, 11, 0.5, "As of date", 16, PALE_BLUE),
    ],
    "UO Title Only": lambda: [title_ph(), footer_ph()],
    "UO Summary": lambda: [
        title_ph(), footer_ph(),
        table_ph(4, 10, 0.45, 1.3, 7.4, 5.4, "Key metrics table"),
        chart_ph(5, 11, 8.1, 1.25, 4.8, 5.6),
    ],
    "UO Two Charts": lambda: [
        title_ph(), footer_ph(),
        chart_ph(4, 10, 0.45, 1.3, 6.1, 5.5),
        chart_ph(5, 11, 6.8, 1.3, 6.1, 5.5),
    ],
    "UO Table and Two Charts": lambda: [
        title_ph(), footer_ph(),
        body_ph(4, 12, 0.55, 1.05, 12.2, 0.4, "Subtitle", 12, GREY, anchor="ctr"),
        table_ph(5, 10, 0.55, 1.5, 12.2, 1.5),
        chart_ph(6, 11, 0.45, 3.2, 6.1, 3.4),
        chart_ph(7, 13, 6.8, 3.2, 6.1, 3.4),
        body_ph(8, 14, 0.55, 6.62, 12.2, 0.3, "Footnote", 8, GREY, anchor="ctr"),
    ],
    "UO Table": lambda: [
        title_ph(), footer_ph(),
        table_ph(4, 10, 0.6, 1.25, 12.15, 5.6),
    ],
    "UO Text": lambda: [
        title_ph(), footer_ph(),
        body_ph(4, 10, 0.8, 1.5, 11.7, 5.2, "Body text", 14, GREY),
    ],
}


def set_theme(prs):
    theme_part = prs.slide_master.part.part_related_by(RT.THEME)
    root = etree.fromstring(theme_part.blob)
    root.set("name", "UO Capital")
    scheme = root.find(".//" + qn("a:clrScheme"))
    scheme.set("name", "UO Capital")
    for slot, hex_color in THEME_COLORS.items():
        node = scheme.find(qn(f"a:{slot}"))
        for child in list(node):
            node.remove(child)
        etree.SubElement(node, qn("a:srgbClr")).set("val", hex_color)
    fonts = root.find(".//" + qn("a:fontScheme"))
    fonts.set("name", "UO Capital")
    for kind in ("a:majorFont", "a:minorFont"):
        fonts.find(qn(kind)).find(qn("a:latin")).set("typeface", FONT)
    theme_part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def set_master(prs):
    master = prs.slide_master._element
    tree = master.find(qn("p:cSld")).find(qn("p:spTree"))

    for sp in list(tree.iter(qn("p:sp"))):
        ph = sp.find(".//" + qn("p:ph"))
        if ph is None:
            continue
        kind = ph.get("type")
        if kind in ("dt", "ftr", "sldNum"):
            tree.remove(sp)
        elif kind == "title":
            sp.find(qn("p:spPr")).insert(0, el(xfrm(0.5, 0.15, 9.2, 0.65)))
            old = sp.find(qn("p:spPr")).findall(qn("a:xfrm"))
            for x in old[1:]:
                sp.find(qn("p:spPr")).remove(x)
            sp.find(".//" + qn("a:bodyPr")).set("anchor", "ctr")
        elif kind == "body":
            spPr = sp.find(qn("p:spPr"))
            for x in spPr.findall(qn("a:xfrm")):
                spPr.remove(x)
            spPr.insert(0, el(xfrm(0.5, 1.3, 12.3, 5.5)))

    # Brand shapes on every slide, drawn behind the placeholders
    page_num = (f'<a:p><a:pPr algn="r"/><a:r>{run_props(9, GREY)}<a:t>Fictional data for illustration only  |  </a:t></a:r>'
                f'<a:fld id="{{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}}" type="slidenum">{run_props(9, GREY)}<a:t>‹#›</a:t></a:fld></a:p>')
    brand = [
        rect(100, "Header Band", 0, 0, 13.333, 0.95, "tx2"),
        rect(101, "Header Rule", 0, 0.95, 13.333, 0.05, "accent3"),
        textbox(102, "Firm Name", 9.8, 0.2, 3.0, 0.55,
                f'<a:p><a:pPr algn="r"/><a:r>{run_props(14, "accent3", True)}<a:t>{FIRM}</a:t></a:r></a:p>'),
        textbox(103, "Page Number", 8.3, 7.0, 4.5, 0.3, page_num),
    ]
    for i, shape in enumerate(brand):
        tree.insert(2 + i, shape)

    # Text styles: white bold titles in the band, clean unbulleted body text
    styles = master.find(qn("p:txStyles"))
    t = styles.find(qn("p:titleStyle")).find(qn("a:lvl1pPr"))
    t.set("algn", "l")
    rpr = t.find(qn("a:defRPr"))
    rpr.set("sz", "2400")
    rpr.set("b", "1")
    for child in list(rpr):
        if child.tag == qn("a:solidFill"):
            rpr.remove(child)
    rpr.insert(0, el(fill("bg1")))
    body = styles.find(qn("p:bodyStyle")).find(qn("a:lvl1pPr"))
    body.set("marL", "0")
    body.set("indent", "0")
    for child in list(body):
        if child.tag in (qn("a:buFont"), qn("a:buChar"), qn("a:buNone")):
            body.remove(child)
    body.insert(len(body.findall(qn("a:lnSpc"))) + len(body.findall(qn("a:spcBef"))), el("<a:buNone/>"))
    body.find(qn("a:defRPr")).set("sz", "1400")


def set_layouts(prs):
    layouts = list(prs.slide_layouts)
    for layout, (name, shapes) in zip(layouts, LAYOUTS.items()):
        root = layout._element
        cSld = root.find(qn("p:cSld"))
        cSld.set("name", name)
        tree = cSld.find(qn("p:spTree"))
        for child in list(tree)[2:]:  # keep nvGrpSpPr and grpSpPr
            tree.remove(child)
        for shape in shapes():
            tree.append(shape)
        if name == "UO Cover":
            root.set("showMasterSp", "0")
            bg = el(f'<p:bg><p:bgPr>{fill("tx2")}<a:effectLst/></p:bgPr></p:bg>')
            cSld.insert(0, bg)
    for layout in layouts[len(LAYOUTS):]:
        prs.slide_layouts.remove(layout)


def build():
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    set_theme(prs)
    set_master(prs)
    set_layouts(prs)
    TEMPLATE.parent.mkdir(exist_ok=True)
    prs.save(TEMPLATE)
    return TEMPLATE


if __name__ == "__main__":
    path = build()
    print(f"Saved {path.relative_to(BASE)} with layouts: {', '.join(LAYOUTS)}")
