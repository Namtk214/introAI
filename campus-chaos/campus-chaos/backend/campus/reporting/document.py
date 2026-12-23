"""File báo cáo cho người đọc: một nội dung, ba định dạng (web, Word, Markdown). Số liệu lấy từ metrics.json, lời thoại lấy từ nhật ký."""
from __future__ import annotations

import re
from html import escape
from io import BytesIO
from typing import Any, Iterable

from campus.domain.template import EventTemplate
from campus.reporting.report import CHECK_LABELS, minutes, ripples

Block = tuple[Any, ...]
VERB = {"REQUEST": "hỏi", "RESPONSE": "trả lời", "PROPOSAL": "đề nghị", "OBJECTION": "phản đối", "NOTIFICATION": "báo cho"}
STATUS = {"resolved": "Đã xử lý xong", "unresolved": "Chưa xử lý được", "open": "Còn dang dở"}
OUTCOME = {"applied": "Đã làm", "scheduled": "Đang làm", "refused": "Bị chặn", "failed": "Không làm được"}
SESSION = {"done": "Đã diễn ra", "cancelled": "Bị hủy", "running": "Đang diễn ra", "paused": "Bị ngắt", "blocked": "Không bắt đầu được", "scheduled": "Chưa diễn ra"}
LEAD = re.compile(r"^\s*(?:(?:trả lời|phản hồi|ghi nhận|re)\s+(?:msg|task|inc)-\d+\s*[:,.\-–]*|(?:request|response|notification)\s*:|(?:msg|task|inc|prop)-\d+\s*(?:\([^)]*\))?\s*[:,\-–]*|(?:chào|hi)\s+[^,.:!]{2,24}[,.:!]|nhờ\s+\w+\s+(?=cho|gửi))\s*", re.I)


