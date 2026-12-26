"""Food spending analytics & Excel/PDF report export service.

Strictly uses real Order & OrderItem records owned by the authenticated customer.
- Never counts unconfirmed carts, FAILED payments, or CANCELLED orders as completed spending.
- Clearly distinguishes gross order value, discounts, refunds, delivery fees, taxes, and net paid.
- Never fabricates percentage growth when previous-period data is unavailable.
"""

from __future__ import annotations

import io
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from backend.models import Order, OrderItem, User

EXCLUDED_ORDER_STATUSES = {"CANCELLED"}
EXCLUDED_PAYMENT_STATUSES = {"FAILED", "PENDING"}


def _to_utc_aware(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def resolve_date_range(
    period: str,
    start_date_str: str | None = None,
    end_date_str: str | None = None,
    tz_offset_minutes: int = 330,  # Default IST (+05:30)
) -> tuple[datetime, datetime, date, date, str]:
    """Return (start_utc, end_utc_exclusive, local_start_date, local_end_date, normalized_period)."""
    p = (period or "month").strip().lower()
    local_tz = timezone(timedelta(minutes=int(tz_offset_minutes)))
    now_local = datetime.now(local_tz)
    today = now_local.date()

    if p == "day":
        ls = today
        le = today
    elif p == "week":
        ls = today - timedelta(days=today.weekday())  # Mon..Sun
        le = ls + timedelta(days=6)
    elif p == "month":
        ls = today.replace(day=1)
        if today.month == 12:
            le = date(today.year, 12, 31)
        else:
            le = date(today.year, today.month + 1, 1) - timedelta(days=1)
    elif p == "year":
        ls = date(today.year, 1, 1)
        le = date(today.year, 12, 31)
    elif p == "custom":
        if not start_date_str or not end_date_str:
            raise ValueError("start_date and end_date are required for custom period.")
        try:
            ls = date.fromisoformat(start_date_str[:10])
            le = date.fromisoformat(end_date_str[:10])
        except ValueError as exc:
            raise ValueError("Dates must be formatted as YYYY-MM-DD.") from exc
        if le < ls:
            raise ValueError("end_date must be on or after start_date.")
        if (le - ls).days > 1095:
            raise ValueError("Custom date range cannot exceed 3 years.")
    else:
        raise ValueError(f"Unsupported period '{period}'. Use day, week, month, year, or custom.")

    start_utc = datetime.combine(ls, time.min, tzinfo=local_tz).astimezone(timezone.utc)
    end_utc = datetime.combine(le + timedelta(days=1), time.min, tzinfo=local_tz).astimezone(timezone.utc)
    return start_utc, end_utc, ls, le, p


def _fetch_user_orders(db: Session, user_id: str, start_utc: datetime, end_utc: datetime) -> list[Order]:
    rows = db.scalars(
        select(Order)
        .options(joinedload(Order.restaurant), joinedload(Order.items))
        .where(Order.user_id == user_id)
        .order_by(Order.created_at.desc())
    ).unique().all()
    return [o for o in rows if start_utc <= _to_utc_aware(o.created_at) < end_utc]


def _classify_orders(orders: list[Order]) -> tuple[list[Order], list[Order], list[Order]]:
    """Split into (completed_counted, cancelled, failed_or_pending)."""
    counted, cancelled, failed = [], [], []
    seen_ids: set[str] = set()
    for o in orders:
        if o.id in seen_ids:
            continue
        seen_ids.add(o.id)
        pay = (getattr(o, "payment_status", None) or "COMPLETED").upper()
        if o.status == "CANCELLED":
            cancelled.append(o)
        elif pay in EXCLUDED_PAYMENT_STATUSES:
            failed.append(o)
        else:
            counted.append(o)
    return counted, cancelled, failed


def _summarize(orders: list[Order]) -> dict[str, Any]:
    counted, cancelled, failed = _classify_orders(orders)
    subtotal = sum(float(o.subtotal or 0) for o in counted)
    taxes = sum(float(o.tax_amount or 0) for o in counted)
    delivery = sum(float(o.delivery_fee or 0) for o in counted)
    discounts = sum(float(getattr(o, "discount_amount", 0) or 0) for o in counted)
    gross = sum(float(o.total_amount or 0) for o in counted)
    refunds = sum(float(getattr(o, "refund_amount", 0) or 0) for o in counted) + sum(
        float(getattr(o, "refund_amount", 0) or 0) for o in cancelled
    )
    net_paid = max(0.0, gross - sum(float(getattr(o, "refund_amount", 0) or 0) for o in counted))
    order_count = len(counted)
    avg_order = (net_paid / order_count) if order_count > 0 else 0.0
    fully_refunded = sum(1 for o in counted if float(getattr(o, "refund_amount", 0) or 0) >= float(o.total_amount or 0) and float(o.total_amount or 0) > 0)
    partially_refunded = sum(1 for o in counted if 0 < float(getattr(o, "refund_amount", 0) or 0) < float(o.total_amount or 0))
    return {
        "order_count": order_count,
        "cancelled_count": len(cancelled),
        "failed_payment_count": len(failed),
        "fully_refunded_count": fully_refunded,
        "partially_refunded_count": partially_refunded,
        "subtotal": round(subtotal, 2),
        "tax_amount": round(taxes, 2),
        "delivery_fee": round(delivery, 2),
        "discount_amount": round(discounts, 2),
        "gross_total": round(gross, 2),
        "refund_amount": round(refunds, 2),
        "net_spent": round(net_paid, 2),
        "avg_order_value": round(avg_order, 2),
    }


def _pct_change(curr: float, prev: float, prev_has_data: bool) -> float | None:
    if not prev_has_data or prev <= 0:
        return None
    return round(((curr - prev) / prev) * 100.0, 1)


def get_spending_summary(
    db: Session,
    user: User,
    period: str = "month",
    start_date: str | None = None,
    end_date: str | None = None,
    tz_offset_minutes: int = 330,
) -> dict[str, Any]:
    s_utc, e_utc, ls, le, norm_p = resolve_date_range(period, start_date, end_date, tz_offset_minutes)
    orders = _fetch_user_orders(db, user.id, s_utc, e_utc)
    curr = _summarize(orders)

    # Equivalent previous period
    span_days = (le - ls).days + 1
    prev_end_utc = s_utc
    prev_start_utc = s_utc - timedelta(days=span_days)
    prev_orders = _fetch_user_orders(db, user.id, prev_start_utc, prev_end_utc)
    prev = _summarize(prev_orders)
    prev_avail = prev["order_count"] > 0

    recent_orders = [
        {
            "id": o.id,
            "restaurant_id": o.restaurant_id,
            "restaurant_name": o.restaurant.name if o.restaurant else o.restaurant_id,
            "created_at": _to_utc_aware(o.created_at).isoformat(),
            "subtotal": round(float(o.subtotal or 0), 2),
            "tax_amount": round(float(o.tax_amount or 0), 2),
            "delivery_fee": round(float(o.delivery_fee or 0), 2),
            "discount_amount": round(float(getattr(o, "discount_amount", 0) or 0), 2),
            "refund_amount": round(float(getattr(o, "refund_amount", 0) or 0), 2),
            "total_amount": round(float(o.total_amount or 0), 2),
            "status": o.status,
            "payment_status": (getattr(o, "payment_status", None) or "COMPLETED").upper(),
        }
        for o in orders[:10]
    ]

    return {
        "period": norm_p,
        "start_date": ls.isoformat(),
        "end_date": le.isoformat(),
        "timezone_offset_minutes": tz_offset_minutes,
        "summary": curr,
        "previous_period_available": prev_avail,
        "previous_summary": prev if prev_avail else None,
        "comparisons": {
            "net_spent_pct": _pct_change(curr["net_spent"], prev["net_spent"], prev_avail),
            "order_count_pct": _pct_change(curr["order_count"], prev["order_count"], prev_avail),
            "avg_order_value_pct": _pct_change(curr["avg_order_value"], prev["avg_order_value"], prev_avail),
            "delivery_fee_pct": _pct_change(curr["delivery_fee"], prev["delivery_fee"], prev_avail),
            "tax_amount_pct": _pct_change(curr["tax_amount"], prev["tax_amount"], prev_avail),
        },
        "breakdown": [
            {"label": "Food Subtotal", "amount": curr["subtotal"]},
            {"label": "Delivery Charges", "amount": curr["delivery_fee"]},
            {"label": "GST / Taxes", "amount": curr["tax_amount"]},
            {"label": "Discounts", "amount": curr["discount_amount"]},
            {"label": "Refunds", "amount": curr["refund_amount"]},
        ],
        "recent_orders": recent_orders,
        "data_note": (
            "Calculated from confirmed order records in Twiggy Genie. External payment-gateway "
            "settlements are not connected; cancelled and failed orders are excluded from completed spending."
        ),
    }


def get_spending_series(
    db: Session,
    user: User,
    period: str,
    start_date: str | None = None,
    end_date: str | None = None,
    tz_offset_minutes: int = 330,
) -> dict[str, Any]:
    s_utc, e_utc, ls, le, norm_p = resolve_date_range(period, start_date, end_date, tz_offset_minutes)
    local_tz = timezone(timedelta(minutes=int(tz_offset_minutes)))
    orders = _fetch_user_orders(db, user.id, s_utc, e_utc)
    counted, _, _ = _classify_orders(orders)

    buckets: list[dict[str, Any]] = []
    if norm_p == "day":
        # Group by order / hour for today
        hour_map: dict[int, list[Order]] = defaultdict(list)
        for o in counted:
            hr = _to_utc_aware(o.created_at).astimezone(local_tz).hour
            hour_map[hr].append(o)
        for hr in sorted(hour_map.keys()) if hour_map else []:
            amt = sum(max(0.0, float(o.total_amount or 0) - float(getattr(o, "refund_amount", 0) or 0)) for o in hour_map[hr])
            buckets.append({
                "key": f"{hr:02d}:00",
                "label": f"{hr:02d}:00",
                "amount": round(amt, 2),
                "orders": len(hour_map[hr]),
            })
    elif norm_p in {"week", "month"} or (norm_p == "custom" and (le - ls).days <= 62):
        day_map: dict[date, list[Order]] = defaultdict(list)
        for o in counted:
            dt = _to_utc_aware(o.created_at).astimezone(local_tz).date()
            day_map[dt].append(o)
        cur = ls
        while cur <= le:
            items = day_map.get(cur, [])
            amt = sum(max(0.0, float(o.total_amount or 0) - float(getattr(o, "refund_amount", 0) or 0)) for o in items)
            lbl = cur.strftime("%a %d") if norm_p == "week" else cur.strftime("%d %b")
            buckets.append({
                "key": cur.isoformat(),
                "label": lbl,
                "amount": round(amt, 2),
                "orders": len(items),
            })
            cur += timedelta(days=1)
    else:
        # Yearly or long custom range -> group by YYYY-MM
        month_map: dict[tuple[int, int], list[Order]] = defaultdict(list)
        for o in counted:
            dt = _to_utc_aware(o.created_at).astimezone(local_tz).date()
            month_map[(dt.year, dt.month)].append(o)
        cur = date(ls.year, ls.month, 1)
        end_m = date(le.year, le.month, 1)
        while cur <= end_m:
            items = month_map.get((cur.year, cur.month), [])
            amt = sum(max(0.0, float(o.total_amount or 0) - float(getattr(o, "refund_amount", 0) or 0)) for o in items)
            buckets.append({
                "key": f"{cur.year}-{cur.month:02d}",
                "label": cur.strftime("%b %y") if ls.year != le.year else cur.strftime("%b"),
                "amount": round(amt, 2),
                "orders": len(items),
            })
            if cur.month == 12:
                cur = date(cur.year + 1, 1, 1)
            else:
                cur = date(cur.year, cur.month + 1, 1)

    return {
        "period": norm_p,
        "start_date": ls.isoformat(),
        "end_date": le.isoformat(),
        "series": buckets,
        "total_orders": len(counted),
        "net_spent": round(sum(b["amount"] for b in buckets), 2),
    }


def get_top_restaurants(
    db: Session,
    user: User,
    period: str = "month",
    start_date: str | None = None,
    end_date: str | None = None,
    tz_offset_minutes: int = 330,
    limit: int = 10,
) -> list[dict[str, Any]]:
    s_utc, e_utc, _, _, _ = resolve_date_range(period, start_date, end_date, tz_offset_minutes)
    orders = _fetch_user_orders(db, user.id, s_utc, e_utc)
    counted, _, _ = _classify_orders(orders)
    if not counted:
        return []
    agg: dict[str, dict[str, Any]] = {}
    grand = 0.0
    for o in counted:
        net = max(0.0, float(o.total_amount or 0) - float(getattr(o, "refund_amount", 0) or 0))
        grand += net
        entry = agg.setdefault(
            o.restaurant_id,
            {
                "restaurant_id": o.restaurant_id,
                "restaurant_name": o.restaurant.name if o.restaurant else o.restaurant_id,
                "total_spent": 0.0,
                "order_count": 0,
            },
        )
        entry["total_spent"] += net
        entry["order_count"] += 1
    out = sorted(agg.values(), key=lambda x: x["total_spent"], reverse=True)[:limit]
    for row in out:
        row["total_spent"] = round(row["total_spent"], 2)
        row["percentage"] = round((row["total_spent"] / grand) * 100.0, 1) if grand > 0 else 0.0
    return out


def get_top_dishes(
    db: Session,
    user: User,
    period: str = "month",
    start_date: str | None = None,
    end_date: str | None = None,
    tz_offset_minutes: int = 330,
    limit: int = 10,
) -> list[dict[str, Any]]:
    s_utc, e_utc, _, _, _ = resolve_date_range(period, start_date, end_date, tz_offset_minutes)
    orders = _fetch_user_orders(db, user.id, s_utc, e_utc)
    counted, _, _ = _classify_orders(orders)
    if not counted:
        return []
    agg: dict[tuple[str, str], dict[str, Any]] = {}
    for o in counted:
        r_name = o.restaurant.name if o.restaurant else o.restaurant_id
        for item in o.items:
            key = (item.dish_id, o.restaurant_id)
            entry = agg.setdefault(
                key,
                {
                    "dish_id": item.dish_id,
                    "dish_name": item.dish_name,
                    "restaurant_id": o.restaurant_id,
                    "restaurant_name": r_name,
                    "times_ordered": 0,
                    "total_quantity": 0,
                    "total_spent": 0.0,
                },
            )
            entry["times_ordered"] += 1
            entry["total_quantity"] += int(item.quantity or 0)
            entry["total_spent"] += float(item.line_total or 0)
    out = sorted(agg.values(), key=lambda x: (x["total_quantity"], x["total_spent"]), reverse=True)[:limit]
    for row in out:
        row["total_spent"] = round(row["total_spent"], 2)
    return out


def export_spending_excel(
    db: Session,
    user: User,
    period: str = "month",
    start_date: str | None = None,
    end_date: str | None = None,
    tz_offset_minutes: int = 330,
) -> tuple[bytes, str]:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    summary_data = get_spending_summary(db, user, period, start_date, end_date, tz_offset_minutes)
    rests = get_top_restaurants(db, user, period, start_date, end_date, tz_offset_minutes, limit=50)
    dishes = get_top_dishes(db, user, period, start_date, end_date, tz_offset_minutes, limit=50)
    s_utc, e_utc, ls, le, norm_p = resolve_date_range(period, start_date, end_date, tz_offset_minutes)
    orders = _fetch_user_orders(db, user.id, s_utc, e_utc)

    wb = Workbook()
    hdr_fill = PatternFill(start_color="143B2A", end_color="143B2A", fill_type="solid")
    hdr_font = Font(color="FFFFFF", bold=True)

    ws = wb.active
    ws.title = "Summary"
    ws.append(["Twiggy Genie — Food Spending Report"])
    ws["A1"].font = Font(size=14, bold=True, color="143B2A")
    ws.append(["Customer", user.name])
    ws.append(["Email", user.email])
    ws.append(["Period", f"{norm_p.title()} ({ls.isoformat()} to {le.isoformat()})"])
    ws.append([])
    ws.append(["Metric", "Value (INR / Count)"])
    ws["A6"].fill = hdr_fill; ws["B6"].fill = hdr_fill
    ws["A6"].font = hdr_font; ws["B6"].font = hdr_font
    s = summary_data["summary"]
    for label, val in [
        ("Completed Orders", s["order_count"]),
        ("Cancelled Orders (Excluded)", s["cancelled_count"]),
        ("Food Subtotal (INR)", s["subtotal"]),
        ("Delivery Charges (INR)", s["delivery_fee"]),
        ("GST / Taxes (INR)", s["tax_amount"]),
        ("Discounts (INR)", s["discount_amount"]),
        ("Gross Order Value (INR)", s["gross_total"]),
        ("Refunds (INR)", s["refund_amount"]),
        ("Net Amount Paid (INR)", s["net_spent"]),
        ("Average Order Value (INR)", s["avg_order_value"]),
    ]:
        ws.append([label, val])
    ws.column_dimensions["A"].width = 32
    ws.column_dimensions["B"].width = 24

    ws_o = wb.create_sheet("Orders")
    o_headers = ["Order ID", "Date (UTC)", "Restaurant", "Status", "Payment", "Subtotal", "Delivery", "GST", "Discount", "Refund", "Total"]
    ws_o.append(o_headers)
    for idx in range(1, len(o_headers) + 1):
        c = ws_o.cell(row=1, column=idx)
        c.fill = hdr_fill; c.font = hdr_font
    for o in orders:
        ws_o.append([
            o.id,
            _to_utc_aware(o.created_at).strftime("%Y-%m-%d %H:%M"),
            o.restaurant.name if o.restaurant else o.restaurant_id,
            o.status,
            (getattr(o, "payment_status", None) or "COMPLETED").upper(),
            round(float(o.subtotal or 0), 2),
            round(float(o.delivery_fee or 0), 2),
            round(float(o.tax_amount or 0), 2),
            round(float(getattr(o, "discount_amount", 0) or 0), 2),
            round(float(getattr(o, "refund_amount", 0) or 0), 2),
            round(float(o.total_amount or 0), 2),
        ])

    ws_r = wb.create_sheet("Restaurants")
    ws_r.append(["Restaurant", "Orders", "Total Spent (INR)", "Share (%)"])
    for idx in range(1, 5):
        c = ws_r.cell(row=1, column=idx)
        c.fill = hdr_fill; c.font = hdr_font
    for r in rests:
        ws_r.append([r["restaurant_name"], r["order_count"], r["total_spent"], r["percentage"]])

    ws_d = wb.create_sheet("Top Dishes")
    ws_d.append(["Dish", "Restaurant", "Times Ordered", "Total Quantity", "Total Spent (INR)"])
    for idx in range(1, 6):
        c = ws_d.cell(row=1, column=idx)
        c.fill = hdr_fill; c.font = hdr_font
    for d in dishes:
        ws_d.append([d["dish_name"], d["restaurant_name"], d["times_ordered"], d["total_quantity"], d["total_spent"]])

    buf = io.BytesIO()
    wb.save(buf)
    filename = f"twiggy_spending_{norm_p}_{ls.isoformat()}_{le.isoformat()}.xlsx"
    return buf.getvalue(), filename


def export_spending_pdf(
    db: Session,
    user: User,
    period: str = "month",
    start_date: str | None = None,
    end_date: str | None = None,
    tz_offset_minutes: int = 330,
) -> tuple[bytes, str]:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    summary_data = get_spending_summary(db, user, period, start_date, end_date, tz_offset_minutes)
    rests = get_top_restaurants(db, user, period, start_date, end_date, tz_offset_minutes, limit=15)
    dishes = get_top_dishes(db, user, period, start_date, end_date, tz_offset_minutes, limit=15)
    s_utc, e_utc, ls, le, norm_p = resolve_date_range(period, start_date, end_date, tz_offset_minutes)
    orders = _fetch_user_orders(db, user.id, s_utc, e_utc)[:30]

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, title="Twiggy Genie Food Spending Report")
    styles = getSampleStyleSheet()
    forest = colors.HexColor("#143B2A")
    cream = colors.HexColor("#F5F0E6")

    def make_table(rows, col_widths=None):
        t = Table(rows, colWidths=col_widths, repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), forest),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, cream]),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5CE")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("PADDING", (0, 0), (-1, -1), 5),
        ]))
        return t

    s = summary_data["summary"]
    story = [
        Paragraph("Twiggy Genie — Food Spending Report", styles["Title"]),
        Paragraph(f"<b>Customer:</b> {user.name} ({user.email})", styles["Normal"]),
        Paragraph(f"<b>Report Period:</b> {norm_p.title()} ({ls.isoformat()} to {le.isoformat()})", styles["Normal"]),
        Spacer(1, 12),
        Paragraph("Spending Summary", styles["Heading2"]),
        make_table([
            ["Metric", "Value"],
            ["Completed Orders", str(s["order_count"])],
            ["Cancelled Orders (Excluded)", str(s["cancelled_count"])],
            ["Food Subtotal", f"INR {s['subtotal']:.2f}"],
            ["Delivery Charges", f"INR {s['delivery_fee']:.2f}"],
            ["GST / Taxes", f"INR {s['tax_amount']:.2f}"],
            ["Discounts", f"INR {s['discount_amount']:.2f}"],
            ["Gross Order Value", f"INR {s['gross_total']:.2f}"],
            ["Refunds", f"INR {s['refund_amount']:.2f}"],
            ["Net Amount Paid", f"INR {s['net_spent']:.2f}"],
            ["Average Order Value", f"INR {s['avg_order_value']:.2f}"],
        ], [260, 200]),
        Spacer(1, 12),
    ]

    if rests:
        story.append(Paragraph("Top Restaurants", styles["Heading2"]))
        rows = [["Restaurant", "Orders", "Spent (INR)", "Share"]]
        for r in rests:
            rows.append([r["restaurant_name"], str(r["order_count"]), f"{r['total_spent']:.2f}", f"{r['percentage']:.1f}%"])
        story.append(make_table(rows, [230, 65, 95, 70]))
        story.append(Spacer(1, 12))

    if dishes:
        story.append(Paragraph("Most Ordered Foods", styles["Heading2"]))
        rows = [["Dish", "Restaurant", "Qty", "Spent (INR)"]]
        for d in dishes:
            rows.append([d["dish_name"], d["restaurant_name"], str(d["total_quantity"]), f"{d['total_spent']:.2f}"])
        story.append(make_table(rows, [175, 165, 45, 75]))
        story.append(Spacer(1, 12))

    story.append(Paragraph("Order History", styles["Heading2"]))
    if orders:
        o_rows = [["Order ID", "Date", "Restaurant", "Status", "Total (INR)"]]
        for o in orders:
            o_rows.append([
                o.id,
                _to_utc_aware(o.created_at).strftime("%Y-%m-%d"),
                (o.restaurant.name if o.restaurant else o.restaurant_id)[:24],
                o.status,
                f"{float(o.total_amount or 0):.2f}",
            ])
        story.append(make_table(o_rows, [115, 70, 145, 65, 65]))
    else:
        story.append(Paragraph("No orders found in the selected period.", styles["Normal"]))

    doc.build(story)
    filename = f"twiggy_spending_{norm_p}_{ls.isoformat()}_{le.isoformat()}.pdf"
    return buf.getvalue(), filename
