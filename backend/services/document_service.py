"""
Printed documents (PDF) on the clinic letterhead.

Every document has the logo and the clinic's name and address at the top
and a footer at the bottom. Labels are in English and Arabic; the texts
typed by the doctor are printed as they were written, in either language.

The functions take plain dictionaries, so they can be tested without a
database:  prescription_pdf(info, data, filename), medical_report_pdf,
sick_leave_pdf, referral_pdf, receipt_pdf, invoice_pdf.
"""

from datetime import date, datetime, timedelta
from xml.sax.saxutils import escape

import arabic_reshaper
from bidi.algorithm import get_display
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.fonts import addMapping
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from backend.utils.paths import resource_path

GREEN = colors.HexColor("#2E9D3A")
LIGHT_GREEN = colors.HexColor("#EAF5E4")
GREY = colors.HexColor("#6B7280")

FONT = "Amiri"
FONT_BOLD = "Amiri-Bold"

PAGE_W, PAGE_H = A4
MARGIN_X = 1.8 * cm
CONTENT_W = PAGE_W - 2 * MARGIN_X

_fonts_ready = False
_reshaper = arabic_reshaper.ArabicReshaper()


# ======================================================
# FONTS AND ARABIC TEXT
# ======================================================

def _register_fonts():

    global _fonts_ready

    if _fonts_ready:
        return

    folder = resource_path("frontend/resources/fonts")

    pdfmetrics.registerFont(TTFont(FONT, str(folder / "Amiri-Regular.ttf")))
    pdfmetrics.registerFont(
        TTFont(FONT_BOLD, str(folder / "Amiri-Bold.ttf"))
    )

    for bold, name in ((0, FONT), (1, FONT_BOLD)):
        for italic in (0, 1):
            addMapping(FONT, bold, italic, name)

    _fonts_ready = True


def has_arabic(text):

    return any(
        "\u0600" <= ch <= "\u06FF"
        or "\u0750" <= ch <= "\u077F"
        or "\uFB50" <= ch <= "\uFEFF"
        for ch in str(text or "")
    )


def shape(text):

    """Arabic letters joined and in visual order, ready to draw."""

    text = str(text or "")

    if not has_arabic(text):
        return text

    return get_display(_reshaper.reshape(text))


def bi(english, arabic):

    """
    A label in both languages:  Patient  /  المريض
    (not shaped yet: whatever draws it calls shape() once)
    """

    return f"{english}  /  {arabic}"


def _style(size=10, bold=False, align=TA_LEFT, color=colors.black,
           leading=None):

    _register_fonts()

    return ParagraphStyle(
        "s",
        fontName=FONT_BOLD if bold else FONT,
        fontSize=size,
        leading=leading or size * 1.35,
        alignment=align,
        textColor=color,
    )


def text_block(text, width, size=10, bold=False, color=colors.black):

    """
    The paragraphs for free text of any language.

    Lines are wrapped here, before the Arabic is shaped, so a wrapped
    Arabic text keeps its reading order (the PDF library alone would
    reverse the lines).
    """

    _register_fonts()

    font = FONT_BOLD if bold else FONT

    blocks = []

    for raw in str(text or "").splitlines() or [""]:

        words = raw.split()
        current = ""
        lines = []

        for word in words:

            trial = (current + " " + word).strip()

            if (
                pdfmetrics.stringWidth(shape(trial), font, size) <= width
                or not current
            ):
                current = trial
            else:
                lines.append(current)
                current = word

        lines.append(current)

        for line in lines:

            align = TA_RIGHT if has_arabic(line) else TA_LEFT

            blocks.append(
                Paragraph(
                    escape(shape(line)) or "&nbsp;",
                    _style(size, bold, align, color)
                )
            )

    return blocks


# ======================================================
# PAGE FRAME: LETTERHEAD AND FOOTER
# ======================================================

