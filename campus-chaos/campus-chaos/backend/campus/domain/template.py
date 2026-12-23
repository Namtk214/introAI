"""Khuôn sự kiện: mọi thứ người dùng tùy chỉnh được đều nằm ở đây. Thuần dữ liệu, không I/O."""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

DAY = 86400
Capability = Literal[
    "leadership", "finance", "staffing", "operations", "program", "promotion", "technical", "experience", "analytics"
]
CAPABILITIES: dict[str, str] = {
    "leadership": "Phân công, duyệt đề xuất và chốt phương án",
    "finance": "Xem sổ chi, duyệt khoản chi, cắt giảm hạng mục",
    "staffing": "Xem lịch trực, điều người sang vị trí khác",
    "operations": "Mở thêm quầy, đổi phòng, đặt thêm đồ",
    "program": "Đổi giờ, hủy hoạt động, tìm diễn giả hoặc nghệ sĩ thay thế",
    "promotion": "Chạy quảng bá, gửi nhắc lịch cho khách",
    "technical": "Kiểm tra và khắc phục thiết bị",
    "experience": "Theo dõi thời gian chờ và nhu cầu chưa đáp ứng",
    "analytics": "Đọc chỉ số, nhật ký và viết nhận định",
}
REQUIRED_ROLES: dict[str, str] = {
    "director": "leadership", "finance": "finance", "hr": "staffing", "logistics": "operations",
}
SLUG = re.compile(r"^[a-z][a-z0-9_]{0,39}$")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def tod(value: str) -> int:
    """'13:05' -> số giây trong ngày."""
    hours, minutes = value.split(":")
    return int(hours) * 3600 + int(minutes) * 60


def clock(seconds: int) -> str:
    return f"{seconds // 3600 % 24:02d}:{seconds % 3600 // 60:02d}"


class Timed(Strict):
    @field_validator("start", "end", "open", "close", "arrival_peak", "time", check_fields=False)
    @classmethod
    def _time(cls, value: str) -> str:
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value):
            raise ValueError("giờ phải có dạng HH:MM")
        return value


class Named(Strict):
    id: str
    name: str = Field(min_length=1, max_length=80)

    @field_validator("id")
    @classmethod
    def _slug(cls, value: str) -> str:
        if not SLUG.fullmatch(value):
            raise ValueError("mã chỉ gồm chữ thường không dấu, số và gạch dưới, bắt đầu bằng chữ")
        return value


class Audience(Timed):
    potential: int = Field(2000, ge=1, le=10000)
    target: int = Field(200, ge=1, le=5000)
    expected_registrations: int = Field(300, ge=1, le=8000)
    show_rate: float = Field(0.75, ge=0, le=1)
    arrival_peak: str = "08:15"
    arrival_spread_min: float = Field(20, ge=0, le=240)
    patience_min: float = Field(30, ge=1, le=600)


class BudgetItem(Named):
    planned_vnd: int = Field(ge=0)
    cuttable: bool = False


class Budget(Strict):
    cap_vnd: int = Field(ge=0)
    items: list[BudgetItem] = Field(default_factory=list, max_length=80)


class Venue(Named):
    capacity: int = Field(ge=1, le=100000)


class Equipment(Named):
    venue: str
    spares: int = Field(0, ge=0, le=20)
    power_source: str | None = None
    repair_min: int = Field(20, ge=1, le=480)
    repair_cost_vnd: int = Field(0, ge=0)


class StaffMember(Named):
    team: str = Field("", max_length=60)
    skills: list[str] = Field(default_factory=list)