def gist(content: str, limit: int = 110) -> str:
    """Rút một tin dài thành một câu ngắn khi AI không tự tóm tắt."""
    text = " ".join(content.split())
    while (cut := LEAD.sub("", text, count=1)) != text and cut:
        text = cut
    text = re.split(r"(?<=[^\d\s][.!?])\s+", text, maxsplit=1)[0].strip()
    if len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:(–-") + "…"
    return text[:1].upper() + text[1:]


def trim_address(text: str, names: Iterable[str]) -> str:
    """Bỏ phần "Hỏi HR", "Trả lời Logistics:" ở đầu câu tóm tắt vì giao diện đã ghi ai nói với ai."""
    who = "|".join(sorted(map(re.escape, names), key=len, reverse=True))
    cut = re.sub(rf"^\s*(?:hỏi|trả lời|báo(?: cho)?|nhờ|xin)\s+(?:{who})(?![\w-])\s*(?:về\s+|là\s+|rằng\s+|[:,–-]\s*)?", "", text, count=1, flags=re.I).strip()
    return cut[:1].upper() + cut[1:] if len(cut) > 8 else text


def namer(t: EventTemplate):
    names = {x.id: x.name for x in [*t.staff, *t.activities, *t.venues, *t.equipment] if len(x.id) > 3}
    names |= {d.id: d.name for d in t.departments if len(d.id) > 3}
    return lambda text: re.sub(r"(?<![\w-])[a-z][a-z0-9_]*(?![\w-])", lambda m: names.get(m[0], m[0]), str(text or ""))


def document(d: dict[str, Any], t: EventTemplate, events: Iterable[dict[str, Any]]) -> list[Block]:
    plain, r, ok = namer(t), d["result"], d["result"]["on_plan"]
    titles = {i["id"]: f"sự cố “{i['title']}”" for i in d["incidents"]}
    n = lambda text: plain(re.sub(r"\bp95\b", "mức chờ của 95% khách", re.sub(r"\binc-\d+\b", lambda m: titles.get(m[0], m[0]), str(text or ""))))  # noqa: E731
    when = lambda x: x[3:] if x.startswith("D0 ") else re.sub(r"^D−(\d+) .*", r"Trước \1 ngày", x)  # noqa: E731
    dept = {x.id: x.name for x in t.departments}
    who = lambda x: dept.get(x, x)  # noqa: E731
    talks: dict[str, list[dict[str, Any]]] = {}
    for e in events:
        if e["event_type"] == "MESSAGE_SENT":
            talks.setdefault(e.get("discussion_id") or "", []).append(e["payload"])
    d0, opening = d["prep_days"] * 86400, int(d["open"][:2]) * 3600 + int(d["open"][3:]) * 60
    clock = lambda s: "không có" if s is None else f"{(s - d0 + opening) // 3600 % 24:02d}:{(s - d0 + opening) % 3600 // 60:02d}"  # noqa: E731
    insight, s = d.get("insight"), d["success"]
    failed = [CHECK_LABELS[k].lower() for k, v in r["checks"].items() if not v]
    out: list[Block] = [("title", d["name"]), ("sub", "Báo cáo mô phỏng sự kiện, thực hiện bằng Event Labs")]

    out.append(("h1", "1. Kết luận"))
    out.append(("verdict", ok, "Kế hoạch đạt yêu cầu" if ok else "Kế hoạch cần điều chỉnh. Chưa đạt: " + ", ".join(failed)))
    if insight:
        out.append(("lead", n(insight["headline"])))
        if insight.get("story"):
            out.append(("p", n(insight["story"])))
    out.append(("table", ["Tiêu chí", "Bạn đặt ra", "Kết quả chạy thử", ""], [
        ["Đúng giờ", f"Trễ không quá {s['max_delay_min']} phút, không hủy phiên", f"Trễ nhất {minutes(r['worst_delay_s'])}, hủy {r['sessions_cancelled']} phiên", mark(r, "on_time")],
        ["Chờ vào cổng", f"95% khách chờ dưới {s['max_wait_p95_min']} phút", minutes(r["wait_p95_s"]), mark(r, "queue")],
        ["Đủ khách", f"Ít nhất {round(d['target'] * s['min_attendance_ratio'])} người", f"{r['checked_in']} người", mark(r, "attendance")],
        ["Đủ chỗ", f"Tối đa {round(s['max_unmet_ratio'] * 100)}% lượt không vào được phiên", f"{r['unmet']} lượt ({round(r['unmet_ratio'] * 100)}%)", mark(r, "demand")],
        ["Ngân sách", "Không vượt hạn mức", f"Còn {money(r['budget']['available'])}", mark(r, "budget")]]))
    layer = d["layer1"]
    out.append(("p", f"Ngoài lần chạy này, kế hoạch được thử nhanh {layer['runs']} lần với rủi ro ngẫu nhiên: **{round(layer['on_plan_rate'] * 100)}%** số lần đạt mọi tiêu chí."))

    deep = d["deep"]
    out.append(("h1", "2. Phát hiện chính"))
    out.append(("p", f"Hệ thống bỏ thử từng người, từng thiết bị, tăng dần lượng khách và thử từng cách sửa, mỗi phương án {deep['runs']} lần. Đây là những điều rút ra."))
    out.append(("steps", [(n(x["title"]), n(x["detail"])) for x in [*ripples(d), *deep["findings"]]]))

    out.append(("h1", "3. Đề xuất cải thiện trước ngày diễn ra"))
    if insight:
        out.append(("steps", [(n(x["text"]), n(x.get("why") or "")) for x in insight["recommendations"]]))
    else:
        out.append(("p", "AI chưa viết được khuyến nghị cho lần chạy này. Hãy dựa vào bảng dưới đây."))
    pp = lambda v: f"{round(v * 100)}%"  # noqa: E731
    fixed = [[f["title"], f["cost"], f"{pp(f['before'])} → {pp(f['after'])}", f"{f['lost_after'] - f['lost_before']:+,}".replace(",", "."), f["verdict"]] for f in deep["fixes"]]
    if fixed:
        out.append(("p", "**Đã thử từng cách sửa trong kế hoạch:**"))
        out.append(("table", ["Cách sửa", "Cái giá", "Tỷ lệ đạt mọi tiêu chí", "Phút khách mất (trung bình)", "Đánh giá"], fixed))
    if deep["blame"]:
        out.append(("p", "**Nếu chặn được hẳn từng loại rủi ro:**"))
        out.append(("table", ["Rủi ro", "Tỷ lệ đạt mọi tiêu chí", "Cách chặn"], [[b["label"][0].upper() + b["label"][1:], f"{pp(b['before'])} → {pp(b['after'])}", b["action"]] for b in deep["blame"]]))

    out.append(("h1", "4. Diễn biến sự cố"))
    roots = [i for i in d["incidents"] if not any(p == x["id"] for p in i["parents"] for x in d["incidents"])]
    if not roots:
        out.append(("p", "Không có sự cố nào."))
    shown: set[str] = set()
    reasons: set[str] = set()

    def tell(i: dict[str, Any], child: bool) -> None:
        if i["id"] in shown:
            return
        shown.add(i["id"])
        out.append(("h3" if child else "h2", f"{when(i['time'])} – {n(i['title'])}"))
        if i["why"] and i["why"] not in reasons:
            reasons.add(i["why"])
            out.append(("p", "**Vì sao đáng lo:** " + n(i["why"])))
        lines = [f"{who(m['sender'])} {VERB[m['kind']]} {who(m['recipient'])}: {n(m.get('summary') or gist(m['content']))}" for m in talks.get(i["discussion"] or "", [])]
        if lines:
            out.append(("p", "**Trao đổi giữa các ban:**"))
            out.append(("list", lines[:8] + ([f"và {len(lines) - 8} tin khác"] if len(lines) > 8 else [])))
        done = [x for x in d["decisions"] if i["discussion"] and x["discussion"] == i["discussion"] and x["outcome"] in ("applied", "scheduled")]
        out.append(("p", "**Đã xử lý:** " + ("; ".join(f"{who(x['actor'])} {what(x, n)}" for x in done) if done else "không có hành động nào ở bước này.")))
        out.append(("p", f"**Kết quả:** {ending(i, bool(done))}"))
        for x in d["incidents"]:
            if i["id"] in x["parents"]:
                tell(x, True)

    for i in roots:
        tell(i, False)

    out.append(("h1", "5. Hiệu quả xử lý sự cố"))
    out.append(("p", "Ba cột dùng cùng một lượng khách. Hai cột sau có cùng sự cố ban đầu, chỉ khác là có các ban xử lý hay không."))
    rows = [("Khách vào được cổng", "checked_in", str), ("95% khách chờ cổng dưới", "wait_p95_s", minutes), ("Hàng dài nhất ở cổng (người)", "max_queue", str), ("Khách chán bỏ về", "abandoned", str),
            ("Phiên trễ nhiều nhất", "worst_delay_s", minutes), ("Phiên bị hủy", "sessions_cancelled", str), ("Lượt không vào được phiên", "unmet", str), ("Tổng số phút khách bị mất", "guest_minutes_lost", lambda v: f"{v:,}".replace(",", "."))]
    out.append(("table", ["", "Không có sự cố", "Có sự cố, không ai xử lý", "Có sự cố, các ban xử lý"], [[a, f(d["quiet"][k]), f(d["no_reaction"][k]), f"**{f(r[k])}**"] for a, k, f in rows]))

    out.append(("h1", "6. Lịch chạy thực tế"))
    out.append(("table", ["Hoạt động", "Dự kiến", "Bắt đầu thật", "Trễ", "Lượt tham gia", "Tình trạng"], [
        [a["name"], clock(a["planned_start"]), clock(a["actual_start"]), minutes(a["delay_s"]) if a["delay_s"] else "không", a["attended"], SESSION.get(a["status"], a["status"])] for a in r["activities"]]))

    out.append(("h1", "7. Rủi ro khác nên chuẩn bị"))
    if deep["fragile"]:
        out.append(("p", "**Bỏ thử từng thứ một, đây là những thứ gây hại nhất:**"))
        out.append(("table", ["Nếu không có", "Phiên bị ảnh hưởng", "Khách mất thêm", "Khi có dự phòng"], [[f["name"], affected(f), f"{f['extra']} phút", f"{f['extra_fixed']} phút" if "extra_fixed" in f else "chưa thử"] for f in deep["fragile"]]))
    out.append(("p", "**Lượng khách tăng thì sao:**"))
    out.append(("table", ["Lượng khách", "Khách vào cổng", "Tỷ lệ đạt mọi tiêu chí", "Chờ cổng"], [["như dự kiến" if x["times"] == 1 else f"gấp {x['times']:g} lần".replace(".", ","), x["guests"], pp(x["rate"]), f"{x['wait_min']} phút".replace(".", ",")] for x in deep["stress"]]))
    out.append(("p", "**Chuyện hay gặp nhất khi thử với rủi ro ngẫu nhiên:**"))
    out.append(("table", ["Có thể xảy ra", "Ở đâu", f"Gặp trong {layer['runs']} lần thử"], [[x["label"], x["target_name"], f"{round(x['frequency'] * 100)}%"] for x in layer["risks"][:8]]))
    if d["unmodelled"]:
        out.append(("p", "**AI còn lưu ý những điều hệ thống chưa mô phỏng được:**"))
        out.append(("list", [f"**{n(u['title'])}.** {n(u['reason'])}" for u in d["unmodelled"]]))
    if insight:
        out.append(("p", "**Nhận xét thêm của AI:**"))
        out.append(("list", [n(x["text"]) for x in insight["insights"]]))

    out.append(("h1", "8. Phụ lục: mọi quyết định"))
    out.append(("table", ["Lúc", "Ban", "Đề xuất", "Kết quả"], [[when(x["time"]), who(x["actor"]), what(x, n), OUTCOME[x["outcome"]] + (f": {n(x['note'])}" if x["outcome"] in ("refused", "failed") and x["note"] else "")] for x in d["decisions"]] or [["", "", "Không có đề xuất", ""]]))
    a = d["agents"]
    out.append(("note", f"Kết quả phụ thuộc vào những gì đã nhập, dùng để tìm điểm yếu của kế hoạch, không phải dự báo. {d['source_note']} "
                        f"Các lời thoại do AI ({d['model']}) tạo ra, gồm {a['messages']} tin trong {a['calls']} lượt gọi. Con số ở các bảng do chương trình tính, không phải AI viết. Mã lần chạy: {d['run_id']}, mã ngẫu nhiên {d['seed']}."))
    return out


def ending(i: dict[str, Any], acted: bool) -> str:
    if i["status"] != "resolved":
        return STATUS[i["status"]] + "."
    took = f"{round(i['minutes_open'])} phút"
    return f"Đã xử lý xong sau {took}." if acted or i.get("later_actions") else f"Tự kết thúc sau {took}, không cần can thiệp."


def affected(f: dict[str, Any]) -> str:
    return "; ".join([*f["hurt"], *(f"{x} (mất khách)" for x in f.get("missed", []))]) or "nhiều phiên trễ nhẹ"


def mark(r: dict[str, Any], key: str) -> str:
    return "Đạt" if r["checks"][key] else "Không đạt"


def money(v: float) -> str:
    return f"{round(v):,} đ".replace(",", ".")


def what(x: dict[str, Any], n: Any) -> str:
    p = x["params"]
    names = [money(v) if k.endswith("_vnd") else f"{v} phần" if k == "quantity" else n(v) for k, v in p.items() if not isinstance(v, bool) and v is not None]
    label = x["label"][:1].lower() + x["label"][1:]
    return label + (f" ({', '.join(names)})" if names else "") + (f", tốn {money(x['cost'])}" if x["cost"] else "")


# ---- Markdown -----------------------------------------------------------------------------------
def to_markdown(blocks: list[Block]) -> str:
    clean = lambda v: " ".join(str(v).split()).replace("<", "&lt;")  # noqa: E731
    cell = lambda v: clean(v).replace("|", "/")  # noqa: E731
    out = []
    for kind, *b in blocks:
        if kind == "table":
            out.append("\n".join(["| " + " | ".join(map(cell, row)) + " |" for row in [b[0], ["---"] * len(b[0]), *b[1]]]))
        elif kind == "list":
            out.append("\n".join(f"- {clean(x)}" for x in b[0]))
        elif kind == "steps":
            out.append("\n".join(f"{i}. **{clean(a)}**" + (f" {clean(w)}" if w else "") for i, (a, w) in enumerate(b[0], 1)))
        elif kind == "verdict":
            out.append(f"**{clean(b[1])}**")
        else:
            out.append({"title": "# ", "h1": "## ", "h2": "### ", "h3": "#### "}.get(kind, "") + clean(b[0]))
    return "\n\n".join(out) + "\n"


# ---- HTML ---------------------------------------------------------------------------------------
CSS = """@page{size:A4;margin:16mm}*{box-sizing:border-box}body{font:15px/1.65 'Be Vietnam Pro','Segoe UI',system-ui,sans-serif;color:#16131f;margin:0;background:#eef0f8}main{max-width:880px;margin:32px auto;background:#fff;padding:0 56px 56px;border-radius:20px;overflow:hidden}
header{background:#1f4bff;color:#fff;margin:0 -56px 36px;padding:44px 56px}h1{font-size:34px;line-height:1.15;margin:0;letter-spacing:-.02em}header p{margin:8px 0 0}h2{font-size:23px;margin:44px 0 12px;padding-top:20px;border-top:3px solid #16131f;break-after:avoid}h3{font-size:17px;margin:28px 0 6px;break-after:avoid}h4{font-size:15px;margin:18px 0 4px 20px;break-after:avoid}
p{margin:8px 0}.lead{font-size:19px;font-weight:600;line-height:1.45}.verdict{display:inline-block;padding:8px 18px;border-radius:99px;font-weight:700;background:#c9f5e4;color:#04553b}.verdict.no{background:#ffdcd6;color:#8f1c0c}.note{margin-top:32px;font-size:13px;color:#5b5870}table{border-collapse:collapse;width:100%;margin:14px 0;font-size:14px}th{text-align:left;background:#eef1ff}th,td{padding:9px 10px;border-bottom:1px solid #dfe1ee;vertical-align:top}tr{break-inside:avoid}
ol{padding:0;list-style:none;counter-reset:s}ol li{counter-increment:s;position:relative;padding:14px 16px 14px 60px;background:#fff6cf;border-radius:14px;margin:10px 0;break-inside:avoid}ol li:before{content:counter(s);position:absolute;left:16px;top:14px;width:30px;height:30px;border-radius:50%;background:#16131f;color:#fff;display:grid;place-items:center;font-weight:700}ol b{display:block}
.yes{color:#04724f;font-weight:700}.bad{color:#b3260f;font-weight:700}@media print{body{background:#fff}main{margin:0;padding:0;max-width:none;border-radius:0}header{margin:0 0 24px;padding:28px;border-radius:14px}*{print-color-adjust:exact;-webkit-print-color-adjust:exact}}@media(max-width:640px){main{margin:0;border-radius:0;padding:0 18px 32px}header{margin:0 -18px 24px;padding:28px 18px}table{display:block;overflow-x:auto}}"""


def to_page(blocks: list[Block], autoprint: bool = False) -> str:
    text = lambda v: re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escape(" ".join(str(v).split())))  # noqa: E731
    cell = lambda v: f'<td class="{"yes" if v == "Đạt" else "bad"}">{v}</td>' if v in ("Đạt", "Không đạt") else f"<td>{text(v)}</td>"  # noqa: E731
    out, title = [], ""
    for kind, *b in blocks:
        if kind == "title":
            title = str(b[0])
            out.append(f"<header><h1>{text(b[0])}</h1>")
        elif kind == "sub":
            out.append(f"<p>{text(b[0])}</p></header>")
        elif kind == "verdict":
            out.append(f'<p class="verdict{"" if b[0] else " no"}">{text(b[1])}</p>')
        elif kind == "table":
            out.append("<table><thead><tr>" + "".join(f"<th>{text(h)}</th>" for h in b[0]) + "</tr></thead><tbody>" + "".join("<tr>" + "".join(map(cell, row)) + "</tr>" for row in b[1]) + "</tbody></table>")
        elif kind == "list":
            out.append("<ul>" + "".join(f"<li>{text(x)}</li>" for x in b[0]) + "</ul>")
        elif kind == "steps":
            out.append("<ol>" + "".join(f"<li><b>{text(a)}</b>{text(w)}</li>" for a, w in b[0]) + "</ol>")
        elif kind in ("h1", "h2", "h3"):
            tag = {"h1": "h2", "h2": "h3", "h3": "h4"}[kind]
            out.append(f"<{tag}>{text(b[0])}</{tag}>")
        else:
            out.append(f'<p class="{kind}">{text(b[0])}</p>' if kind != "p" else f"<p>{text(b[0])}</p>")
    script = "<script>addEventListener('load',()=>setTimeout(()=>print(),300))</script>" if autoprint else ""
    return f'<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{escape(title)}</title><style>{CSS}</style><body><main>{"".join(out)}</main>{script}</body></html>'