def _draw_page(canvas, doc, info):

    canvas.saveState()

    top = PAGE_H - 1.2 * cm

    # ---- logo (left) ----
    logo = resource_path("frontend/resources/logo.png")

    logo_h = 2.3 * cm
    logo_w = logo_h * 800 / 446

    try:
        canvas.drawImage(
            str(logo), MARGIN_X, top - logo_h, width=logo_w, height=logo_h,
            mask="auto"
        )
    except Exception:
        pass

    # ---- names and address (centre of the rest of the line) ----
    centre = MARGIN_X + logo_w + (PAGE_W - MARGIN_X - MARGIN_X - logo_w) / 2

    y = top - 0.55 * cm

    canvas.setFillColor(GREEN)
    canvas.setFont(FONT_BOLD, 18)
    canvas.drawCentredString(centre, y, shape(info.get("name_ar", "")))

    y -= 0.62 * cm
    canvas.setFont(FONT_BOLD, 12.5)
    canvas.drawCentredString(centre, y, info.get("name_en", ""))

    canvas.setFillColor(GREY)
    canvas.setFont(FONT, 10)

    y -= 0.55 * cm
    canvas.drawCentredString(centre, y, shape(info.get("address_ar", "")))

    y -= 0.42 * cm
    canvas.drawCentredString(centre, y, info.get("address_en", ""))

    if info.get("phone"):
        y -= 0.42 * cm
        canvas.drawCentredString(centre, y, info["phone"])

    # ---- line under the header ----
    canvas.setStrokeColor(GREEN)
    canvas.setLineWidth(1.4)
    line_y = PAGE_H - 4.0 * cm
    canvas.line(MARGIN_X, line_y, PAGE_W - MARGIN_X, line_y)

    # ---- footer ----
    canvas.setStrokeColor(colors.HexColor("#D1D5DB"))
    canvas.setLineWidth(0.6)
    canvas.line(MARGIN_X, 1.7 * cm, PAGE_W - MARGIN_X, 1.7 * cm)

    canvas.setFillColor(GREY)
    canvas.setFont(FONT, 8.5)

    if info.get("footer"):
        canvas.drawCentredString(
            PAGE_W / 2, 1.25 * cm, shape(info["footer"])
        )

    canvas.drawString(
        MARGIN_X, 0.8 * cm, f"Printed {datetime.now():%d/%m/%Y %H:%M}"
    )
    canvas.drawRightString(
        PAGE_W - MARGIN_X, 0.8 * cm, f"Page {canvas.getPageNumber()}"
    )

    canvas.restoreState()


def _build(filename, title, info, story):

    _register_fonts()

    document = BaseDocTemplate(
        str(filename),
        pagesize=A4,
        title=title,
        author=info.get("name_en", ""),
        leftMargin=MARGIN_X,
        rightMargin=MARGIN_X,
        topMargin=4.4 * cm,
        bottomMargin=2.2 * cm,
    )

    frame = Frame(
        MARGIN_X, 2.2 * cm, CONTENT_W, PAGE_H - 4.4 * cm - 2.2 * cm,
        leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0,
    )

    document.addPageTemplates([
        PageTemplate(
            id="letterhead",
            frames=[frame],
            onPage=lambda canvas, doc: _draw_page(canvas, doc, info),
        )
    ])

    document.build(story)


# ======================================================
# BUILDING BLOCKS
# ======================================================

def _title(english, arabic):

    return Paragraph(
        escape(shape(f"{english}   |   {arabic}")),
        _style(16, True, TA_CENTER, GREEN),
    )


def _cell(value, width, size=10, bold=False):

    return text_block(value, width - 10, size, bold)


def _grid(rows, widths, header=True, size=10):

    data = []

    for row_number, row in enumerate(rows):

        data.append([
            _cell(
                cell if cell not in (None, "") else "-",
                widths[column],
                size,
                bold=(header and row_number == 0)
            ) if isinstance(cell, (str, int, float)) or cell is None
            else cell
            for column, cell in enumerate(row)
        ])

    table = Table(data, colWidths=widths, repeatRows=1 if header else 0)

    commands = [
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#C9CED6")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]

    if header:
        commands.append(("BACKGROUND", (0, 0), (-1, 0), LIGHT_GREEN))

    table.setStyle(TableStyle(commands))

    return table


def _patient_box(data):

    patient = data["patient"]
    doctor = data.get("doctor") or {}

    half = CONTENT_W / 2

    rows = [
        [
            _pair("Patient", "المريض", patient.get("name"), half),
            _pair("Date", "التاريخ", data.get("date"), half),
        ],
        [
            _pair("Age / Gender", "السن / النوع",
                  " / ".join(
                      x for x in (patient.get("age"), patient.get("gender"))
                      if x
                  ), half),
            _pair("Doctor", "الطبيب", doctor.get("name"), half),
        ],
        [
            _pair("File No.", "رقم الملف", patient.get("code"), half),
            _pair("Specialty", "التخصص", doctor.get("specialty"), half),
        ],
    ]

    table = Table(rows, colWidths=[half, half])

    table.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.8, GREEN),
        ("INNERGRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#D1D5DB")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))

    return table


def _pair(english, arabic, value, width):

    label = Paragraph(
        escape(shape(bi(english, arabic))), _style(8, False, TA_LEFT, GREY, 10)
    )

    return [label] + text_block(value or "-", width - 12, 11, True)


def _section(english, arabic):

    return Paragraph(
        escape(shape(bi(english, arabic))),
        _style(11, True, TA_LEFT, GREEN, 15),
    )


def _text_section(english, arabic, value):

    """A heading and a text, left out when the text is empty."""

    if not str(value or "").strip():
        return []

    return [
        Spacer(1, 7),
        _section(english, arabic),
        Spacer(1, 2),
        *text_block(value, CONTENT_W, 10.5),
    ]


def _signature(label_en="Doctor's signature", label_ar="توقيع الطبيب"):

    line = Table(
        [[Paragraph(escape(shape(bi(label_en, label_ar))),
                    _style(9, False, TA_CENTER, GREY))]],
        colWidths=[6.5 * cm],
        hAlign="RIGHT",
    )

    line.setStyle(TableStyle([
        ("LINEABOVE", (0, 0), (-1, 0), 0.7, colors.black),
    ]))

    return [Spacer(1, 40), line]