class Activity(Named, Timed):
    kind: Literal["queue", "session", "supply", "open_area"]
    start: str
    end: str
    venue: str
    appeal: float = Field(0.8, ge=0, le=1, description="Tỷ lệ khách đang có mặt muốn tham gia")
    staff: list[str] = Field(default_factory=list, description="Mã nhân sự được phân ca")
    staff_needed: int = Field(0, ge=0, le=100)
    skill: str | None = None
    equipment: list[str] = Field(default_factory=list)
    depends_on: list[str] = Field(default_factory=list)
    has_speaker: bool = False
    is_gate: bool = Field(False, description="Khách phải qua đây trước khi vào các khu khác")
    max_desks: int = Field(0, ge=0, le=50)
    service_seconds: int = Field(60, ge=1, le=3600)
    service_jitter: float = Field(0.3, ge=0, le=1)
    setup_seconds: int = Field(300, ge=0, le=7200)
    alert_threshold: int = Field(20, ge=1, le=5000)
    stock: int | None = Field(None, ge=0)
    unit_cost_vnd: int = Field(0, ge=0)

    @property
    def is_station(self) -> bool:
        return self.kind in ("queue", "supply")


class Department(Named):
    mission: str = Field("", max_length=600)
    style: str = Field("", max_length=400)
    capabilities: list[Capability] = Field(default_factory=list)


class Effect(Strict):
    type: Literal[
        "mark_staff_absent", "disable_equipment", "reduce_capacity", "close_venue", "speaker_absent", "delay_activity",
        "increase_cost", "decrease_budget", "arrival_surge", "delay_arrivals", "reduce_stock",
    ]
    target: str
    duration_min: int | None = Field(None, ge=1, le=1440)
    amount: int | None = Field(None, ge=1)


class Incident(Timed):
    id: str
    title: str = Field(max_length=120)
    day: int = Field(0, le=0)
    time: str
    effects: list[Effect] = Field(min_length=1, max_length=4)
    only_if_running: str | None = None


class Risk(Strict):
    """Rủi ro ngẫu nhiên cho lớp kiểm tra nhanh; xác suất là giả định của người dùng."""

    type: Literal["staff_absent", "equipment_failure", "speaker_late", "speaker_cancel", "rain", "supply_short", "funding_cut"]
    probability: float = Field(ge=0, le=1)


class Chaos(Strict):
    mode: Literal["adaptive", "fixed", "off"] = "adaptive"
    max_scenarios: int = Field(3, ge=0, le=10)
    max_effects: int = Field(2, ge=1, le=4)
    min_gap_min: int = Field(30, ge=0, le=600)


class Success(Strict):
    max_delay_min: int = Field(10, ge=0)
    max_wait_p95_min: int = Field(15, ge=0)
    min_attendance_ratio: float = Field(0.9, ge=0, le=2)
    max_unmet_ratio: float = Field(0.05, ge=0, le=1)


class AgentLimits(Strict):
    max_calls: int = Field(160, ge=20, le=600)
    concurrency: int = Field(3, ge=1, le=6)
    timeout_s: int = Field(90, ge=10, le=300)
    max_retries: int = Field(1, ge=0, le=3)
    max_turns_per_discussion: int = Field(14, ge=4, le=60)
    human_approval: bool = False