# ---- Word ---------------------------------------------------------------------------------------
def to_docx(blocks: list[Block]) -> bytes:
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    doc = Document()
    for side in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(doc.sections[0], side, Cm(2))
    for name, size, color in (("Normal", 11, None), ("Title", 26, "1F4BFF"), ("Heading 1", 17, "1F4BFF"), ("Heading 2", 13, "16131F"), ("Heading 3", 11.5, "16131F")):
        style = doc.styles[name]
        style.font.name, style.font.size = "Arial", Pt(size)
        fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
        for key in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
            fonts.set(qn(key), "Arial")
        for key in ("w:asciiTheme", "w:hAnsiTheme", "w:cstheme", "w:eastAsiaTheme"):
            fonts.attrib.pop(qn(key), None)
        if color:
            style.font.color.rgb = RGBColor.from_string(color)

    def fill(p: Any, value: Any, bold: bool = False) -> Any:
        for i, part in enumerate(re.split(r"\*\*(.+?)\*\*", " ".join(str(value).split()))):
            if part:
                p.add_run(part).bold = bold or i % 2 == 1 or None
        return p

    for kind, *b in blocks:
        if kind == "title":
            fill(doc.add_paragraph(style="Title"), b[0])
        elif kind in ("h1", "h2", "h3"):
            fill(doc.add_paragraph(style=f"Heading {kind[1]}"), b[0])
        elif kind == "verdict":
            run = doc.add_paragraph().add_run(b[1])
            run.bold, run.font.size, run.font.color.rgb = True, Pt(14), RGBColor.from_string("04724F" if b[0] else "B3260F")
        elif kind == "list":
            for x in b[0]:
                fill(doc.add_paragraph(style="List Bullet"), x)
        elif kind == "steps":
            for i, (a, w) in enumerate(b[0], 1):
                p = fill(doc.add_paragraph(), f"{i}. {a}", True)
                p.paragraph_format.keep_with_next = bool(w)
                if w:
                    fill(doc.add_paragraph(), w).paragraph_format.left_indent = Cm(0.6)
        elif kind == "table":
            table = doc.add_table(rows=0, cols=len(b[0]))
            table.style = "Table Grid"
            for y, row in enumerate([b[0], *b[1]]):
                cells = table.add_row().cells
                for c, value in zip(cells, row):
                    fill(c.paragraphs[0], value, y == 0)
                    for run in c.paragraphs[0].runs:
                        run.font.size = Pt(9.5)
                    if y == 0:
                        shade = OxmlElement("w:shd")
                        for k, v in (("w:val", "clear"), ("w:color", "auto"), ("w:fill", "E3E9FF")):
                            shade.set(qn(k), v)
                        c._tc.get_or_add_tcPr().append(shade)
            head = OxmlElement("w:tblHeader")
            table.rows[0]._tr.get_or_add_trPr().append(head)
            doc.add_paragraph()
        else:
            p = fill(doc.add_paragraph(), b[0], kind == "lead")
            if kind == "note":
                for run in p.runs:
                    run.font.size = Pt(9)
    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()