def _eye_table(visit):

    """Vision, pressure and refraction for both eyes."""

    keys = ("va_od", "va_os", "bcva_od", "bcva_os", "iop_od", "iop_os",
            "ref_od", "ref_os")

    if not any(visit.get(k) for k in keys):
        return []

    widths = [5.2 * cm, 6.0 * cm, 6.2 * cm]

    rows = [
        ["\u00a0", bi("Right eye (OD)", "العين اليمنى"),
         bi("Left eye (OS)", "العين اليسرى")],
        [bi("Vision", "حدة الإبصار"),
         visit.get("va_od"), visit.get("va_os")],
        [bi("Best corrected", "بعد التصحيح"),
         visit.get("bcva_od"), visit.get("bcva_os")],
        [bi("Eye pressure (mmHg)", "ضغط العين"),
         visit.get("iop_od"), visit.get("iop_os")],
        [bi("Refraction", "قياس النظر"),
         visit.get("ref_od"), visit.get("ref_os")],
    ]

    return [
        Spacer(1, 7),
        _section("Eye examination", "فحص العين"),
        Spacer(1, 3),
        _grid(rows, widths, header=True, size=10),
    ]


def _date(value):

    return f"{value:%d/%m/%Y}" if value else ""


# ======================================================
# THE DOCUMENTS
# ======================================================

def prescription_pdf(info, data, filename):

    """data: patient, doctor, date, visit{diagnosis, follow_up_date}, items"""

    visit = data.get("visit", {})

    story = [
        _title("Prescription", "وصفة طبية"),
        Spacer(1, 10),
        _patient_box(data),
    ]

    story += _text_section("Diagnosis", "التشخيص", visit.get("diagnosis"))

    story += [Spacer(1, 12),
              Paragraph("Rx", _style(24, True, TA_LEFT, GREEN, 28))]

    items = data.get("items") or []

    widths = [0.9 * cm, 5.2 * cm, 2.8 * cm, 3.0 * cm, 2.6 * cm, 2.9 * cm]

    rows = [[
        "#", bi("Medicine", "الدواء"), bi("Dose", "الجرعة"),
        bi("How often", "عدد المرات"), bi("Duration", "المدة"),
        bi("Notes", "ملاحظات"),
    ]]

    for number, item in enumerate(items, 1):
        rows.append([
            str(number), item.get("medication"), item.get("dose"),
            item.get("frequency"), item.get("duration"), item.get("notes"),
        ])

    if items:
        story.append(_grid(rows, widths, size=10))
    else:
        story += text_block("-", CONTENT_W)

    if visit.get("follow_up_date"):
        story += [
            Spacer(1, 12),
            Paragraph(
                escape(shape(
                    bi("Next visit", "موعد المتابعة")
                    + f":   {_date(visit['follow_up_date'])}"
                )),
                _style(11, True, TA_LEFT, colors.black),
            ),
        ]

    story += _signature()

    _build(filename, "Prescription", info, story)


def medical_report_pdf(info, data, filename):

    visit = data.get("visit", {})

    story = [
        _title("Medical Report", "تقرير طبي"),
        Spacer(1, 10),
        _patient_box(data),
    ]

    story += _text_section(
        "Complaint", "الشكوى", visit.get("complaint"))
    story += _text_section(
        "History", "التاريخ المرضي", visit.get("history"))
    story += _eye_table(visit)
    story += _text_section(
        "Examination findings", "نتائج الفحص", visit.get("examination"))
    story += _text_section("Diagnosis", "التشخيص", visit.get("diagnosis"))
    story += _text_section(
        "Treatment", "العلاج", visit.get("treatment"))

    items = data.get("items") or []

    if items:
        story += _text_section(
            "Medication", "الأدوية",
            "\n".join(
                " - ".join(x for x in (
                    i.get("medication"), i.get("dose"),
                    i.get("frequency"), i.get("duration")) if x)
                for i in items
            ),
        )

    story += _text_section("Notes", "ملاحظات", visit.get("notes"))

    if visit.get("follow_up_date"):
        story += _text_section(
            "Follow-up", "المتابعة", _date(visit["follow_up_date"]))

    story += _signature()

    _build(filename, "Medical report", info, story)