class EventTemplate(Timed, Named):
    description: str = Field("", max_length=800)
    source_note: str = Field("", max_length=600)
    prep_days: int = Field(14, ge=1, le=120)
    open: str
    close: str
    audience: Audience = Field(default_factory=Audience)
    budget: Budget
    venues: list[Venue] = Field(min_length=1, max_length=40)
    equipment: list[Equipment] = Field(default_factory=list, max_length=80)
    staff: list[StaffMember] = Field(min_length=1, max_length=300)
    activities: list[Activity] = Field(min_length=1, max_length=60)
    departments: list[Department] = Field(min_length=4, max_length=12)
    incidents: list[Incident] = Field(default_factory=list, max_length=40)
    risks: list[Risk] = Field(default_factory=list)
    chaos: Chaos = Field(default_factory=Chaos)
    success: Success = Field(default_factory=Success)
    agents: AgentLimits = Field(default_factory=AgentLimits)
    seed: int = Field(42, ge=0)

    @model_validator(mode="after")
    def _references(self) -> "EventTemplate":
        errors: list[str] = []
        for label, group in (("địa điểm", self.venues), ("thiết bị", self.equipment), ("nhân sự", self.staff),
                             ("hoạt động", self.activities), ("ban", self.departments), ("hạng mục chi", self.budget.items)):
            seen: set[str] = set()
            for item in group:
                if item.id in seen:
                    errors.append(f"Trùng mã {label}: {item.id}")
                seen.add(item.id)
        venues, gear, staff = ({x.id for x in g} for g in (self.venues, self.equipment, self.staff))
        acts = {a.id: a for a in self.activities}
        if tod(self.close) <= tod(self.open):
            errors.append("Giờ đóng cửa phải sau giờ mở cửa")
        for e in self.equipment:
            if e.venue not in venues:
                errors.append(f"Thiết bị {e.name}: không có địa điểm '{e.venue}'")
        for a in self.activities:
            if tod(a.end) <= tod(a.start):
                errors.append(f"{a.name}: giờ kết thúc phải sau giờ bắt đầu")
            if tod(a.start) < tod(self.open) or tod(a.end) > tod(self.close):
                errors.append(f"{a.name}: nằm ngoài giờ mở cửa {self.open}–{self.close}")
            if a.venue not in venues:
                errors.append(f"{a.name}: không có địa điểm '{a.venue}'")
            errors += [f"{a.name}: không có thiết bị '{x}'" for x in a.equipment if x not in gear]
            errors += [f"{a.name}: không có nhân sự '{x}'" for x in a.staff if x not in staff]
            errors += [f"{a.name}: phụ thuộc hoạt động không tồn tại '{x}'" for x in a.depends_on if x not in acts or x == a.id]
            if a.is_station and a.max_desks < max(1, len(a.staff)):
                errors.append(f"{a.name}: số quầy tối đa phải từ {max(1, len(a.staff))} trở lên")
            if a.is_gate and a.kind != "queue":
                errors.append(f"{a.name}: chỉ hoạt động xếp hàng mới làm cổng vào được")
            if a.kind == "supply" and a.stock is None:
                errors.append(f"{a.name}: cần nhập số lượng phát")
        if sum(a.is_gate for a in self.activities) > 1:
            errors.append("Chỉ được có một cổng vào")
        errors += [f"Vòng phụ thuộc quanh hoạt động '{x}'" for x in self._cycles(acts)]
        roles = {d.id: d for d in self.departments}
        for role, capability in REQUIRED_ROLES.items():
            if role not in roles:
                errors.append(f"Thiếu ban bắt buộc '{role}'")
            elif capability not in roles[role].capabilities:
                errors.append(f"Ban '{role}' phải giữ quyền '{capability}'")
        if roles.keys() & {"chaos", "bootstrap", "system"}:
            errors.append("Mã ban không được là chaos, bootstrap hoặc system")
        owned: dict[str, str] = {}
        for d in self.departments:
            for c in d.capabilities:
                if c in owned and owned[c] != d.id:
                    errors.append(f"Quyền '{c}' đang thuộc cả '{owned[c]}' và '{d.id}'; mỗi quyền chỉ một ban giữ")
                owned[c] = d.id
        if errors:
            raise ValueError("\n".join(errors))
        return self

    @staticmethod
    def _cycles(acts: dict[str, Activity]) -> set[str]:
        done: set[str] = set()
        bad: set[str] = set()

        def visit(node: str, trail: tuple[str, ...]) -> None:
            if node in trail:
                bad.add(node)
                return
            if node in done or node not in acts:
                return
            for parent in acts[node].depends_on:
                visit(parent, (*trail, node))
            done.add(node)

        for key in acts:
            visit(key, ())
        return bad

    # Mốc thời gian: sim_s = 0 là giờ mở cửa của ngày D-prep_days.
    @property
    def d0(self) -> int:
        return self.prep_days * DAY

    def sim(self, day: int, time: str) -> int:
        return (self.prep_days + day) * DAY + tod(time) - tod(self.open)

    def label(self, sim_s: int) -> str:
        absolute = sim_s + tod(self.open)
        day = absolute // DAY - self.prep_days
        return f"{'D0' if day == 0 else f'D{day:+d}'.replace('-', '−')} {clock(absolute % DAY)}"

    def owner(self, capability: str) -> str:
        """Quyền chưa ai giữ thì Director giữ."""
        return next((d.id for d in self.departments if capability in d.capabilities), "director")

    def capabilities_of(self, role: str) -> list[str]:
        return [c for c in CAPABILITIES if self.owner(c) == role]


