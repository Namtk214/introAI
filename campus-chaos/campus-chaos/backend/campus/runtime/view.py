"""Những gì mỗi ban được thấy. Quyền nào thấy dữ liệu nấy; muốn biết thêm phải hỏi ban khác."""
from __future__ import annotations

from typing import TYPE_CHECKING

from campus.simulation.engine import summarize

if TYPE_CHECKING:
    from campus.runtime.run import Run

STATUS = {"scheduled": "chưa bắt đầu", "blocked": "đang bị kẹt", "running": "đang diễn ra", "paused": "tạm dừng", "done": "đã xong", "cancelled": "đã hủy"}


def vnd(value: int) -> str:
    return f"{value:,} đ".replace(",", ".")


class View:
    def __init__(self, run: "Run") -> None:
        self.run = run

    @property
    def e(self):
        return self.run.engine

    def at(self, sim_s: int) -> str:
        return self.run.t.label(sim_s)[-5:]

    def schedule(self) -> str:
        rows = []
        for k, a in self.e.acts.items():
            rows.append(f"- {k} | {a.spec.name} | {self.at(a.start)}–{self.at(a.end)} | {a.venue} | {STATUS[a.status]}")
        return "Lịch D0 (mã | tên | giờ | địa điểm | trạng thái):\n" + "\n".join(rows)

    def stations(self) -> str:
        rows = []
        for k, a in self.e.acts.items():
            if not a.spec.is_station:
                continue
            assigned = [x.staff for x in self.e.assignments if x.activity == k and x.end > self.e.now]
            present = [s for s in assigned if not self.e.absent[s]]
            rate = round(3600 / a.spec.service_seconds)
            rows.append(f"- {k}: {STATUS[a.status]}, {len(present)} người trực có mặt/{len(assigned)} được phân, tối đa {a.spec.max_desks} quầy, "
                        f"mỗi quầy khoảng {rate} khách/giờ, đang chờ {len(a.queue)}, đã phục vụ {a.served}, bỏ hàng {a.abandoned}"
                        + (f", còn {a.stock} phần" if a.stock is not None else "") + (f", cần kỹ năng '{a.spec.skill}'" if a.spec.skill else ""))
        return "Quầy phục vụ:\n" + "\n".join(rows) if rows else ""

    def venues(self) -> str:
        return "Địa điểm: " + "; ".join(f"{v.id} chứa {self.e.venue_capacity(v.id)}" for v in self.run.t.venues)

    def equipment(self) -> str:
        rows = []
        for g in self.run.t.equipment:
            used = [k for k, a in self.e.acts.items() if g.id in a.spec.equipment and a.status not in ("done", "cancelled")]
            rows.append(f"- {g.id} | {g.name} ở {g.venue} | {'ĐANG HỎNG' if self.e.down[g.id] else 'bình thường'} | dự phòng {self.e.spares[g.id]} | "
                        f"sửa {g.repair_min} phút, {vnd(g.repair_cost_vnd)} | nguồn điện {g.power_source or 'không khai báo'} | dùng cho {', '.join(used) or 'không còn'}")
        return "Thiết bị:\n" + "\n".join(rows) if rows else ""

    def staffing(self) -> str:
        rows = []
        for k, a in self.e.acts.items():
            if a.status in ("done", "cancelled"):
                continue
            who = [x.staff + (" (VẮNG)" if self.e.absent[x.staff] else "") for x in self.e.assignments if x.activity == k and x.end > self.e.now]
            rows.append(f"- {k}: cần {a.spec.staff_needed}, phân {', '.join(who) or 'chưa có ai'}")
        idle = [s.id for s in self.run.t.staff if not self.e.absent[s.id] and not any(x.staff == s.id and x.end > self.e.now for x in self.e.assignments)]
        return "Phân ca:\n" + "\n".join(rows) + f"\nChưa có ca nào: {', '.join(idle[:20]) or 'không có'}"

    def budget(self) -> str:
        b = self.e.budget_view()
        items = "; ".join(f"{i.id} {vnd(self.e.items[i.id])}{' (cắt được)' if i.cuttable else ''}" for i in self.run.t.budget.items)
        return (f"Ngân sách: hạn mức {vnd(b['cap'])}, nguồn tiền {vnd(b['funding'])}, cam kết {vnd(b['committed'])}, đã chi {vnd(b['spent'])}, "
                f"còn dùng được {vnd(b['available'])}\nHạng mục: {items or 'không có'}")

    def promotion(self) -> str:
        a = self.run.t.audience
        registered = sum(x.registered for x in self.e.bots)
        return (f"Khách: mục tiêu {a.target}, tệp tiềm năng {a.potential}, dự kiến {a.expected_registrations} đăng ký, {f'đã đăng ký {registered}' if registered else 'chưa mở đăng ký (đây là bình thường ở giai đoạn này)'}, "
                f"tỷ lệ đến giả định {a.show_rate:.0%}, giờ đến đông nhất {a.arrival_peak}")

    def metrics(self) -> str:
        m = summarize(self.e)
        keys = {"registered": "đăng ký", "checked_in": "đã vào cổng", "wait_mean_s": "chờ trung bình (giây)", "wait_p95_s": "chờ p95 (giây)", "max_queue": "hàng dài nhất",
                "abandoned": "bỏ hàng", "unmet": "không vào được phiên", "worst_delay_s": "trễ nhiều nhất (giây)", "guest_minutes_lost": "phút khách bị mất"}
        return "Chỉ số: " + "; ".join(f"{label} {m[k] if m[k] is not None else 'chưa có'}" for k, label in keys.items())

    def recent(self, last: int) -> str:
        shown = [e for e in self.run.journal.events if e["event_type"] in
                 ("INCIDENT_TRIGGERED", "INCIDENT_RESOLVED", "INCIDENT_UNRESOLVED", "ACTION_APPLIED", "ACTION_FAILED", "QC_REJECTED", "ACTIVITY_STARTED", "ACTIVITY_CANCELLED", "ACTIVITY_PAUSED")]
        return "\n".join(f"{e['event_id']} {self.run.t.label(e['sim_s'])} {e['event_type']}: "
                         f"{e['payload'].get('title') or e['payload'].get('label') or e['payload'].get('activity') or ''}" for e in shown[-last:]) or "Chưa có diễn biến"

    def for_role(self, role: str) -> str:
        owned = set(self.run.t.capabilities_of(role))
        parts = [self.schedule()]
        if "leadership" in owned:
            parts += [self.promotion(), self.metrics()]
        if "finance" in owned:
            parts.append(self.budget())
        if "staffing" in owned:
            parts.append(self.staffing())
        if owned & {"operations", "experience"}:
            parts += [self.stations(), self.venues()]
        if "promotion" in owned and "leadership" not in owned:
            parts.append(self.promotion())
        if "technical" in owned:
            parts.append(self.equipment())
        if "program" in owned:
            parts.append("Phụ thuộc: " + ("; ".join(f"{k} cần {', '.join(a.spec.depends_on)} xong trước" for k, a in self.e.acts.items() if a.spec.depends_on) or "không có")
                         + "\nPhiên có người dẫn chính: " + (", ".join(k + (" (ĐANG VẮNG)" if self.e.speaker_out[k] else "") for k, a in self.e.acts.items() if a.spec.has_speaker) or "không có"))
        if "analytics" in owned and "leadership" not in owned:
            parts.append(self.metrics())
        return "\n\n".join(p for p in parts if p)