def sick_leave_pdf(info, data, filename, extra):

    """
    extra: from_date (date), days (int), include_diagnosis (bool),
           notes (text)
    """

    patient = data["patient"]
    visit = data.get("visit", {})

    days = int(extra["days"])
    start = extra["from_date"]
    end = start + timedelta(days=days - 1)

    female = (patient.get("gender") or "").lower() == "female"

    english = (
        f"This is to certify that {'Ms.' if female else 'Mr.'} "
        f"{patient.get('name')} was examined at our center on "
        f"{data.get('date')} and needs sick leave of {days} "
        f"day{'s' if days != 1 else ''}, from {_date(start)} to "
        f"{_date(end)}."
    )

    arabic = (
        f"نفيد بأن {'السيدة' if female else 'السيد'} / {patient.get('name')} "
        f"قد {'فُحصت' if female else 'فُحص'} بالمركز بتاريخ "
        f"{data.get('date')} و{'تحتاج' if female else 'يحتاج'} إلى راحة "
        f"لمدة {days} {'يوم' if days == 1 else 'أيام'} "
        f"اعتبارًا من {_date(start)} حتى {_date(end)}."
    )

    story = [
        _title("Sick Leave Certificate", "شهادة إجازة مرضية"),
        Spacer(1, 10),
        _patient_box(data),
        Spacer(1, 16),
        *text_block(english, CONTENT_W, 12),
        Spacer(1, 10),
        *text_block(arabic, CONTENT_W, 13),
    ]

    if extra.get("include_diagnosis"):
        story += _text_section(
            "Diagnosis", "التشخيص", visit.get("diagnosis"))

    story += _text_section("Notes", "ملاحظات", extra.get("notes"))

    story += _signature()

    _build(filename, "Sick leave certificate", info, story)


def referral_pdf(info, data, filename, extra):

    """extra: to (name / hospital), specialty, reason, notes"""

    visit = data.get("visit", {})

    story = [
        _title("Referral Letter", "خطاب تحويل"),
        Spacer(1, 10),
        _patient_box(data),
        Spacer(1, 8),
        _section("To", "إلى"),
        Spacer(1, 2),
        *text_block(
            " - ".join(x for x in (extra.get("to"), extra.get("specialty"))
                       if x) or "-",
            CONTENT_W, 11.5, True),
    ]

    story += _text_section(
        "Reason for referral", "سبب التحويل", extra.get("reason"))
    story += _text_section("Complaint", "الشكوى", visit.get("complaint"))
    story += _eye_table(visit)
    story += _text_section("Diagnosis", "التشخيص", visit.get("diagnosis"))
    story += _text_section(
        "Treatment given", "العلاج المقدم", visit.get("treatment"))
    story += _text_section("Notes", "ملاحظات", extra.get("notes"))

    story += _signature()

    _build(filename, "Referral letter", info, story)


def receipt_pdf(info, data, filename):

    """
    data: number, date, patient{name, code}, invoice_number, amount,
          method, received_by, paid_before, total, balance
    """

    half = CONTENT_W / 2

    rows = [
        [bi("Receipt No.", "إيصال رقم"), data.get("number")],
        [bi("Date", "التاريخ"), data.get("date")],
        [bi("Received from", "استلمنا من"),
         data["patient"].get("name")],
        [bi("Invoice", "الفاتورة"), data.get("invoice_number")],
        [bi("Payment method", "طريقة الدفع"), data.get("method")],
        [bi("Amount received", "المبلغ المستلم"),
         f"{data.get('amount', 0):,.2f} EGP"],
        [bi("Invoice total", "إجمالي الفاتورة"),
         f"{data.get('total', 0):,.2f} EGP"],
        [bi("Paid so far", "إجمالي المدفوع"),
         f"{data.get('paid_total', 0):,.2f} EGP"],
        [bi("Remaining", "المتبقي"),
         f"{data.get('balance', 0):,.2f} EGP"],
        [bi("Received by", "المستلم"), data.get("received_by")],
    ]

    story = [
        _title("Payment Receipt", "إيصال دفع"),
        Spacer(1, 14),
        _grid(rows, [half, half], header=False, size=11),
    ]

    story += _signature("Cashier", "أمين الصندوق")

    _build(filename, "Payment receipt", info, story)


def invoice_pdf(info, data, filename):

    """
    data: number, date, status, patient{name, code}, items[{description,
          quantity, unit_price, total_price}], total, paid, balance,
          payments[{date, method, amount}]
    """

    half = CONTENT_W / 2

    head = Table(
        [[
            _pair("Invoice", "فاتورة", data.get("number"), half),
            _pair("Date", "التاريخ", data.get("date"), half),
        ], [
            _pair("Patient", "المريض", data["patient"].get("name"), half),
            _pair("Status", "الحالة", data.get("status"), half),
        ]],
        colWidths=[half, half],
    )

    head.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.8, GREEN),
        ("INNERGRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#D1D5DB")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))

    widths = [8.4 * cm, 1.9 * cm, 3.4 * cm, 3.7 * cm]

    rows = [[
        bi("Description", "البيان"), bi("Qty", "الكمية"),
        bi("Unit price", "سعر الوحدة"), bi("Total", "الإجمالي"),
    ]]

    for item in data.get("items", []):
        rows.append([
            item.get("description"), str(item.get("quantity")),
            f"{item.get('unit_price', 0):,.2f}",
            f"{item.get('total_price', 0):,.2f}",
        ])

    table = _grid(rows, widths)

    table.setStyle(TableStyle([("ALIGN", (1, 1), (-1, -1), "RIGHT")]))

    totals = [
        [bi("Total", "الإجمالي"), f"{data.get('total', 0):,.2f} EGP"],
        [bi("Paid", "المدفوع"), f"{data.get('paid', 0):,.2f} EGP"],
        [bi("Remaining", "المتبقي"), f"{data.get('balance', 0):,.2f} EGP"],
    ]

    totals_table = _grid(totals, [6.5 * cm, 4.0 * cm], header=False, size=11)
    totals_table.hAlign = "RIGHT"

    story = [
        _title("Invoice", "فاتورة"),
        Spacer(1, 10),
        head,
        Spacer(1, 12),
        table,
        Spacer(1, 12),
        totals_table,
    ]

    payments = data.get("payments") or []

    if payments:

        pay_rows = [[
            bi("Date", "التاريخ"), bi("Method", "الطريقة"),
            bi("Amount", "المبلغ"),
        ]]

        for payment in payments:
            pay_rows.append([
                payment.get("date"), payment.get("method"),
                f"{payment.get('amount', 0):,.2f}",
            ])

        story += [
            Spacer(1, 12),
            _section("Payments", "المدفوعات"),
            Spacer(1, 3),
            _grid(pay_rows, [5.5 * cm, 5.5 * cm, 4 * cm]),
        ]

    _build(filename, f"Invoice {data.get('number')}", info, story)