def lint_plan(t: EventTemplate) -> list[dict[str, str]]:
    """Lỗi nhìn thấy ngay trên giấy, chưa cần mô phỏng."""
    found: list[dict[str, str]] = []

    def warn(level: str, text: str, where: str) -> None:
        found.append({"level": level, "text": text, "where": where})

    acts = sorted(t.activities, key=lambda a: a.start)
    names = {s.id: s.name for s in t.staff}
    for i, a in enumerate(acts):
        for b in acts[i + 1:]:
            if tod(b.start) >= tod(a.end):
                continue
            for person in sorted(set(a.staff) & set(b.staff)):
                warn("error", f"{names[person]} bị xếp cùng lúc ở {a.name} và {b.name}", person)
            if a.venue == b.venue and a.kind == b.kind == "session":
                warn("error", f"{a.name} và {b.name} trùng giờ trong cùng địa điểm", a.venue)
    skills = {s.id: set(s.skills) for s in t.staff}
    capacity = {v.id: v.capacity for v in t.venues}
    guests = min(t.audience.expected_registrations, t.audience.potential) * t.audience.show_rate
    for a in acts:
        need = a.staff_needed if not a.is_station else max(a.staff_needed, 1)
        if len(a.staff) < need:
            warn("warning", f"{a.name} cần {need} người nhưng mới xếp {len(a.staff)}", a.id)
        for person in a.staff:
            if a.skill and a.skill not in skills[person]:
                warn("warning", f"{names[person]} chưa có kỹ năng '{a.skill}' cho {a.name}", person)
        if a.kind == "session" and guests * a.appeal > capacity[a.venue]:
            warn("warning", f"{a.name}: dự kiến khoảng {guests * a.appeal:.0f} người, địa điểm chứa {capacity[a.venue]}", a.id)
        if a.kind == "supply" and a.stock is not None and guests * a.appeal > a.stock:
            warn("warning", f"{a.name}: dự kiến cần {guests * a.appeal:.0f} phần, mới có {a.stock}", a.id)
        if a.is_gate and a.staff:
            sessions = [x for x in acts if x.kind == "session"]
            if sessions:
                window = tod(sessions[0].start) - tod(a.start)
                able = len(a.staff) * max(window, 0) / a.service_seconds
                if able < guests * 0.9:
                    warn("warning", f"{a.name}: {len(a.staff)} quầy phục vụ tối đa khoảng {able:.0f} khách trước "
                                    f"{sessions[0].name}, trong khi dự kiến có {guests:.0f} khách", a.id)
    planned = sum(i.planned_vnd for i in t.budget.items)
    if planned > t.budget.cap_vnd:
        warn("error", f"Dự chi {planned:,} đ vượt hạn mức {t.budget.cap_vnd:,} đ".replace(",", "."), "budget")
    if guests < t.audience.target * 0.9:
        warn("warning", f"Với tỷ lệ đến {t.audience.show_rate:.0%}, chỉ kỳ vọng {guests:.0f} khách so với mục tiêu {t.audience.target}", "audience")
    for capability in CAPABILITIES:
        if not any(capability in d.capabilities for d in t.departments):
            warn("info", f"Chưa ban nào giữ quyền '{CAPABILITIES[capability].lower()}', Director sẽ kiêm", capability)
    return found
