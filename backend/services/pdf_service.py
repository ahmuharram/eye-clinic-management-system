from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle
)


CLINIC_NAME = "Eye Clinic"
CURRENCY = "EGP"


def _money(value):

    return f"{(value or 0):.2f}"


def generate_invoice_pdf(
        invoice,
        items,
        filename
):

    doc = SimpleDocTemplate(
        filename,
        pagesize=A4,
        title=f"Invoice {invoice.invoice_number}",
        leftMargin=2 * cm,
        rightMargin=2 * cm,
        topMargin=2 * cm,
        bottomMargin=2 * cm
    )

    styles = getSampleStyleSheet()

    normal = styles["Normal"]

    elements = []

    elements.append(Paragraph(escape(CLINIC_NAME), styles["Title"]))

    elements.append(Spacer(1, 12))

    patient = invoice.patient

    patient_name = (
        f"{patient.first_name} {patient.last_name}"
        if patient else "-"
    )

    details = [
        f"Invoice Number: {invoice.invoice_number}",
        f"Date: {invoice.created_at:%d/%m/%Y}"
        if getattr(invoice, "created_at", None) else None,
        f"Status: {invoice.payment_status}",
        f"Patient: {patient_name}"
    ]

    # Text from the database can contain & or < which reportlab would
    # read as markup, so it is always escaped.
    for line in details:

        if line:
            elements.append(Paragraph(escape(line), normal))

    elements.append(Spacer(1, 20))

    data = [["Description", "Qty", "Unit Price", "Total"]]

    for item in items:

        data.append(
            [
                # A Paragraph wraps long descriptions inside the cell.
                Paragraph(escape(str(item.description or "")), normal),
                str(item.quantity),
                _money(item.unit_price),
                _money(item.total_price)
            ]
        )

    table = Table(
        data,
        colWidths=[8.5 * cm, 2 * cm, 3 * cm, 3.5 * cm],
        repeatRows=1
    )

    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5)
            ]
        )
    )

    elements.append(table)

    elements.append(Spacer(1, 20))

    elements.append(
        Paragraph(
            f"Grand Total: {_money(invoice.total_amount)} {CURRENCY}",
            styles["Heading2"]
        )
    )

    doc.build(elements)