def cash_closing_pdf(info, data, filename):

    """
    data: date, received, refunded, net, by_method{}, by_user{},
          payments[{time, receipt, invoice, method, amount, by, note}]
    """

    third = CONTENT_W / 3

    summary = _grid(
        [
            [bi("Received", "المقبوض"), bi("Refunded", "المرتد"),
             bi("Net total", "الصافي")],
            [f"{data['received']:,.2f} EGP", f"{data['refunded']:,.2f} EGP",
             f"{data['net']:,.2f} EGP"],
        ],
        [third, third, third], size=11,
    )

    story = [
        _title("Daily Cash Closing", "إقفال الخزينة اليومي"),
        Spacer(1, 6),
        Paragraph(
            escape(shape(bi("Date", "التاريخ") + f":   {data['date']}")),
            _style(11, True, TA_CENTER),
        ),
        Spacer(1, 10),
        summary,
    ]

    def totals(title_en, title_ar, values):

        rows = [[bi(title_en, title_ar), bi("Net amount", "الصافي")]]

        for name, amount in values.items():
            rows.append([name, f"{amount:,.2f}"])

        if not values:
            rows.append(["-", "-"])

        return [
            Spacer(1, 12),
            _section(title_en, title_ar),
            Spacer(1, 3),
            _grid(rows, [CONTENT_W * 0.6, CONTENT_W * 0.4]),
        ]

    story += totals("By payment method", "حسب طريقة الدفع", data["by_method"])
    story += totals("By cashier", "حسب أمين الصندوق", data["by_user"])

    rows = [[
        bi("Time", "الوقت"), bi("Receipt", "الإيصال"),
        bi("Invoice", "الفاتورة"), bi("Method", "الطريقة"),
        bi("Amount", "المبلغ"), bi("Cashier", "الكاشير"),
    ]]

    for p in data["payments"]:
        rows.append([
            p["time"], p["receipt"], p["invoice"], p["method"],
            f"{p['amount']:,.2f}", p["by"],
        ])

    if data["payments"]:
        story += [
            Spacer(1, 12),
            _section("All payments", "كل المدفوعات"),
            Spacer(1, 3),
            _grid(rows, [1.8 * cm, 3 * cm, 3 * cm, 3 * cm, 3 * cm, 3.4 * cm],
                  size=9),
        ]

    story += _signature("Cashier", "أمين الصندوق")

    _build(filename, "Daily cash closing", info, story)


def doctor_statement_pdf(info, data, filename):

    """
    data: doctor, code, from, to, lines[{date, invoice, patient, service,
          eye, price, consumables, how, collected, earned}],
          adjustments[{date, note, amount}], payouts[{date, note, amount}],
          earned_lines, adjustments_total, period_paid, balance
    """

    third = CONTENT_W / 3

    summary = _grid(
        [
            [bi("Earned in period", "المستحق في الفترة"),
             bi("Paid in period", "المدفوع في الفترة"),
             bi("Balance owed (all time)", "الرصيد المستحق")],
            [f"{data['period_earned']:,.2f} EGP",
             f"{data['period_paid']:,.2f} EGP",
             f"{data['balance']:,.2f} EGP"],
        ],
        [third, third, third], size=11,
    )

    story = [
        _title("Doctor Statement", "كشف حساب الطبيب"),
        Spacer(1, 6),
        Paragraph(
            escape(shape(
                f"{data['doctor']}  ({data['code']})     "
                f"{data['from']:%d/%m/%Y} - {data['to']:%d/%m/%Y}"
            )),
            _style(11, True, TA_CENTER),
        ),
        Spacer(1, 10),
        summary,
    ]

    rows = [[
        bi("Date", "التاريخ"), bi("Invoice", "الفاتورة"),
        bi("Patient", "المريض"), bi("Service", "الخدمة"),
        bi("Price", "السعر"), bi("Basis", "الأساس"),
        bi("Share", "النصيب"),
    ]]

    for r in data["lines"]:
        rows.append([
            f"{r['date']:%d/%m}" if r["date"] else "",
            r["invoice"], r["patient"], r["service"],
            f"{r['price']:,.2f}", r["how"], f"{r['earned']:,.2f}",
        ])

    if data["lines"]:
        story += [
            Spacer(1, 12),
            _section("Services", "الخدمات"),
            Spacer(1, 3),
            _grid(rows, [1.3 * cm, 2.5 * cm, 3 * cm, 3.6 * cm,
                         1.9 * cm, 2.7 * cm, 2 * cm], size=8),
        ]

    for key, en, ar in (
        ("adjustments", "Adjustments", "تسويات"),
        ("payouts", "Payments to the doctor", "المدفوعات للطبيب"),
    ):
        items = data[key]

        if not items:
            continue

        rows = [[bi("Date", "التاريخ"), bi("Note", "البيان"),
                 bi("Amount", "المبلغ")]]

        for item in items:
            rows.append([
                f"{item['date']:%d/%m/%Y}" if item["date"] else "",
                item["note"], f"{item['amount']:,.2f}",
            ])

        story += [
            Spacer(1, 12), _section(en, ar), Spacer(1, 3),
            _grid(rows, [2.5 * cm, 11 * cm, 3.5 * cm], size=9),
        ]

    story += _signature("Doctor", "الطبيب")

    _build(filename, "Doctor statement", info, story)


def handover_pdf(info, data, filename):

    """
    data: number, date, by, collected, doctors_paid, net, note,
          payments[{receipt, invoice, patient, amount}],
          payouts[{doctor, amount, note}]
    """

    third = CONTENT_W / 3

    summary = _grid(
        [
            [bi("Cash collected", "النقدية المحصلة"),
             bi("Paid to doctors", "المدفوع للأطباء"),
             bi("Handed over", "المُسلَّم")],
            [f"{data['collected']:,.2f} EGP",
             f"{data['doctors_paid']:,.2f} EGP",
             f"{data['net']:,.2f} EGP"],
        ],
        [third, third, third], size=11,
    )

    story = [
        _title("Cash Drawer Handover", "تسليم عهدة الخزينة"),
        Spacer(1, 6),
        Paragraph(
            escape(shape(
                f"No. {data['number']}     {data['date']}     "
                f"{bi('Handed over by', 'سلّمها')}: {data['by']}"
            )),
            _style(11, True, TA_CENTER),
        ),
        Spacer(1, 10),
        summary,
    ]

    if data["note"]:
        story += [Spacer(1, 6), Paragraph(
            escape(shape(data["note"])), _style(10, False, TA_CENTER))]

    if data["payments"]:
        rows = [[bi("Receipt", "الإيصال"), bi("Invoice", "الفاتورة"),
                 bi("Patient", "المريض"), bi("Amount", "المبلغ")]]

        for p in data["payments"]:
            rows.append([p["receipt"], p["invoice"], p["patient"],
                         f"{p['amount']:,.2f}"])

        story += [
            Spacer(1, 12),
            _section("Cash payments", "المدفوعات النقدية"),
            Spacer(1, 3),
            _grid(rows, [3.4 * cm, 3.4 * cm, 7 * cm, 3.2 * cm], size=9),
        ]

    if data["payouts"]:
        rows = [[bi("Doctor", "الطبيب"), bi("Note", "البيان"),
                 bi("Amount", "المبلغ")]]

        for p in data["payouts"]:
            rows.append([p["doctor"], p["note"], f"{p['amount']:,.2f}"])

        story += [
            Spacer(1, 12),
            _section("Paid to doctors", "المدفوع للأطباء"),
            Spacer(1, 3),
            _grid(rows, [4.5 * cm, 9 * cm, 3.5 * cm], size=9),
        ]

    story += _signature("Handed over by", "المسلِّم")
    story += _signature("Received by", "المستلم")

    _build(filename, "Cash drawer handover", info, story)


def journal_pdf(info, data, filename):

    """data: the dict returned by accounts_service.day_journal."""

    half = CONTENT_W / 2

    def money(value):
        return f"{value:,.2f}"

    summary = _grid(
        [
            [bi("", ""), bi("Cash", "نقدي"), bi("Bank", "بنك")],
            [bi("Opening", "رصيد أول اليوم"),
             money(data["open_cash"]), money(data["open_bank"])],
            [bi("Money in", "الوارد"),
             money(data["in_cash"]), money(data["in_bank"])],
            [bi("Money out", "المنصرف"),
             money(data["out_cash"]), money(data["out_bank"])],
            [bi("Closing", "رصيد آخر اليوم"),
             money(data["close_cash"]), money(data["close_bank"])],
        ],
        [CONTENT_W * 0.4, CONTENT_W * 0.3, CONTENT_W * 0.3], size=10,
    )

    story = [
        _title("Daily Treasury Journal", "يومية الخزينة"),
        Spacer(1, 6),
        Paragraph(
            escape(shape(
                bi("Date", "التاريخ") + f":   {data['date']:%d/%m/%Y}")),
            _style(11, True, TA_CENTER),
        ),
        Spacer(1, 10),
        summary,
        Spacer(1, 6),
        Paragraph(
            escape(shape(
                bi("Invoiced today", "فواتير اليوم")
                + f":   {money(data['invoiced'])} EGP")),
            _style(10, False, TA_CENTER),
        ),
    ]

    if data["by_category"]:

        rows = [[bi("Category", "البند"), bi("Direction", "النوع"),
                 bi("Amount", "المبلغ")]]

        for (category, direction), amount in sorted(
            data["by_category"].items(), key=lambda kv: (kv[0][1], kv[0][0])
        ):
            rows.append([
                category,
                bi("In", "وارد") if direction == "in"
                else bi("Out", "منصرف"),
                money(amount),
            ])

        story += [
            Spacer(1, 12), _section("By category", "حسب البند"),
            Spacer(1, 3),
            _grid(rows, [8 * cm, 4.5 * cm, 4.5 * cm], size=9),
        ]

    if data["rows"]:

        rows = [[bi("Time", "الوقت"), bi("In/Out", "وارد/منصرف"),
                 bi("Method", "الطريقة"), bi("Amount", "المبلغ"),
                 bi("Details", "البيان")]]

        for r in data["rows"]:
            rows.append([
                f"{r['when'].astimezone():%H:%M}",
                bi("In", "وارد") if r["direction"] == "in"
                else bi("Out", "منصرف"),
                r["method"], money(r["amount"]),
                f"{r['category']}: {r['description']}",
            ])

        story += [
            Spacer(1, 12), _section("Movements", "الحركات"), Spacer(1, 3),
            _grid(rows, [1.5 * cm, 2.3 * cm, 2 * cm, 2.6 * cm, 8.6 * cm],
                  size=8),
        ]

    story += _signature("Accountant", "المحاسب")

    _build(filename, "Daily treasury journal", info, story)


def monthly_pdf(info, data, filename):

    """data: the dict returned by accounts_service.monthly_report."""

    def money(value):
        return f"{value:,.2f}"

    rows = [[bi("Item", "البند"), bi("Amount (EGP)", "المبلغ")]]

    def line(en, ar, value):
        rows.append([bi(en, ar), money(value)])

    for category, amount in data["services"].items():
        rows.append([f"{bi('Services', 'خدمات')}: {category}", money(amount)])

    line("Materials sold", "خامات مباعة", data["materials"])
    line("Other items", "بنود أخرى", data["other"])
    line("Discounts", "الخصومات", data["discounts"])
    line("TOTAL REVENUE", "إجمالي الإيرادات", data["revenue"])

    line("Cost of materials (estimate)", "تكلفة الخامات (تقديري)",
         data["material_cost"])

    for category, amount in data["expenses"].items():
        rows.append([f"{bi('Expense', 'مصروف')}: {category}", money(amount)])

    line("Salaries", "المرتبات", data["salaries"])

    for doctor in data["doctors"]:
        rows.append([f"{bi('Doctor share', 'نصيب الطبيب')}: {doctor['name']}",
                     money(doctor["share"])])

    line("TOTAL COSTS", "إجمالي التكاليف", data["costs"])
    line("NET RESULT", "صافي النتيجة", data["net"])

    story = [
        _title("Monthly Profit and Loss", "الأرباح والخسائر الشهرية"),
        Spacer(1, 6),
        Paragraph(
            escape(shape(bi("Month", "الشهر") + f":   {data['month']}")),
            _style(11, True, TA_CENTER),
        ),
        Spacer(1, 10),
        _grid(rows, [12 * cm, 5 * cm], size=10),
        Spacer(1, 12),
        _section("Cash position", "الموقف النقدي"),
        Spacer(1, 3),
        _grid(
            [
                [bi("Collected this month", "المحصّل هذا الشهر"),
                 money(data["collected"])],
                [bi("Paid out this month", "المنصرف هذا الشهر"),
                 money(data["paid_out"])],
                [bi("Cash in hand now", "النقدية الحالية"),
                 money(data["cash_now"])],
                [bi("Bank now", "رصيد البنك الحالي"),
                 money(data["bank_now"])],
                [bi("Unpaid invoices", "فواتير غير مسددة")
                 + f" ({data['receivable_count']})",
                 money(data["receivable"])],
            ] + [
                [f"      {e['name']} ({e['count']})", money(e["balance"])]
                for e in data.get("receivables", [])
            ],
            [12 * cm, 5 * cm], header=False, size=10,
        ),
    ]

    _build(filename, "Monthly profit and loss", info, story)


def claim_pdf(info, data, filename):

    """data: the dict returned by contract_service.get_claim."""

    third = CONTENT_W / 3

    def money(value):
        return f"{value:,.2f}"

    summary = _grid(
        [
            [bi("Claim total", "إجمالي المطالبة"),
             bi("Collected", "المحصّل"), bi("Still owed", "المتبقي")],
            [f"{money(data['total'])} EGP", f"{money(data['paid'])} EGP",
             f"{money(data['balance'])} EGP"],
        ],
        [third, third, third], size=11,
    )

    story = [
        _title("Claim", "مطالبة"),
        Spacer(1, 6),
        Paragraph(
            escape(shape(
                f"{bi('Claim no.', 'رقم المطالبة')}: {data['claim_no']}     "
                f"{bi('Contract', 'جهة التعاقد')}: {data['contract']}     "
                f"{data['date']:%d/%m/%Y}"
            )),
            _style(11, True, TA_CENTER),
        ),
        Spacer(1, 10),
        summary,
    ]

    if data["notes"]:
        story += [Spacer(1, 6), Paragraph(
            escape(shape(data["notes"])), _style(10, False, TA_CENTER))]

    rows = [[
        bi("Invoice", "الفاتورة"), bi("Patient", "المريض"),
        bi("Date", "التاريخ"), bi("Total", "الإجمالي"),
        bi("Paid", "المسدد"), bi("Balance", "المتبقي"),
    ]]

    for i in data["invoices"]:
        rows.append([
            i["number"], i["patient"],
            f"{i['date']:%d/%m/%Y}" if i["date"] else "",
            money(i["total"]), money(i["paid"]), money(i["balance"]),
        ])

    story += [
        Spacer(1, 12),
        _section("Invoices in this claim", "فواتير المطالبة"),
        Spacer(1, 3),
        _grid(rows, [3 * cm, 4.6 * cm, 2.4 * cm, 2.4 * cm, 2.3 * cm,
                     2.3 * cm], size=9),
    ]

    story += _signature("Accountant", "المحاسب")

    _build(filename, "Claim", info, story)



# ======================================================
# PATIENT LABELS (barcode)
# ======================================================

LABEL_SIZES = {
    # key: (menu text, label width mm, label height mm)
    "label_printer": ("Label printer 72 x 35 mm", 72, 35),
    "a4_sheet": ("A4 sheet of labels (3 x 8)", 70, 36),
}


def _draw_label(canvas, x, y, w, h, label, clinic):

    """One label with its lower-left corner at x, y (all in points)."""

    from reportlab.graphics.barcode import code128

    pad = 2.5 * mm_

    canvas.setFont(FONT, 6.5)
    canvas.setFillColor(GREY)
    canvas.drawString(x + pad, y + h - pad - 5, shape(clinic))
    canvas.drawRightString(
        x + w - pad, y + h - pad - 5, str(label.get("date", ""))
    )

    canvas.setFillColor(colors.black)

    name = shape(label.get("name", ""))
    size = 11

    while size > 7 and pdfmetrics.stringWidth(name, FONT_BOLD, size) > w - 2 * pad:
        size -= 0.5

    canvas.setFont(FONT_BOLD, size)
    if has_arabic(label.get("name", "")):
        canvas.drawRightString(x + w - pad, y + h - pad - 19, name)
    else:
        canvas.drawString(x + pad, y + h - pad - 19, name)

    sub = "   ".join(
        part for part in (label.get("code", ""), label.get("doctor", ""))
        if part
    )

    canvas.setFont(FONT, 8)
    canvas.drawString(x + pad, y + h - pad - 32, shape(sub))

    code = str(label.get("code", "")).strip()

    if code:

        bar_h = h - 2 * pad - 38
        width_budget = w - 2 * pad

        barcode = code128.Code128(
            code, barHeight=max(bar_h, 6 * mm_), barWidth=0.33 * mm_,
            quiet=False, humanReadable=False,
        )

        # shrink the bars if the code is long
        if barcode.width > width_budget:
            barcode = code128.Code128(
                code, barHeight=max(bar_h, 6 * mm_),
                barWidth=0.33 * mm_ * width_budget / barcode.width,
                quiet=False, humanReadable=False,
            )

        barcode.drawOn(canvas, x + pad, y + pad)


mm_ = 72 / 25.4   # one millimetre in points


def patient_labels_pdf(info, labels, filename, mode="label_printer"):

    """
    labels: [{name, code, doctor, date}] (repeat a patient for copies)
    mode:   "label_printer" = one label per page, page = label size
            "a4_sheet"      = labels in a 3 x 8 grid on A4 pages
    """

    from reportlab.pdfgen import canvas as canvas_module

    _register_fonts()

    if mode not in LABEL_SIZES:
        mode = "label_printer"

    _text, width_mm, height_mm = LABEL_SIZES[mode]

    w, h = width_mm * mm_, height_mm * mm_

    clinic = (info or {}).get("name_en") or "Demo Eye Clinic"

    if not labels:
        raise ValueError("There is nothing to print.")

    if mode == "label_printer":

        pdf = canvas_module.Canvas(filename, pagesize=(w, h))

        for label in labels:
            _draw_label(pdf, 0, 0, w, h, label, clinic)
            pdf.showPage()

    else:

        columns, rows = 3, 8

        pdf = canvas_module.Canvas(filename, pagesize=A4)

        left = (PAGE_W - columns * w) / 2
        top = PAGE_H - (PAGE_H - rows * h) / 2

        for index, label in enumerate(labels):

            slot = index % (columns * rows)

            if index and slot == 0:
                pdf.showPage()

            column, row = slot % columns, slot // columns

            _draw_label(pdf, left + column * w, top - (row + 1) * h,
                        w, h, label, clinic)

    pdf.save()
