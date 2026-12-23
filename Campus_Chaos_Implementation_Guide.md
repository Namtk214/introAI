# Campus Chaos Simulator · Đặc tả triển khai end-to-end

> **Nhiệm vụ cho coding agent**  
> Hãy trực tiếp xây dựng ứng dụng hoàn chỉnh trong repo, kết nối backend, OpenHarness, mô phỏng, UI và báo cáo, chạy thử từ trình duyệt rồi sửa các lỗi tìm được. Bàn giao mã chạy được, cấu hình mẫu, hướng dẫn khởi động và kết quả kiểm thử thực tế trong cùng một lần triển khai. Đừng dừng ở kế hoạch, khung mã hay giao diện phát lại dữ liệu mẫu.

**Trải nghiệm bắt buộc.** Khi ứng dụng đã có cấu hình model hợp lệ, mở trang với brief điền sẵn rồi bấm **Bắt đầu mô phỏng** đúng một lần. Phiên gốc của OpenHarness tự gọi công cụ tạo đúng **10 subagent** gồm **9 Organizer** (Director và 8 trưởng ban) cùng **1 Chaos Agent**. Director nhận brief và phân công ngay khi đủ đội hình. Các trưởng ban tự gửi câu hỏi và phản hồi lẫn nhau ngay khi lập kế hoạch. Người xem đọc được lời thoại trên đồ thị trong lúc chạy, theo dõi tác động của quyết định và mở báo cáo khi kết thúc.

**Ràng buộc xuyên suốt.** Dùng [HKUDS/OpenHarness](https://github.com/HKUDS/OpenHarness) thực sự trong vòng gọi model. Toàn ứng dụng dùng một model duy nhất và nhiều phiên hội thoại độc lập. Mọi dữ liệu của lượt chạy nằm trong tệp JSONL, JSON và YAML. Không cài dịch vụ cơ sở dữ liệu. Mọi số liệu minh họa dưới đây là giả định hoặc đáp án của bài kiểm thử.

## Mục lục

1. [Luồng sản phẩm từ một lần bấm](#01-scope)
2. [Kiến trúc ứng dụng và OpenHarness](#02-architecture)
3. [Tổ chức mã nguồn và cấu hình](#03-setup)
4. [Lưu hội thoại và trạng thái bằng tệp](#04-data)
5. [Một model tự tạo phiên và tổ chức thảo luận](#05-agents)
6. [Mô phỏng người tham dự và sự kiện](#06-engine)
7. [Phê duyệt, QC và xử lý sự cố](#07-qc)
8. [Agent Arena và hội thoại trực tiếp](#08-arena)
9. [API, truyền sự kiện và phát lại](#09-api)
10. [Báo cáo và so sánh phương án](#10-report)
11. [Bài kiểm thử xuyên suốt có đáp án](#11-example)

<a id="01-scope"></a>

## 1. Luồng sản phẩm từ một lần bấm

### 1.1. Người dùng thấy gì?

| Thời điểm | Hành vi ứng dụng |
|---|---|
| Trước khi chạy | Có sẵn mẫu DevFest hợp lệ và lựa chọn workshop. Cho sửa mục tiêu, số khách kỳ vọng, kinh phí, phòng, thiết bị, nhân sự, lịch, seed và kịch bản. Hiện các giả định ngay trên biểu mẫu. |
| Bấm **Bắt đầu mô phỏng** | Gửi một yêu cầu tạo và chạy. Tự mở Agent Arena, kết nối luồng sự kiện và hiển thị tiến trình khởi tạo. Không yêu cầu nhập prompt, bấm từng node, mở cửa sổ terminal hay kích hoạt sự cố. |
| OpenHarness tạo các phiên con | Thanh trạng thái hiển thị số phiên đã tạo trên tổng số 10. Mỗi subagent có một node. Xem được Director giao nhiệm vụ gì và ban nào đã bắt đầu làm việc. |
| Các ban phối hợp | Hiện câu hỏi ngay cạnh ban gửi, mũi tên tới ban nhận, toàn văn trong khung chat. Câu trả lời hiện ở node bên kia và cùng chủ đề. Có thể xem chi tiết bằng cách chọn node, cạnh hoặc quyết định. |
| Chuẩn bị và vận hành | Theo dõi chiến dịch, đăng ký, khách đến, phân ca, hội trường, hoạt động, hàng đợi, sự cố và ngân sách. Có thể tạm dừng, chạy từng bước hoặc đưa thêm sự cố vào. |
| Kết thúc | Tự tạo báo cáo HTML và Markdown. Chọn một KPI để xem lại sự kiện, hành động và đoạn chat liên quan. Cho phép so sánh hai lần chạy. |

Mẫu mặc định có đủ nguồn lực để hoàn tất nếu các ban làm theo quy tắc, không yêu cầu duyệt thủ công thường lệ. Nếu đề xuất vượt quyền, thử phương án hợp lệ trong hạn mức. Khi thực sự cần người quyết định, hiển thị rõ lý do và lựa chọn. Không tự nâng ngân sách để ép mô phỏng chạy hết.

### 1.2. Một tình huống minh họa

Ngay khi lập kế hoạch, Marketing có thể hỏi Logistics về khả năng tiếp nhận khách trong 30 phút đầu. Logistics đọc số quầy và thời gian phục vụ, tính công suất lý thuyết của hai quầy ở mức 60 giây mỗi khách là 60 khách trong 30 phút nếu hai quầy luôn bận. HR có thể đề xuất thêm người. Finance kiểm tra chi phí. Director chốt lịch và ghi căn cứ.

Nội dung cụ thể do từng phiên tự tạo từ dữ liệu khi chạy. Nếu đổi số quầy, câu trả lời phải dựa trên số mới. Không đưa đoạn minh họa vào mã như hội thoại phát sẵn. Số khách thực sự đến và thời gian chờ do mô phỏng tính.

<a id="02-architecture"></a>

## 2. Kiến trúc ứng dụng và OpenHarness

```mermaid
flowchart TD
  UI["React · Agent Arena"] -->|HTTP| API["FastAPI · Run Manager"]
  API --> P["Phiên gốc OpenHarness"]
  P -->|spawn_session| X["CampusSessionExecutor"]
  X --> L["9 Organizer gồm cả Director"]
  X --> C["1 Chaos Agent"]
  P <--> Q["OpenHarness · run_query"]
  C <--> Q
  L <--> Q
  Q <--> M["Một model dùng chung"]
  L <--> B["Hộp thư và nhiệm vụ"]
  B -->|Đánh thức phiên| X
  B --> G["Đề xuất và kiểm tra QC"]
  G --> E["Mô phỏng sự kiện"]
  C -->|propose_scenario| I["Kiểm tra và đặt lịch sự cố"]
  I --> E
  E -->|Quan sát đã lọc| C
  I --> J
  E -->|Quan sát mới| B
  E --> J["Nhật ký JSONL"]
  B --> J
  X --> J
  G --> J
  J --> S["SSE và phát lại"]
  J --> R["KPI và báo cáo"]
  S --> UI
  R --> UI
```

- **Phiên gốc** chỉ tạo đủ các phiên con rồi ngừng gọi model. **Run Manager** là mã Python quản lý vòng đời, thời gian và tài nguyên. Hai thành phần này không tham gia họp.
- **Director** là một trong 9 Organizer. Director có quyền phân công và xử lý bất đồng dù có cùng phiên cha với các trưởng ban. **Chaos** có cùng phiên cha nhưng dùng bộ công cụ và vùng dữ liệu riêng.
- **OpenHarness** thực thi các lượt model và công cụ. **CampusSessionExecutor** là lớp tích hợp cần viết cho ứng dụng, chịu trách nhiệm gắn danh tính, lịch sử, hộp thư, hàng đợi và quyền vào từng phiên.
- **Engine** tính hành vi người dự và tác động của quyết định. **QC** (Quality Control, kiểm tra tính hợp lệ) kiểm tra nguồn lực, lịch, quyền duyệt và giới hạn trước khi Engine áp dụng hành động.
- **Nhật ký** là nguồn dữ liệu chung cho UI, khôi phục và báo cáo. Hai node cùng hoạt động chưa đủ để vẽ một đường hội thoại. Cần có sự kiện gửi tin hợp lệ.

### 2.1. Dùng phần nào trong mã nguồn OpenHarness?

| Mã nguồn cần đọc | Cách tích hợp |
|---|---|
| [engine/query.py](https://github.com/HKUDS/OpenHarness/blob/main/src/openharness/engine/query.py) và [engine/messages.py](https://github.com/HKUDS/OpenHarness/blob/main/src/openharness/engine/messages.py) | Dùng `QueryContext`, `run_query` và danh sách `ConversationMessage` riêng cho từng phiên. Đọc sự kiện trong lúc vòng gọi đang chạy. |
| [api/client.py](https://github.com/HKUDS/OpenHarness/blob/main/src/openharness/api/client.py) | Bọc client tương thích `SupportsStreamingMessages` để kiểm tra model thực tế và ghi nhận từng yêu cầu tới nhà cung cấp. |
| [tools/base.py](https://github.com/HKUDS/OpenHarness/blob/main/src/openharness/tools/base.py) | Viết công cụ nghiệp vụ kế thừa `BaseTool`, khai báo đầu vào Pydantic và đăng ký vào `ToolRegistry` riêng từng phiên. |
| [swarm/types.py](https://github.com/HKUDS/OpenHarness/blob/main/src/openharness/swarm/types.py) | Tham khảo `TeammateSpawnConfig` và giao diện `TeammateExecutor` cho các thao tác tạo phiên, chuyển tin và dừng phiên. |
| [tools/agent_tool.py](https://github.com/HKUDS/OpenHarness/blob/main/src/openharness/tools/agent_tool.py) và [tools/send_message_tool.py](https://github.com/HKUDS/OpenHarness/blob/main/src/openharness/tools/send_message_tool.py) | Đọc luồng tạo đồng đội và định tuyến. Nhánh subprocess có chỗ dùng `parent_session_id="main"` và gửi dưới tên `coordinator`. Ứng dụng cần ghi đúng phiên cha và ban gửi thật. |
| [swarm/in_process.py](https://github.com/HKUDS/OpenHarness/blob/main/src/openharness/swarm/in_process.py) | Nhánh thiếu `query_context` có thể chạy stub. Mỗi phiên cần thực sự đi qua `run_query` với client đã cấu hình. |

**Quyết định tích hợp.** Dùng các phiên logic trong cùng tiến trình Python. Viết hai công cụ riêng `spawn_session` và `send_message` ở lớp ứng dụng. Tên và chữ ký bên dưới là hợp đồng của Campus Chaos. Không đăng ký đồng thời công cụ trùng tên của upstream. Không cần sửa mã nguồn OpenHarness hoặc khởi chạy một CLI cho từng ban.

<a id="03-setup"></a>

## 3. Tổ chức mã nguồn và cấu hình

### 3.1. Phân tách module

| Đường dẫn đề xuất | Trách nhiệm và tệp chính |
|---|---|
| `vendor/OpenHarness/` | Mã nguồn GitHub dùng làm dependency Python. Có thể dùng submodule để clone lại được. |
| `domain/` | Các kiểu dữ liệu Pydantic cho brief, session, event, action và quan sát. |
| `runtime/` | `openharness_adapter.py`, `session_executor.py`, `tools.py`, `mailbox.py`, `scheduler.py`, `context.py`, `task_board.py`. |
| `runtime/agents/` | Mỗi vai trò có một tệp hướng dẫn và danh sách công cụ được phép gọi. |
| `simulation/` | Đồng hồ, hàng đợi sự kiện, bot, phòng, lịch, nhân sự, thiết bị, tài chính |
| `incidents/` | `catalog.yaml`, `triggers.py`, `effects.py`, `scenario_validator.py`, kịch bản thực nghiệm |
| `validation/` | `gateway.py`, quyền, kiểm tra nguồn lực và quy tắc bắt buộc |
| `storage/` | `journal.py`, `projections.py`, `snapshots.py`, `recovery.py` và chỉ mục trong bộ nhớ. |
| `backend/` | `main.py`, `run_manager.py`, routes, SSE và xử lý lệnh người dùng |
| `frontend/src/` | `pages/`, `components/arena/`, `stores/`, `api/`, `hooks/`, kiểu dữ liệu sinh từ schema |
| `reporting/` | `metrics.py`, `generator.py`, mẫu Jinja2 và liên kết truy vết |
| `configs/`, `tests/` | Cấu hình workshop, DevFest, fixtures, unit, integration, scenario, E2E |
| `runs/` | Dữ liệu sinh ra theo lượt chạy. Loại khỏi Git cùng `.env` và khóa truy cập. |

### 3.2. Môi trường chạy

Trong repo mới, có thể cài trực tiếp từ nguồn như sau. Nếu repo đã có frontend hoặc môi trường Python thì tích hợp vào cấu trúc đang có, tránh ghi đè.

```bash
git submodule add https://github.com/HKUDS/OpenHarness.git vendor/OpenHarness
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ./vendor/OpenHarness
python -m pip install fastapi "uvicorn[standard]" pydantic pyyaml jinja2 pytest pytest-asyncio httpx
npm create vite@latest frontend -- --template react-ts
npm --prefix frontend install
npm --prefix frontend install @xyflow/react zustand recharts
npm --prefix frontend install -D vitest @testing-library/react @playwright/test
(cd frontend && npx playwright install chromium)
```

Cung cấp `.env.example` cho backend. Dùng một client hỗ trợ gọi công cụ và streaming. Ví dụ với endpoint tương thích Messages, tạo `AnthropicApiClient(api_key=..., base_url=...)` từ OpenHarness. Đọc tên model ở đúng một nơi. Chuyển chuỗi URL trống thành `None` nếu dùng địa chỉ mặc định.

```dotenv
MODEL_ID=
MODEL_API_KEY=
MODEL_BASE_URL=
RUNS_DIR=./runs
```

Viết lệnh `make dev` khởi động FastAPI một worker và Vite với proxy `/api` tới backend, tắt buffering cho SSE. Tự nạp cấu hình backend. README phải có cách clone kèm submodule, cài dependency, cấu hình model, mở UI, chạy test và đọc thư mục kết quả. Sau khi dịch vụ đã bật, mọi lần mô phỏng đều bắt đầu từ nút trên web. Không yêu cầu chạy thêm worker hay lệnh để gọi các ban.

### 3.3. Cấu hình mẫu dùng ngay trên UI

```yaml
event:
  name: Campus DevFest
  timezone: Asia/Ho_Chi_Minh
  preparation_days: 14
  open: "08:00"
  close: "16:00"
  target_attendees: 220
  potential_audience: 2000
  budget_cap_vnd: 18000000
  venues:
    - {id: hall, total_capacity: 250}
    - {id: room_a, total_capacity: 120}
    - {id: room_b, total_capacity: 120}
  volunteers: 12
  checkin_desks: 3
  initial_open_desks: 2
  activities: [checkin, keynote, workshops, lunch, networking, closing]
simulation:
  seed: 42
  service_seconds: 60
  desk_setup_seconds: 300
  queue_alert_threshold: 20
  scenario: volunteer_absent
agents:
  root_role: bootstrap
  organizer_roles: [director, program, marketing, logistics, finance, hr, technical, experience, analytics]
  chaos_role: chaos
  max_concurrent_queries: 3
  max_rounds_per_discussion: 3
  max_calls_per_run: 160
  timeout_seconds: 90
  max_retries: 1
chaos:
  mode: adaptive
  max_scenarios_per_run: 3
  max_effects_per_scenario: 2
  min_gap_sim_minutes: 30
```

Các ngưỡng này phục vụ phát triển. Tách `target_attendees` khỏi lượng người đến và số được tiếp nhận. Nếu sức chứa bao gồm nhân sự và diễn giả, phải tính tất cả người có mặt trong phòng. Kiểm tra cấu hình trùng ID, giờ đóng trước giờ mở, số quầy mở vượt thiết bị có sẵn và thiếu điều kiện bắt buộc trước khi chạy.

Kèm sẵn dữ liệu về đơn giá, ca trực, diễn giả, kỹ năng, thiết bị, thời gian di chuyển, lịch hoạt động và tham số hành vi trong `configs/`. Chuẩn hóa `vol-01` đến `vol-12` và `desk-01` đến `desk-03` cho mẫu trên. Phân `vol-02` vào quầy thứ hai và để trống một nhân sự có khả năng thay ca. Lưu cấu hình đã hợp nhất để có thể mở lại đúng đầu vào. Nếu hỗ trợ nhập brief tự do, dùng cùng `MODEL_ID` hoặc bộ phân tích theo quy tắc.

<a id="04-data"></a>

## 4. Lưu hội thoại và trạng thái bằng tệp

### 4.1. Thư mục của một lượt chạy

Mỗi lần chạy có một thư mục `runs/<run_id>/`. Chỉ backend tạo ID và giải quyết đường dẫn. Người dùng có thể mở `chat.jsonl` bằng trình soạn thảo để đọc toàn bộ cuộc trao đổi theo thứ tự.

| Tệp trong thư mục | Nội dung và cách ghi |
|---|---|
| `brief.yaml`, `config.yaml` | Brief, lịch, seed, kịch bản, tham số hành vi và giới hạn đã chuẩn hóa. Loại bỏ thông tin xác thực. |
| `events.jsonl` | Nguồn dữ liệu chuẩn. Mỗi dòng UTF-8 là một event JSON hoàn chỉnh có `seq`. Chỉ ghi nối tiếp. |
| `chat.jsonl` | Trích từng `MESSAGE_SENT` từ nhật ký theo thứ tự. Một dòng cho một tin, gồm người gửi, người nhận, phiên, nội dung, thời gian, chủ đề và ID trả lời. Có thể tạo lại từ đầu. |
| `sessions/<session_id>.json` | Vai trò, phiên cha, nhiệm vụ, trạng thái, lịch sử trao đổi được phép lưu, hộp thư, các lượt đã xử lý và con trỏ nhật ký. Không lưu suy luận riêng của model. |
| `snapshots/<seq>.json` | Trạng thái mô phỏng, hàng đợi tương lai, tham số lấy mẫu, lịch giữ chỗ, đề xuất, mailbox, task và con trỏ khôi phục tại một điểm an toàn. |
| `state.json`, `metrics.json` | Trạng thái công khai mới nhất và KPI có bằng chứng. |
| `report.html`, `report.md` | Báo cáo đã kết xuất, liên kết ngược tới timeline. |

### 4.2. Quy tắc ghi và khôi phục

- Khóa định danh theo `run_id`. Trong một run, `seq` tăng liên tục từ 1. `event_id` là duy nhất. `world_seq` là `seq` gần nhất đã thay đổi thế giới. Chat thuần túy không làm cũ một đề xuất đang chờ.
- Thời gian nghiệp vụ là số giây nguyên `sim_s` từ mốc bắt đầu chuẩn bị. Hiển thị dưới dạng D−7, D0 08:25 theo múi giờ sự kiện. `recorded_at` là thời gian hệ thống UTC. Tốc độ phát lại chỉ thay đổi cách trình bày.
- Tiền là số nguyên VNĐ. Khoảng thời gian tài nguyên dùng quy ước `[start, end)`. Hai ca nối tiếp có thể dùng cùng một người.
- `discussion_id` nhóm cả cuộc họp. `reply_to` trỏ tới tin được trả lời. `causation_id` trỏ tới event cha trực tiếp, hỗ trợ truy ngược từ kết quả về quyết định.
- Kiểm tra schema bằng Pydantic, cấm trường lạ trong các công cụ có tác động. Sinh kiểu TypeScript từ cùng hợp đồng dữ liệu.
- Một tác vụ duy nhất ghi cho mỗi run. Tuần tự hóa việc kiểm tra, cấp `seq` và ghi sự kiện. Mỗi thay đổi cần áp dụng cùng nhau phải nằm trong một bản ghi chứa đủ dữ liệu để tái tạo tác động. Ghi xong dòng, flush và đồng bộ xuống đĩa trước khi xác nhận, cập nhật bộ nhớ, đánh thức người nhận và phát SSE. Không giữ khóa trong lúc gọi model.
- Nếu ghi nhật ký thất bại, dừng nhận lệnh mới và báo lỗi. Nếu chỉ ghi `chat.jsonl` thất bại, dựng lại tệp này từ nhật ký. Không gửi lại tin nhắn để sửa tệp. Với JSON hoặc YAML, ghi tệp tạm cùng thư mục rồi thay thế nguyên tử.
- Sau mỗi 100 event hoặc khi tạm dừng, lấy snapshot tại ranh giới an toàn. Khi khởi động lại, nạp snapshot rồi đọc phần nhật ký còn thiếu. Nếu dòng cuối bị ghi dở, sao lưu phần lỗi và khôi phục tới dòng hoàn chỉnh cuối cùng. Nếu lỗi ở giữa, báo vị trí và dừng khôi phục tự động.
- Khôi phục cả chỉ mục idempotency, phiên, tin chưa xử lý và các action đang chờ. Lượt model bị ngắt cần đối chiếu mã gọi công cụ đã ghi trước khi thử lại. Dựng lại ngữ cảnh từ nhiệm vụ, thông điệp và kết quả công cụ hợp lệ. Không đưa vào lịch sử một cặp gọi công cụ và kết quả bị thiếu một nửa.

### 4.3. Một sự kiện hội thoại mẫu

```json
{
  "run_id": "run-001",
  "seq": 128,
  "event_id": "evt-128",
  "event_type": "MESSAGE_SENT",
  "sim_s": 1211100,
  "recorded_at": "2026-12-15T02:00:00Z",
  "source": "logistics",
  "target": "hr",
  "session_id": "s-logistics",
  "target_session_id": "s-hr",
  "turn_id": "turn-018",
  "invocation_id": "call-031",
  "tool_call_id": "tool-077",
  "discussion_id": "disc-003",
  "task_id": "task-012",
  "causation_id": "evt-127",
  "payload": {
    "message_id": "msg-024",
    "kind": "REQUEST",
    "reply_to": null,
    "content": "Có 24 khách đang chờ. HR còn ai có thể sang mở thêm một quầy trong 5 phút tới không?"
  }
}
```

Với mốc 08:00 ngày D−14, `sim_s = 14 × 86400 + 25 × 60` tương ứng 08:25 ngày D0. UI lấy trực tiếp `payload.content` và ánh xạ ID sang tên hiển thị. Không dùng event trạng thái để suy diễn câu nói.

Khi HR trả lời, tạo `message_id` mới, đảo hai phiên, giữ `discussion_id`, đặt `payload.reply_to="msg-024"` và `kind="RESPONSE"`. Lưu toàn bộ nội dung tin trả lời. `MESSAGE_RECEIVED` xác nhận việc đưa tin vào ngữ cảnh phiên đích, không tạo thêm dòng chat.

<a id="05-agents"></a>

## 5. Một model tự tạo phiên và tổ chức thảo luận

### 5.1. Ai tạo agent và ai thực sự chạy?

Backend khởi tạo một phiên gốc kỹ thuật `bootstrap` bằng OpenHarness. Phiên này nhận brief đã lọc, danh sách vai trò và công cụ `spawn_session(role, objective, initial_task)`. Model tự gọi công cụ cho từng vai trò. Backend xác thực và thực thi lệnh. Tất cả các phiên con có cùng `parent_session_id` trỏ về phiên gốc.

| Nhóm | Số phiên | Trách nhiệm |
|---|---:|---|
| `bootstrap` | 1 phiên gốc | Tạo đội hình. Chỉ hiện tiến độ trên thanh trạng thái, không tạo node. |
| Organizer | 9 phiên con | Director điều hành. Program, Marketing, Logistics, Finance, HR, Technical, Experience và Analytics thực hiện nghiệp vụ. |
| Chaos | 1 phiên con | Đọc trạng thái cho phép, đề xuất tình huống qua Engine. Không tham gia chat của ban tổ chức. |

**Cách đếm.** Một lượt chạy có 11 ID phiên, 10 subagent và 10 node trên đồ thị. Cả 10 phiên con được tạo trong lượt chạy, không có ban nào được khởi tạo sẵn khi bật server. Không phiên con nào được tạo thêm agent. Chỉ dẫn ban đầu của `bootstrap` mô tả nhiệm vụ theo vai trò. Director quyết định công việc và người phối hợp sau khi nhận bàn giao.

**Một model có thể được gọi nhiều lần.** Mọi phiên dùng chung một `MODEL_ID` và cấu hình nhà cung cấp. Mỗi phiên có một `session_id`, lịch sử, hàng thư, prompt vai trò, bộ công cụ và khóa xử lý riêng. Không tải một bản model cho từng ban. Không cho công cụ nhận tham số đổi model, lệnh shell, thư mục chạy hoặc danh tính phiên cha. Không dùng model phụ cho phân loại, tóm tắt, xử lý lỗi hoặc viết báo cáo.

```mermaid
sequenceDiagram
  participant P as Phiên gốc
  participant B as Run Manager
  participant D as Director
  participant A as Ban A
  participant C as Ban B
  B->>P: Bắt đầu với brief đã lọc
  loop Mỗi vai trò trong 10 phiên con
    P->>B: spawn_session
    B-->>P: ID phiên đã tạo
  end
  B->>B: Xác nhận đủ 9 Organizer và 1 Chaos
  B->>D: Giao brief và danh sách Organizer
  D->>B: Phân công phối hợp đầu tiên
  B->>A: Mở lượt làm việc
  A->>B: send_message tới ban B
  B->>C: Chuyển tin và mở lượt trả lời
  C->>B: send_message kèm reply_to
  B->>A: Chuyển phản hồi
  B-->>D: Gửi kết quả phối hợp
```

### 5.2. Hợp đồng thực thi phiên

1. Tạo `QueryContext` cho phiên `bootstrap` và đăng ký `spawn_session` riêng cho phiên này. Bắt đầu với `ConversationMessage.from_user_text(...)` chứa brief đã chuẩn hóa và danh sách 10 vai trò. Ghi `ROOT_STARTED` riêng cho phiên gốc. Mọi phiên dùng registry trống rồi đăng ký đúng công cụ được phép. Hạn chế công cụ trong mã phía server.
2. Handler lấy `parent_session_id` từ phiên đang gọi, kiểm tra vai trò trong danh sách, cấp `session_id` và ghi `SESSION_SPAWNED` kèm `tool_call_id`, nhiệm vụ, model và phiên cha. Khóa theo `(run_id, role)`. Lệnh thử lại giống hệt trả về ID cũ. Nếu cùng vai trò đã tồn tại nhưng yêu cầu khác nội dung, trả lỗi trùng vai trò. Director có thể thay đổi phân công qua `assign_task`.
3. Trả ID cho phiên gốc ngay khi đăng ký xong, không đợi phiên con chạy. Cho phép model gọi nhiều tool trong cùng lượt. Nếu còn thiếu, gửi lại danh sách thiếu cho phiên gốc trong giới hạn thử lại. Hết hạn thì ghi `BOOTSTRAP_FAILED` và dừng. Khi tập vai trò khớp chính xác, ghi `TEAM_READY` một lần, khóa quyền spawn, đưa phiên gốc về nghỉ và kích hoạt Director. Khi khôi phục, đọc lại các ID đã đăng ký để tránh tạo lại đội hình hoặc giao việc hai lần.
4. Mỗi task hoặc thư mới đánh thức phiên liên quan. Hàng đợi sẵn sàng tránh xếp trùng. Mỗi phiên chỉ có một lượt đang chạy, tối đa ba lượt đồng thời trong cấu hình mẫu. Khi cần phản hồi, kết thúc lượt hiện tại và trả suất chạy về bộ điều phối. Thư đến khi phiên bận sẽ được xử lý ở lượt sau.
5. Wrapper quanh `stream_message(request)` xác nhận `request.model == MODEL_ID` trước khi gửi, gắn `invocation_id` riêng cho mỗi lần gọi và ghi thời gian, trạng thái, số token nếu có. Ghi mã yêu cầu nhà cung cấp khi có. Một lượt `run_query` có thể gọi model nhiều lần. Bộ đếm chi phí phải tính cả các lần thử lại. Nếu phát hiện định tuyến sang model khác thì báo lỗi.
6. Khi hết nhiệm vụ, phiên ngủ trong cùng run và giữ lịch sử. Chỉ đóng sau khi Analytics đã tổng hợp báo cáo, hoặc khi dừng hay lỗi không thể phục hồi. Chặn kết quả đến muộn từ phiên đã đóng.

Mã giả cho một lượt. Các hàm như `client_for` và `record_runtime_event` do ứng dụng cung cấp. Tạo một context riêng cho phiên và tái sử dụng lịch sử đã được `run_query` cập nhật.

```python
from openharness.engine.messages import ConversationMessage
from openharness.engine.query import QueryContext, run_query

async def run_turn(run, session, observation):
    async with session.lock, run.query_slots:
        ctx = QueryContext(
            api_client=run.client_for(session),
            model=run.model_id,
            system_prompt=session.instructions,
            tool_registry=session.registry,
            permission_checker=session.permission_checker,
            cwd=run.workdir,
            max_tokens=run.max_output_tokens,
            max_turns=run.turn_limit,
        )
        session.history.append(ConversationMessage.from_user_text(observation))
        async for event, usage in run_query(ctx, session.history):
            await run.record_runtime_event(session, event, usage)
```

Gắn `session_id` và `turn_id` trong handler khi thực thi. Ánh xạ tool call thực tế sang invocation đã sinh ra nó. Phân biệt lỗi trả qua stream với ngoại lệ Python. Hạn chế kích thước context bằng cách chọn tin, task và quan sát liên quan. Bảo toàn cặp tool call và tool result. Không phát trực tiếp luồng token nội bộ ra trình duyệt.

**Theo dõi đúng lời gọi khi nhiều công cụ chạy đồng thời.** Trong mỗi handler, tạo mã ứng dụng `tool_call_id` và trả lại mã này trong `ToolResult.metadata`. Gắn cùng mã vào event nghiệp vụ được lưu trước khi handler trả về. Đối chiếu với `ToolExecutionCompleted.metadata` và cặp tool use, tool result trong lịch sử nếu cần ID gốc của nhà cung cấp. Tránh suy ra người gửi từ tên công cụ, biến toàn cục hay thứ tự hoàn tất. Một lượt có thể gọi nhiều công cụ trùng tên.

### 5.3. Vai trò và quyền

| Vai trò | Quan sát chính | Công cụ hoặc đề xuất | Đầu ra cần lưu |
|---|---|---|---|
| Director | Mục tiêu, xung đột, đề xuất | `assign_task`, `review_proposal` | Phương án được chọn, lý do và người chịu trách nhiệm |
| Program | Lịch, diễn giả, phiên phụ thuộc | `propose_reschedule` | Lịch cũ/mới và các ban cần báo |
| Marketing | Lượt tiếp cận, đăng ký, xác nhận | `propose_campaign`, `propose_reminder` | Đối tượng, kênh, chi phí, thời gian |
| Logistics | Quầy, phòng, hàng đợi, vật tư | `propose_open_desk`, `propose_room` | Vị trí, người, thiết bị và thời lượng |
| Finance | Sổ chi, cam kết, hạn mức | `review_expense` | Chi phí và ý kiến duyệt ngân sách |
| HR | Lịch trực, kỹ năng, vắng mặt | `get_available_staff`, `propose_shift` | ID người, vị trí cũ/mới, khoảng giờ |
| Technical | Mạng và thiết bị | `check_equipment`, `propose_repair` | Giải pháp và thời điểm có thể phục hồi |
| Experience | Thời gian chờ, nhu cầu, sức chứa | `get_queue_stats`, `raise_concern` | Nhóm chịu ảnh hưởng, đề nghị điều chỉnh |
| Analytics | Chỉ số và nhật ký đã công bố | `read_metrics`, `read_events` | Nhận định kèm mã bằng chứng |
| Chaos | Kế hoạch đã duyệt, trạng thái hiện tại, danh sách hiệu ứng | `read_world_summary`, `propose_scenario` | Đề xuất có điều kiện và căn cứ, hoặc `NO_SCENARIO` nếu không có tình huống phù hợp |

Mỗi vai trò có tệp hướng dẫn riêng gồm mục tiêu, dữ liệu được đọc, công cụ được gọi, quy tắc phối hợp, điều kiện chuyển cấp và dạng đầu ra. Các phiên cùng model vẫn có góc nhìn riêng. Ví dụ HR có lịch trực chi tiết, Logistics phải hỏi HR nếu cần xác nhận người thay ca. Chaos chỉ được đề xuất sự cố qua công cụ đã kiểm tra. Không để lịch sự cố tương lai lọt vào ngữ cảnh các ban khác.

### 5.4. Cách khởi động hội thoại mà không cần người nhắc

Trong chỉ dẫn cho Director, yêu cầu chọn một công việc cần thông tin từ hai ban ngay khi lập kế hoạch. Giao một trưởng ban làm đầu mối và nêu thông tin còn thiếu. Ví dụ Marketing cần biết năng lực check-in để phân bổ thời điểm mời khách. Director có thể chọn cặp ban khác tùy brief. Hệ thống tạo `discussion_id`, cấp quyền cho các bên và đưa nhiệm vụ vào hộp thư ban chủ trì.

**Quy tắc cho người chủ trì.** Đọc dữ liệu trong phạm vi của mình, chọn ban giữ thông tin còn thiếu rồi gọi `send_message` với `kind=REQUEST`. Gửi câu hỏi có nội dung cụ thể và kết thúc lượt để chờ.

**Quy tắc cho người được hỏi.** Đọc đúng tin vừa nhận, dùng công cụ tra dữ liệu nếu cần, rồi gửi `RESPONSE` có `reply_to` trỏ đến câu hỏi. Nếu chưa đủ thông tin, nêu rõ phần còn thiếu. Director tổng hợp sau khi có trao đổi ngang.

| Công cụ ứng dụng | Điều kiện và tác động |
|---|---|
| `spawn_session(role, objective, initial_task)` | Chỉ phiên gốc `bootstrap` trước `TEAM_READY`. Sinh một phiên thật, không cho sinh đệ quy. |
| `assign_task(role, goal, dependencies, due_sim_s)` | Chỉ Director, chỉ giao cho Organizer. Gắn người chịu trách nhiệm, kiểm tra chu trình phụ thuộc và tạo lượt làm việc. |
| `send_message(recipient, discussion_id, kind, content, reply_to)` | Chỉ trao đổi nội bộ giữa các Organizer. Server lấy người gửi từ phiên, kiểm tra người nhận, chủ đề, quyền và nội dung không rỗng. Tin trả lời phải trỏ tới tin hợp lệ cùng run và cùng chủ đề. |
| `review_proposal(proposal_id, decision, reason)` | Ghi ý kiến đúng quyền cho đề xuất cụ thể. Thông điệp đồng ý trong chat không có hiệu lực phê duyệt. |
| `read_metrics`, `read_events` và công cụ từng ban | Chỉ trả dữ liệu đã được phép quan sát ở thời điểm hiện tại. Không cho agent ghi thẳng vào thế giới mô phỏng. |

Handler `send_message` ghi `MESSAGE_SENT` đúng một lần theo mã tool call. Để tránh gửi trùng khi model thử lại với mã mới, lưu khóa của tin dựa trên nhiệm vụ, lượt thảo luận, phiên gửi, người nhận, loại, tin được trả lời và nội dung đã chuẩn hóa. Từ event này, bộ điều phối cập nhật hộp thư và phát SSE ngay, không chờ hết lượt model. Khi người nhận lấy tin vào lượt xử lý, ghi `MESSAGE_RECEIVED`. Nếu lỗi giữa nhận và trả lời, dùng trạng thái xử lý của tin và liên kết `reply_to` để xác định việc còn thiếu. Không tạo tin mới từ văn bản kết luận chung của Director.

Chỉ đánh dấu `PEER_EXCHANGE_CONFIRMED` khi tìm thấy một cặp hỏi đáp hợp lệ giữa **hai trưởng ban khác nhau trong nhóm tám ban chuyên môn**, gồm câu hỏi đã được chuyển vào ngữ cảnh người nhận và câu trả lời gắn đúng ID. Mỗi tin có nguồn là một tool call của phiên tương ứng. Yêu cầu này áp dụng trước khi đồng hồ chuyển sang phần chuẩn bị tiếp theo, kể cả khi tắt toàn bộ sự cố. Nếu model chỉ mô tả ý định, nhắc lại yêu cầu gọi công cụ một lần. Hết giới hạn thì ghi `BOOTSTRAP_FAILED` cùng lý do và hiện lỗi. Không tự viết hộ lời thoại.

### 5.5. Kết thúc thảo luận và giới hạn chi phí

- Mỗi vòng gồm một lượt cho từng thành viên đang cần phản hồi. Mặc định ba vòng. Hết giới hạn thì Director chọn phương án hợp lệ hoặc ghi `UNRESOLVED` và phương án dự phòng. Không lặp vô hạn.
- Task đi qua `TODO → IN_PROGRESS → REVIEW → DONE`. Cho phép `BLOCKED` chờ người khác. Muốn đóng task phải có bằng chứng, chẳng hạn sự kiện quầy đã mở. Tạo task hoặc gửi tin chưa chứng minh việc đã hoàn thành.
- Các loại tin hợp lệ gồm `REQUEST`, `RESPONSE`, `PROPOSAL`, `OBJECTION` và `NOTIFICATION`. Đánh thức phiên khi nhận yêu cầu, phản hồi cho việc đang chờ hoặc nhiệm vụ mới. Tin thông báo thuần túy không đòi hỏi phản hồi. Tránh vòng lặp xác nhận lẫn nhau.
- Tính timeout và hạn mức cả run. Khi vượt ngưỡng, ghi `AGENT_FAILED` kèm lý do công khai. Chỉ áp dụng phương án dự phòng nghiệp vụ có sẵn dưới danh tính `system` qua QC. Nếu thiếu phê duyệt bắt buộc, chuyển sang `WAITING_HUMAN`. Lỗi kết nối không được chuyển sang phát dữ liệu mẫu.
- Phân biệt ngân sách sự kiện tính bằng VNĐ và ngân sách gọi model. Trường hợp nhà cung cấp không trả đơn giá, hiển thị số lượt và token, để trống chi phí chưa biết.

<a id="06-engine"></a>

## 6. Mô phỏng người tham dự và sự kiện

**Phân biệt hai loại tác nhân.** Chín Organizer và một Chaos là các phiên con OpenHarness. 2.000 sinh viên tiềm năng là các đối tượng Python có trạng thái và hành vi lấy mẫu. Không tạo 2.000 phiên model. Trên UI, các trưởng ban là node hội thoại, người dự được thể hiện qua bản đồ, số đếm và phân bố.

### 6.1. Đồng hồ và vòng lặp

Dùng hàng đợi ưu tiên `(sim_s, priority, insertion_order, event)`. Một thứ tự mặc định khi trùng giây là hoàn tất tác vụ và giải phóng tài nguyên, thay đổi khả dụng, xử lý khách đến, phân bổ dịch vụ, sau đó đánh giá cảnh báo. Viết test cho các trường hợp biên trước khi đổi thứ tự. Khi hủy hoặc đổi lịch, dùng ID lịch đang hiệu lực để bỏ qua event đã lỗi thời.

```python
# Mã giả. Mỗi hàm commit phải ghi cả thay đổi và event tương ứng.
async def run_one_step(run):
    if run.status != "RUNNING":
        return
    batch = run.queue.pop_next_time_batch()
    observations = engine.apply_batch_and_commit(run, batch)
    for observation in observations:
        if not observation.needs_decision:
            continue
        context = build_context(run, observation)
        proposal = await coordinator.discuss(context)
        if proposal is None:
            record_unresolved(run, observation)
            continue
        approval = await request_approval(run, proposal)
        if approval.pending_human:
            persist_pending_and_pause(run, approval)
            return
        gateway.validate_reserve_and_schedule(run, proposal, approval)
    checkpoint_if_due(run)
```

Lưu hàng đợi đang xử lý và các quan sát còn lại khi tạm dừng. Vòng ngoài xử lý lệnh điều khiển giữa các bước, kiểm tra hết hàng đợi, giờ đóng cửa và các tác vụ còn dang dở. Không sinh lượt mới khi run đã kết thúc. Nếu cần chờ LLM, giữ nguyên đồng hồ mô phỏng, vẫn cho UI nhận tin nhắn và thời gian chạy thực. Thời gian triển khai hành động được cộng vào đồng hồ mô phỏng.

### 6.2. Mô phỏng từ D−14 đến D−1

- **D−14.** Director phân việc. Các ban lập lịch, tính chi phí và đặt chỗ. Lưu kế hoạch ban đầu thành tệp JSON bất biến trước lần điều chỉnh đầu tiên.
- **D−10 đến D−7.** Mỗi chiến dịch có nhóm mục tiêu, ngân sách và khoảng thời gian. Lấy mẫu ai nhìn thấy, tránh đếm cùng người hai lần trong lượng tiếp cận duy nhất. Marketing nhận số tổng hợp, Logistics kiểm tra nhu cầu.
- **D−1.** Gửi nhắc lịch giả lập, cập nhật xác nhận và danh sách chờ. Kiểm tra việc chuẩn bị bắt buộc, diễn giả, phòng, thiết bị, ca trực và chi phí. Thiếu điều kiện thì hoãn hoạt động liên quan hoặc ghi No-Go với lý do.

Tạo bot với ID giả danh, sở thích, lịch rảnh, độ kiên nhẫn và thời điểm có thể đến. Với bot đã tiếp cận nhưng chưa đăng ký, có thể dùng `p_register = sigmoid(b + w1*interest + w2*exposure - w3*inconvenience)`. Giới hạn số lần đánh giá theo mốc chiến dịch. Mỗi lượt lấy mẫu dùng một số ngẫu nhiên và so sánh với xác suất. Nếu bot đã đăng ký, chỉ cập nhật xác nhận, hủy hoặc lựa chọn phiên.

Tách `registered`, `confirmed`, `waitlisted`, `arrived`, `checked_in` và `inside_room`. Với sự kiện có vé, lấy mẫu người đến từ nhóm đã xác nhận, xử lý walk-in bằng quy tắc riêng. Ví dụ 120 người xác nhận với tỷ lệ đến giả định 75% cho kỳ vọng 90, không tự gán có 90 khách. Tách luồng ngẫu nhiên theo seed và khóa ổn định như `(seed, bot_id, decision_kind, opportunity_id)` bằng SHA-256. Quyết định phụ ở một ban sẽ không làm xáo trộn mẫu của tất cả bot khác.

**Nối quyết định với hành vi.** Dữ liệu chiến dịch đã duyệt thay đổi cơ hội tiếp cận và chi phí. Đổi chủ đề làm thay đổi mức khớp sở thích. Nhắc lịch tác động đến xác nhận hoặc tỷ lệ đến theo cấu hình. Mở thêm quầy thay đổi năng lực phục vụ từ khi quầy thật sự hoạt động. Quản lý các tham số này trong YAML, ghi nguồn nếu có và đánh dấu rõ giả định nếu chưa được hiệu chỉnh. Không trình bày số người mô phỏng như dự báo đã kiểm chứng.

### 6.3. Ngày sự kiện

| Hoạt động | Cách xử lý và dữ liệu cần lưu |
|---|---|
| Check-in | Hàng FIFO. Khi có quầy rảnh, lấy người đầu, lưu `start_s`, đặt event hoàn tất. Nếu quầy ngừng hoạt động, cho hoàn tất lượt đang làm rồi dừng nhận khách mới. |
| Keynote | Kiểm tra diễn giả, lịch phòng, thiết bị và nhân sự. Ghi giờ dự kiến, giờ bắt đầu thật trong mô hình, lý do hoãn hoặc hủy. |
| Workshop | Bot chọn phiên phù hợp sở thích và lịch rảnh. Giữ chỗ trước khi vào. Nếu đầy, thử phiên khác hoặc chờ. Không ghi cùng bot ở hai phòng. |
| Ăn trưa | Chỉ trừ suất khi phục vụ. Hết suất thì ghi nhu cầu chưa đáp ứng. Mua thêm cần ngân sách và thời gian giao. |
| Networking | Mô phỏng thời gian ở lại và rời đi. Chỉ báo cáo hành vi đã ghi nhận. |
| Closing | Ngừng nhận hoạt động mới, xử lý lượt còn chờ theo chính sách, ghi số tồn và trạng thái cuối. |

Mỗi lần đổi phòng, giải phóng chỗ cũ và tính thời gian di chuyển. Tách khách bỏ hàng khỏi khách đã phục vụ. Mọi thời điểm phải thỏa **số khách đến khu check-in = đang chờ + đang phục vụ + đã phục vụ + đã rời hàng trước khi được phục vụ**, khi mỗi khách vào hàng một lần và không có luồng phụ.

<a id="07-qc"></a>

## 7. Phê duyệt, QC và xử lý sự cố

### 7.1. Từ đề xuất đến tác động

Ví dụ đối tượng hành động sau khi backend gắn danh tính. Các mã người và thiết bị tham chiếu đến tài nguyên trong chính run đó.

```json
{
  "run_id": "run-001",
  "action_id": "act-052",
  "proposal_id": "prop-014",
  "discussion_id": "disc-003",
  "actor": "logistics",
  "type": "OPEN_CHECKIN_DESK",
  "observed_world_seq": 125,
  "parameters": {
    "desk_id": "desk-03",
    "staff_id": "vol-06",
    "mode": "offline"
  }
}
```

1. Xác thực schema, danh tính, quyền gọi và ID duy nhất. Nếu nhận lại cùng khóa và nội dung, trả kết quả cũ. Nếu cùng khóa nhưng khác nội dung, trả xung đột.
2. Tính chi phí và thời lượng từ cấu hình. Kiểm tra yêu cầu nhân sự, kỹ năng, thiết bị, lịch và điều kiện phụ thuộc. Finance xem khoản phát sinh, Director duyệt thay đổi liên ban. Nếu muốn thay trần ngân sách, người dùng phải duyệt hạn mức mới.
3. Gắn phê duyệt với ID và mã băm nội dung đề xuất. Đề xuất sửa sau duyệt phải được xét lại. Phê duyệt của Director không cho phép vượt sức chứa.
4. Trong tác vụ ghi duy nhất, so sánh `observed_world_seq` với `world_seq` rồi kiểm tra lại chỗ trống và ngân sách. Nếu lỗi, ghi `QC_REJECTED` với mã như `STAFF_BUSY`, giữ nguyên tài nguyên, gửi lý do cho ban đề xuất. Nếu dữ liệu đã cũ, yêu cầu lấy quan sát mới.
5. Nếu đạt, giữ người, thiết bị và khoản chi, phát `ACTION_SCHEDULED`. Sau thời gian thiết lập, kiểm tra tài nguyên một lần nữa. Chỉ lúc quầy hoạt động mới phát `ACTION_APPLIED`. Nếu thất bại, giải phóng giữ chỗ chưa sử dụng và ghi khoản chi thực sự phát sinh.

Tính tiền khả dụng bằng **hạn mức − đã thanh toán − cam kết chưa thanh toán**. Khi thanh toán, chuyển cam kết sang đã chi để tránh trừ hai lần.

### 7.2. Danh mục và cách kích hoạt

| Nguồn | Cách phát sinh | Ví dụ |
|---|---|---|
| Ngoại sinh theo cấu hình | Lấy mẫu một lần theo cửa sổ thời gian hoặc đọc lịch đã khóa | Tình nguyện viên vắng, diễn giả trễ, mất Wi-Fi |
| Từ trạng thái | Kiểm tra sau khi cập nhật cùng mốc giờ | Số người đang đợi tăng vượt ngưỡng |
| Hậu quả quyết định | Suy ra qua thay đổi nguồn lực, có liên kết đến hành động trước | Điều người sang check-in làm ca hỗ trợ workshop bị thiếu |
| Chaos Agent | Tạo đề xuất mới theo điểm yếu trong kế hoạch. Engine kiểm tra trước khi đặt lịch | Một sự cố kỹ thuật làm gián đoạn hai thiết bị trong cùng phòng |

Danh mục mẫu gồm 15 tình huống theo nhóm.

- **Nhân sự** — diễn giả muộn, diễn giả hủy, tình nguyện viên vắng.
- **Kỹ thuật** — mất Wi-Fi, máy chiếu lỗi, micro lỗi.
- **Hậu cần** — thiếu suất ăn, giao hàng trễ, ùn tắc check-in.
- **Chương trình** — phiên kéo dài, nhu cầu vượt số chỗ, lịch xung đột.
- **Tài chính** — tài trợ giảm, chi phí bất ngờ.
- **Ngoại cảnh** — mưa lớn ảnh hưởng thời điểm đến.

Mỗi loại có điều kiện tiền đề, tài nguyên bị ảnh hưởng, handler khi bắt đầu và kết thúc, người nhận cảnh báo, điều kiện phục hồi và test riêng. Chaos có thể tạo tình huống ngoài 15 mẫu bằng cách kết hợp các hiệu ứng có sẵn theo mục 7.3. Hệ thống kiểm tra kịch bản và giữ lịch ngoại sinh tách khỏi thông tin Leaders được thấy.

```yaml
scenario_id: volunteer_absent
incidents:
  - id: inc-01
    type: volunteer_absent
    trigger: {mode: scheduled, day: 0, time: "07:55"}
    target: vol-02
    notify: [hr, logistics]
    effect: mark_staff_absent
```

**Tránh cảnh báo lặp.** Chỉ mở một incident cho mỗi cặp loại và tài nguyên đang bị ảnh hưởng. Ví dụ mở khi hàng chờ vượt 20, đóng sau khi hàng chờ xuống 10 hoặc thấp hơn trong 3 phút. Nếu cấu hình “5% trong buổi sáng”, lấy mẫu một lần cho buổi sáng. Không áp 5% ở từng phút. Khi hai sự cố chồng nhau, khôi phục tài nguyên dựa trên tất cả nguyên nhân còn hiệu lực.

Ghi riêng thời điểm phát sinh, phát hiện, phản ứng đầu tiên, giảm tác động và phục hồi. Nếu sự cố chưa hết khi đóng sự kiện, ghi `UNRESOLVED`. Việc có một phương án được duyệt chưa chứng minh đã khắc phục.

### 7.3. Chaos Agent tạo tình huống theo diễn biến

Trong chế độ mặc định `adaptive`, đánh thức đúng phiên Chaos đã tạo khi kế hoạch được duyệt, khi hoàn tất kiểm tra D−1 và sau khi xử lý xong một sự cố có thay đổi đáng kể về nguồn lực. Gộp tín hiệu trùng cùng thời điểm. Không gọi model ở từng phút hoặc cho từng bot. Không chờ sự cố để bắt đầu cuộc họp đầu tiên.

**Thông tin đầu vào.** `read_world_summary` trả về thời gian, `world_seq`, lịch đã duyệt, nguồn lực còn khả dụng, thiết bị mà hoạt động phụ thuộc, số liệu tổng hợp và các sự cố đang mở. Không đọc hội thoại riêng, lịch ngoại sinh chưa công bố hay dữ liệu cá nhân. Chaos chọn điểm yếu có bằng chứng, nêu một lý do ngắn và gọi `propose_scenario`. Nếu không có tình huống hợp lý, trả `NO_SCENARIO`. Không ép đủ số sự cố.

**Các hiệu ứng do Engine hỗ trợ.** Mỗi tên dưới đây ánh xạ tới một hàm Python do nhóm viết và một schema tham số. Model chỉ gửi JSON. Không nhận mã thực thi hay biểu thức tùy ý.

| Nhóm | Hiệu ứng cho phép | Điều kiện áp dụng |
|---|---|---|
| Nhân sự và tài nguyên | `mark_staff_absent`, `disable_resource`, `disable_equipment` | Đúng ca hoặc đúng tài nguyên, có thời hạn và quy tắc khôi phục. |
| Địa điểm | `reduce_capacity`, `change_room_availability` | Sức chứa mới trong giới hạn cấu hình. Nếu nhu cầu vượt mức, chuyển cho Engine xử lý theo quy tắc phòng. |
| Lịch | `delay_activity`, `cancel_activity` | Có lý do ngoại sinh phù hợp và hoạt động chưa kết thúc. Cập nhật các đầu việc phụ thuộc. |
| Tài chính | `increase_cost`, `decrease_budget` | Chỉ tác động vào khoản chi hoặc nguồn tài trợ xác định. Không tự duyệt chi hay sửa trần ngân sách người dùng đặt. |
| Lượng khách | `increase_arrival_rate` | Chỉ đổi phân bố giờ đến của các bot chưa tới trong cửa sổ cho phép. Không nhân đôi khách. |

Ví dụ, kế hoạch đã duyệt có một workshop phụ thuộc mạng và máy chiếu ở phòng A. Cả hai thiết bị dùng chung một nguồn điện được khai báo trong dữ liệu tài nguyên. Chaos có thể đề xuất một sự cố chung cho hai thiết bị.

```json
{
  "scenario_key": "room_a_power_interruption",
  "observed_world_seq": 420,
  "reason": "Hai thiết bị phục vụ workshop cùng phụ thuộc nguồn điện phòng A.",
  "evidence_ids": ["resource-map-a", "workshop-a"],
  "trigger": {"day": 0, "time": "09:15"},
  "conditions": {"activity_id": "workshop-a", "room_id": "room_a", "status": "running"},
  "effects": [
    {"type": "disable_equipment", "target": "router-a", "duration_minutes": 15},
    {"type": "disable_equipment", "target": "projector-a", "duration_minutes": 15}
  ]
}
```

Các ID trên là dữ liệu minh họa cho bài test. Backend tự gắn `scenario_id`, phiên Chaos, `run_id` và mã gọi công cụ. Engine tra cứu phòng, thiết bị và nguồn phụ thuộc từ dữ liệu của run. Nếu hai thiết bị thực tế không dùng chung nguồn như đề xuất, từ chối kịch bản này.

### 7.4. Từ đề xuất đến hậu quả

1. **Kiểm tra đề xuất.** Ghi `SCENARIO_PROPOSED`. Xác minh vai trò, dữ liệu quan sát, bằng chứng, thời điểm tương lai, điều kiện, tài nguyên và phạm vi từng tham số. Theo cấu hình mẫu, cho phép tối đa 3 kịch bản Chaos được duyệt mỗi run, mỗi kịch bản tối đa 2 hiệu ứng, hai thời điểm kích hoạt cách nhau ít nhất 30 phút mô phỏng. Đây là ngưỡng điều chỉnh được, không áp cho hậu quả tự phát sinh từ trạng thái.
2. **Đặt lịch.** Nếu có bất kỳ hiệu ứng nào không hợp lệ, từ chối toàn bộ và ghi `SCENARIO_REJECTED` kèm mã lỗi. Nếu hợp lệ, ghi `SCENARIO_SCHEDULED` rồi xếp lịch. Chưa thay đổi trạng thái tài nguyên. Dùng khóa theo run và mã đề xuất để tránh áp dụng lặp. Kiểm tra chồng lấn với cả lịch định trước.
3. **Kích hoạt.** Đến giờ, kiểm tra lại điều kiện trên trạng thái mới nhất. Nếu workshop đã chuyển phòng thì ghi `SCENARIO_SKIPPED`, không làm hỏng thiết bị. Nếu còn hợp lệ, áp dụng các hiệu ứng cùng nhau, ghi `INCIDENT_TRIGGERED` và phát quan sát cho các ban chịu ảnh hưởng. Ví dụ Technical kiểm tra thiết bị, Program hỏi về đổi phòng và Director quyết định phương án.
4. **Tính hậu quả.** Engine tính lại lịch, thời gian chờ, số người rời phòng và chi phí dựa trên diễn biến. Chaos không được gán sẵn số khách bỏ về hay quyết định ban nào xử lý thành công. Ví dụ nếu Technical có thiết bị dự phòng và chuyển sang dùng sau hai phút, workshop có thể tiếp tục dù thiết bị cũ vẫn hỏng.
5. **Khôi phục.** Với ví dụ trên, 09:30 là lúc hết hiệu lực của hai tác động. Kiểm tra nguyên nhân còn lại trước khi khôi phục từng thiết bị. Tách thời điểm hoạt động tiếp tục khỏi thời điểm thiết bị được sửa. Ghi `INCIDENT_RESOLVED` khi thỏa điều kiện đóng.

Gắn `origin` vào từng sự cố với giá trị `scripted`, `sampled`, `chaos`, `state`, `action` hoặc `manual`. Dùng `causation_id` và danh sách `related_event_ids` để truy vết nhiều nguyên nhân. Ví dụ một người vắng do Chaos, hàng dài do Engine phát hiện, sau đó thiếu nhân sự ở workshop vì quyết định điều chuyển. Báo cáo phân biệt một tác động khởi đầu và các hệ quả, tránh đếm cả chuỗi thành ba sự cố do Chaos tạo.

**Chạy đối chứng.** Dùng `chaos.mode=fixed` để tái sử dụng cùng tập đề xuất và lịch đã lưu giữa hai phương án. Phiên Chaos vẫn được tạo nhưng không sinh đề xuất mới. Engine kiểm tra lại điều kiện tại thời điểm kích hoạt và ghi rõ các kịch bản bị bỏ qua. Với `chaos.mode=off`, phiên Chaos ở trạng thái nghỉ. Muốn thử luồng không có tác động ngoại sinh, đồng thời bỏ lịch YAML và tắt lấy mẫu ngoại sinh. Không vô hiệu hóa kiểm tra nguồn lực hoặc ngưỡng hàng đợi.

<a id="08-arena"></a>

## 8. Agent Arena và hội thoại trực tiếp

**Hành vi mặc định.** Người xem vừa mở màn hình phải đọc được ai đang nói với ai, họ đề xuất điều gì và vấn đề đã được xử lý đến đâu. Không cần nhấp vào node, cạnh hay mở Inspector mới thấy nội dung.

Lúc bấm chạy, mở đồ thị ngay và hiện dòng trạng thái như “Director đang phân công” khi có sự kiện tương ứng. Không dùng trạng thái này làm lời thoại. Khi hai ban bắt đầu trao đổi, giữ cả câu hỏi và câu trả lời trong panel ngay cả khi hiệu ứng trên đồ thị đã kết thúc. Đặt thuộc tính `data-session-id`, `data-message-id` và `data-discussion-id` trên thành phần liên quan để bài test tìm đúng tin, kể cả khi hai câu có nội dung giống nhau.

### 8.1. Bố cục và cách viết từng component

| Component | Dữ liệu và hành vi |
|---|---|
| `AgentArena.tsx` | Thanh điều khiển ở trên, React Flow bên trái, hội thoại bên phải, timeline bên dưới. Màn hình nhỏ xếp chat dưới đồ thị. |
| `AgentNode.tsx` | Một node cho mỗi phiên con, gồm 9 Organizer và 1 Chaos. Đặt nhãn vai trò và nhóm. Phiên gốc chỉ hiện trên thanh tiến độ. Hiện tên ban, việc đang làm, số tin chưa đọc, trạng thái bằng chữ và biểu tượng. |
| `AnimatedMessageEdge.tsx` | Đường có hướng từ người gửi đến người nhận. Hiện loại tin và trích đoạn ngắn, không tự sinh lời thoại. |
| `LiveSpeechBubble.tsx` | Tự hiện cạnh node đang nói khi nhận `MESSAGE_SENT`. Tên người gửi, người nhận, thời gian và câu nói phải đọc được. |
| `LiveDiscussionPanel.tsx` | Tự thêm toàn văn theo `seq`. Nhóm theo `discussion_id`. Cho phép lọc theo ban, công việc, sự cố. |
| `AgentInspector.tsx` | Khi chọn node, xem vai trò, nhiệm vụ, thư, đề xuất, kết quả công cụ, lịch sử quyết định và chi phí gọi model. |
| `DecisionCard.tsx` | Phân biệt đang xin duyệt, đã duyệt, QC từ chối, đang triển khai, đã áp dụng và thất bại. |
| `TimelinePlayer.tsx` | Đánh dấu lời thoại, sự cố, quyết định và thay đổi trạng thái. Tua đến một `seq` hoặc phát riêng một cuộc họp. |
| `WorldMap.tsx` | Hiện số người từng phòng, số quầy đang hoạt động, độ dài hàng đợi và trạng thái thiết bị. Lấy số từ Engine. |
| `useEventStream.ts`, `runStore.ts` | Quản lý kết nối, con trỏ, reducer, snapshot, lọc trùng và tách chế độ live khỏi replay. |

### 8.2. Luồng dữ liệu của một câu nói

```mermaid
sequenceDiagram
  participant L as Logistics
  participant H as Harness
  participant S as events.jsonl
  participant UI as Agent Arena
  participant R as HR
  L->>H: send_message tới HR
  H->>S: Ghi MESSAGE_SENT
  S-->>H: Xác nhận seq 128
  H-->>UI: SSE seq 128 và nội dung
  UI->>UI: Hiện lời thoại, cạnh và dòng chat
  H->>R: Kích hoạt lượt có tin chưa đọc
  R->>H: Đọc tin và kiểm tra ca trực
  H-->>UI: Xác nhận nhận tin và trạng thái công cụ
  R->>H: Gửi phản hồi cùng discussion_id
  H->>S: Ghi tin trả lời có reply_to
  S-->>H: Xác nhận đã lưu
  H-->>UI: Hiện câu trả lời cạnh HR
```

**Quy tắc hiển thị.**

1. Bắt đầu với vị trí node cố định. Director phía trên, các ban xung quanh, Chaos ở ngoài nhóm. Cho phép kéo, zoom, fit view. Giữ vị trí khi có event mới.
2. Neo lời thoại cạnh node người gửi. Ưu tiên góc còn trống, tránh che tên agent. Nếu node ngoài khung hình, hiện thanh lời thoại nổi ở rìa đồ thị. Đừng tự kéo camera khi người xem đang đọc.
3. Với tin ngắn, hiện nguyên văn. Tin dài hiển thị 3–4 dòng đầu có dấu lược và tự hiện toàn văn ở panel. Hover hoặc focus giữ bubble. Cho phép ghim cuộc thảo luận.
4. Khi nhiều ban cùng nói, panel nhận mọi tin ngay. Lớp trình diễn xếp hàng riêng cho từng cuộc thảo luận, mặc định tối đa hai bubble đồng thời. Mỗi tin xuất hiện khoảng 4–10 giây tùy độ dài. Nếu tồn nhiều tin, hiện số tin chờ và cho phép bắt kịp lượt mới nhất. Không chặn đồng hồ mô phỏng để chờ hiệu ứng.
5. Khi đang cuộn đọc tin cũ, không ép cuộn xuống. Hiện chỉ báo tin mới. Khi bật giảm chuyển động, giữ lời thoại và mũi tên tĩnh.
6. Phân biệt dữ liệu công khai với dữ liệu nội bộ. Chỉ hiển thị tin agent đã gửi, lý do quyết định agent cung cấp và kết quả công cụ đã lọc. Loại bỏ khóa, prompt hệ thống, suy luận nội bộ và dữ liệu cá nhân. Render nội dung như văn bản an toàn.

### 8.3. Ánh xạ event vào giao diện

| Event | Hành vi |
|---|---|
| `SESSION_SPAWNED` | Tạo một node theo ID phiên con, cập nhật tiến độ. `TEAM_READY` xác nhận đủ 10 node. Không hiển thị như thể phiên đã gửi tin. |
| `PEER_EXCHANGE_CONFIRMED` | Hiện trạng thái đã có trao đổi giữa các ban, liên kết tới hai tin tương ứng. |
| `BOOTSTRAP_FAILED`, `RUN_FAILED` | Hiện nguyên nhân đã lọc và mở lại nút tạo lượt mới. |
| `AGENT_STARTED`, `AGENT_FINISHED`, `AGENT_FAILED` | Cập nhật lượt theo `turn_id`. Tính trạng thái node từ các lượt còn hoạt động. |
| `MESSAGE_SENT` | Tạo đúng một bubble, một dòng chat và hướng truyền cho `message_id`. |
| `MESSAGE_RECEIVED` | Thêm trạng thái đã nhận vào tin có sẵn. Không tạo bản sao. |
| `TOOL_CALLED`, `TOOL_RESULT` | Hiện việc đang làm và kết quả tóm tắt, ví dụ “HR đang kiểm tra ca trực”. |
| `TASK_CREATED`, `TASK_UPDATED` | Đồng bộ Task Board và Inspector. |
| `PROPOSAL_SUBMITTED`, `DECISION_APPROVED`, `DECISION_REJECTED` | Liên kết phương án và quyết định với cuộc họp. |
| `QC_REJECTED`, `ACTION_SCHEDULED`, `ACTION_APPLIED`, `ACTION_FAILED` | Cập nhật trạng thái nghiệp vụ và lý do. |
| `SCENARIO_PROPOSED`, `SCENARIO_SCHEDULED` | Chỉ hiện trạng thái chung của Chaos. Ẩn chi tiết lịch tương lai, đích và tham số ở cả API, Inspector, snapshot và SSE công khai. |
| `INCIDENT_TRIGGERED`, `INCIDENT_RESOLVED` | Hiện thẻ sự cố, nguồn, thời điểm, tài nguyên và ban nhận cảnh báo. Tách đường truyền sự cố khỏi cạnh chat. Chỉ hiện lời thoại khi có `MESSAGE_SENT` thật. |
| `WORLD_STATE_UPDATED` | Cập nhật số khách, quầy, hoạt động và chi phí từ dữ liệu engine. |
| `DISCUSSION_CLOSED`, `RUN_FINISHED` | Chốt kết quả thảo luận hoặc hiển thị liên kết báo cáo. |

**Hiển thị ngay từng thông điệp hoàn chỉnh.** Cập nhật UI khi backend phát `MESSAGE_SENT`, kể cả khi phiên gửi còn đang gọi công cụ khác. Không đợi toàn bộ cuộc họp, báo cáo hoặc kết quả cuối của `run_query`. Không phát token suy luận nội bộ hay các mảnh đối số công cụ đang sinh.

### 8.4. Bài kiểm thử trình duyệt với một lần bấm và model thật

Viết `frontend/tests/live-conversation.spec.ts` bằng Playwright. Mở trang mới, dùng brief mặc định và cấu hình model thật của backend. Không giả lập endpoint model, POST, SSE hoặc dữ liệu hội thoại trong bài này. Gắn trình quan sát DOM trước khi bấm để giữ bằng chứng về những bubble chỉ xuất hiện vài giây.

1. Bấm đúng một lần nút có tên **Bắt đầu mô phỏng**. Xác nhận có một run và trình duyệt tự kết nối SSE. Không click node, gửi chat, bấm tiếp tục, tiêm sự cố hoặc mở replay.
2. Đối chiếu một `ROOT_STARTED` và đúng 10 `SESSION_SPAWNED` với các lệnh `spawn_session` của phiên gốc. Kiểm tra 10 ID con khác nhau, cùng cha, đủ Director, tám trưởng ban và Chaos. Đồ thị có đúng 10 node. Khi chạy hết mẫu `adaptive`, kiểm tra cả 10 phiên con đều có lượt gọi model thật, tất cả yêu cầu dùng chung `MODEL_ID`. Chaos trả `NO_SCENARIO` vẫn là một lượt hợp lệ.
3. Quan sát một `REQUEST` từ A đến B, `MESSAGE_RECEIVED` ở B, sau đó `RESPONSE` từ B về A. Kiểm tra hai trưởng ban chuyên môn khác nhau, cùng `discussion_id` và `reply_to` trỏ đúng câu hỏi. Đối chiếu `invocation_id` và `tool_call_id` của cả hai với nhật ký gọi model. Tin Director giao nhiệm vụ không tính là trao đổi giữa hai ban.
4. Trước `RUN_FINISHED`, cả hai câu phải tự hiện lần lượt ở đúng node và đúng hướng cạnh. Panel chứa toàn văn khớp `payload.content` theo `message_id`. Đo độ trễ từ khi trình duyệt nhận event đến lúc panel hiển thị, mục tiêu dưới một giây trên máy thử. Đo riêng thời gian chờ model từ lúc bấm đến tin đầu tiên.
5. Để lượt mặc định chạy tới báo cáo. Đối chiếu một KPI với nhật ký. Từ báo cáo mở đúng đoạn timeline và đối chiếu hội thoại với `chat.jsonl`. Tải lại trang và phát lại không phát sinh yêu cầu model mới.
6. Lưu trace đã lọc, ảnh lúc hỏi và trả lời, `run_id`, hai ID tin cùng thời gian quan sát. Thiếu thông tin xác thực hoặc endpoint không hỗ trợ gọi công cụ thì ghi rõ bài live chưa chạy thành công. Các test dùng dữ liệu dựng sẵn không thay thế bằng chứng này.

### 8.5. Các tình huống UI cần kiểm tra riêng

- [ ] Bấm liên tiếp hoặc gửi lại cùng yêu cầu sau khi mất mạng chỉ có một run. Lỗi model hiện nguyên nhân, không sinh bubble giả.
- [ ] Gửi thử lệnh tạo phiên từ Director hoặc Chaos và gửi chat từ Chaos. Handler từ chối mọi lệnh này. Khôi phục giữa lúc tạo đội hình không sinh node trùng.
- [ ] Dùng dữ liệu phòng A ở mục 7.3. Kiểm tra ba nhánh gồm hai thiết bị cùng ngừng hoạt động đúng giờ, đổi phòng trước 09:15 khiến kịch bản bị bỏ qua, và một ID thiết bị sai khiến toàn bộ đề xuất bị từ chối. Trước khi kích hoạt, dữ liệu công khai không tiết lộ tình huống sắp tới.
- [ ] Đặt Chaos ở chế độ nghỉ và tắt các sự cố ngoại sinh rồi tạo run. Các ban vẫn phải tự trao đổi trước khi ngày sự kiện bắt đầu.
- [ ] Kết nối SSE muộn và ngắt mạng giữa hai tin. Khi kết nối lại, panel có đủ câu hỏi và câu trả lời, mỗi tin đúng một lần.
- [ ] Không thao tác chuột. Bơm event mẫu `seq=128` của mục 4.3. Trong vòng 1 giây kể từ khi trình duyệt nhận event trên máy demo, thấy “Logistics → HR”, câu hỏi và dòng chat.
- [ ] Bơm `MESSAGE_RECEIVED` rồi phát lại `seq=128`. Vẫn chỉ có một tin.
- [ ] Hai cuộc thảo luận chạy xen kẽ. Mỗi phản hồi nằm đúng luồng, không có bubble đè lên nhau và không mất nội dung.
- [ ] Chọn cạnh Logistics–HR để xem lịch sử cặp. Chuyển sang cả phiên họp vẫn thấy phản hồi từ Director.
- [ ] Sau phê duyệt, số quầy chưa tăng. Khi nhận sự kiện trạng thái sau `ACTION_APPLIED`, số quầy mới thay đổi.
- [ ] Tua về trước khi có tin. Câu trả lời và kết quả tương lai không xuất hiện sớm.

<a id="09-api"></a>

## 9. API, truyền sự kiện và phát lại

Prefix `/api/runs`. Các route bắt đầu bằng `/{id}` bên dưới đều nằm sau prefix này.

| HTTP | Route | Kết quả |
|---|---|---|
| POST | `/api/runs` | Kiểm tra brief và model, lưu cấu hình, tự khởi động phiên gốc `bootstrap` trong tác vụ nền, trả HTTP 202 với `run_id`, `status` và `stream_url`. |
| POST | `/{id}/pause`, `/{id}/resume`, `/{id}/step`, `/{id}/stop` | Nhận lệnh, trả command ID, xác nhận chuyển trạng thái qua event |
| GET | `/{id}/state` | Snapshot công khai, `as_of_seq`, `world_seq`, trạng thái agent và KPI |
| GET | `/{id}/agents`, `/{id}/tasks`, `/{id}/discussions` | Danh sách có bộ lọc và phân trang |
| GET | `/{id}/discussions/{did}/messages` | Toàn văn theo thứ tự, có reply_to |
| GET | `/{id}/events?after=127&limit=100` | Lịch sử event sau con trỏ, tăng dần theo seq |
| GET | `/{id}/stream?after=127` | SSE từ seq 128, sau đó nhận live |
| POST | `/{id}/incidents` | Kiểm tra danh mục, quyền và thời điểm rồi đặt lịch |
| POST | `/{id}/decisions/{did}/approve` hoặc `/{id}/decisions/{did}/reject` | Phản hồi của người có thẩm quyền cho đúng nội dung đề xuất đã xem |
| GET | `/{id}/report` | Dữ liệu chỉ số và bản báo cáo khi đã tạo |
| POST | `/{id}/fork` | Tạo và chạy lượt mới từ brief và kịch bản, đổi chiến lược theo yêu cầu |

### 9.1. Nối nút chạy với backend

Ở lần mở đầu, nạp sẵn brief hợp lệ và trạng thái cấu hình model. Nếu thiếu cấu hình, chỉ rõ trường cần bổ sung, không để nút chạy im lặng. Khi bấm, khóa nút đồng bộ để chặn nhấp đúp. Tạo `Idempotency-Key` cho ý định chạy, tái dùng khóa khi thử lại sau lỗi mạng. Backend lưu khóa và mã băm nội dung trong bản ghi tạo run, tái dựng chỉ mục khi khởi động. Cùng khóa, cùng nội dung trả lại run cũ. Cùng khóa, khác nội dung trả 409.

Ví dụ phản hồi của `POST /api/runs` khi máy chủ đã nhận chạy.

```json
{
  "run_id": "run-001",
  "status": "STARTING",
  "stream_url": "/api/runs/run-001/stream?after=0"
}
```

Mã giả frontend dùng một kết nối SSE do store quản lý, giữ nguyên khi chuyển sang màn hình Arena. `postRun` gửi brief, kịch bản và seed cùng header idempotency. Khi người dùng chủ động chọn lượt mới, tạo khóa mới.

```typescript
async function onStartClick() {
  if (store.starting || store.activeRunId) return
  store.starting = true
  const key = getOrCreateIntentKey()
  try {
    const run = await postRun(readBrief(), key)
    store.attach(run.run_id, 0)
    openArena(run.run_id)
    connectEventSource(run.stream_url, receive)
  } catch (error) {
    showStartError(error)
  } finally {
    store.starting = false
  }
}
```

Backend phải giữ tham chiếu đến tác vụ chạy trong `RunManager` suốt vòng đời ứng dụng. Không chờ phiên gốc phản hồi mới trả HTTP. Bắt ngoại lệ của tác vụ nền và công bố trạng thái kết thúc. Nếu đứt SSE thì kết nối lại đúng run. Đóng tab không hủy lượt chạy. Khi run đã kết thúc hoặc thất bại, cho phép người dùng chủ động tạo lượt mới.

**Phân biệt kết nối với hoạt động.** SSE mở thành công chỉ cho biết đã kết nối. Hiện lần lượt tiến trình tạo phiên, số ban đã sẵn sàng và trạng thái đang trao đổi dựa trên sự kiện thật. Giao diện luôn nhận tin trong thời gian chờ model. Nếu không có phản hồi trong hạn mức, nêu phiên và công việc bị lỗi.

Tách `status` (STARTING, RUNNING, PAUSING, PAUSED, WAITING_HUMAN, FINISHED, STOPPED, FAILED) khỏi `phase` (PLANNING, PREPARATION, READINESS, EVENT_DAY, POST_EVENT). Chỉ cho `step` khi đang PAUSED. Một bước engine xử lý toàn bộ sự kiện cùng mốc mô phỏng. Nút Next message trong replay chỉ chuyển sang tin tiếp theo.

Dùng khóa idempotency cho lệnh thay đổi dữ liệu. Sai schema trả 422, sai quyền 403, lệnh mâu thuẫn trạng thái 409. Lệnh chạy dài trả 202. Khi dừng, đánh dấu kết quả đang chạy dở, ngăn tác vụ đến muộn ghi vào run đã đóng.

Chuyển từ `STARTING` sang `RUNNING` sau `TEAM_READY` khi Director bắt đầu xử lý brief. Giữ `phase=PLANNING` cho đến khi có `PEER_EXCHANGE_CONFIRMED` và kế hoạch được duyệt. Khi một lượt chạy kết thúc bình thường, ghi chỉ số và cả hai tệp báo cáo trước khi phát `RUN_FINISHED`. Lượt bị dừng hoặc lỗi phải hiển thị đúng trạng thái và phần dữ liệu còn thiếu.

### 9.2. Tránh mất hoặc nhân đôi tin khi refresh

1. Khi vào Arena ngay sau lần bấm đầu tiên, nhận từ `after=0` để hiển thị cả tin đã đến trước lúc kết nối. Khi tải lại trang, đọc snapshot nhất quán có `as_of_seq = k`. Nạp thông điệp lịch sử đến k vào panel, không chạy lại hiệu ứng cũ.
2. Mở `EventSource` với `after=k`. Backend đọc event đã lưu trong `events.jsonl` với `seq > k` và gắn SSE `id` bằng `seq`. Khi kết nối lại, lấy con trỏ lớn hơn giữa `after` và `Last-Event-ID` hợp lệ của cùng run. Chỉ phát dữ liệu công khai. Với event nội bộ, gửi bản rút gọn giữ `seq` để không tạo khoảng trống.
3. Dùng thông báo nội bộ để đánh thức vòng đọc nhật ký, có polling dự phòng và heartbeat. Sau mỗi lần thức dậy, đọc lại từ con trỏ. Không có khoảng trống giữa truy vấn lịch sử và đăng ký live.
4. Frontend bỏ qua event đã áp dụng. Nếu có lỗ hổng, giữ các event đến sau, tải bù trang lịch sử, sau đó áp dụng theo thứ tự. Luồng mang số seq phải liên tục, lọc theo ban ở phía trình bày.
5. Lưu các trạng thái công khai hoặc bản thay đổi đủ để reducer xây lại UI. Khi replay đến seq n, lấy snapshot gần nhất có seq ≤ n, áp lần lượt event còn thiếu. Không gọi model, không gửi action trở lại Engine.

```typescript
// Mã giả cho reducer nhận event theo run.
function receive(e: RunEvent) {
  if (e.run_id !== store.runId || e.seq <= store.lastSeq) return
  pending.set(e.seq, e)
  while (pending.has(store.lastSeq + 1)) {
    const next = pending.get(store.lastSeq + 1)!
    reduceCommittedEvent(store, next)
    store.lastSeq = next.seq
    pending.delete(next.seq)
  }
  if (pending.size > 0) requestBackfillOnce(store.lastSeq)
}
```

Giới hạn bộ đệm, tải lại snapshot nếu khoảng thiếu quá lớn. Tách store phát lại khỏi live khi tua ngược. Khi trở về live, đồng bộ đến con trỏ mới nhất. Nếu hết lịch sử do chính sách lưu giữ, thông báo rõ phần không phát lại được.

<a id="10-report"></a>

## 10. Báo cáo và so sánh phương án

### 10.1. Quy trình xuất báo cáo

1. Chốt mốc dữ liệu `as_of_seq`. Đọc kế hoạch ban đầu, các bản sửa, event, phân ca, sổ chi và dữ liệu mô phỏng đến đúng mốc này.
2. Python tính KPI và tạo `metrics.json`. Mỗi giá trị kèm đơn vị, phạm vi, tử số/mẫu số nếu có, phương pháp tính và tham chiếu nguồn.
3. Kiểm tra số người, số tiền, số ca và các phiên hoàn thành. Nếu dữ liệu thiếu, đánh dấu chưa xác định. Không điền số 0 thay cho dữ liệu chưa có.
4. Analytics Lead nhận số liệu đã tính và trích đoạn bằng chứng. Yêu cầu trả về nhận xét gắn với mã chỉ số, event hoặc quyết định. Nếu agent thất bại, vẫn xuất các bảng số liệu và nêu phần nhận định chưa có.
5. Kết xuất cùng dữ liệu thành `report.md` và `report.html`. Bật autoescape cho HTML và xử lý an toàn văn bản do agent sinh. Mỗi sự cố và quyết định có đường dẫn `/runs/{run_id}/replay?seq={seq}`. Khi tải xuống, chỉ xuất dữ liệu công khai đã lọc, cấu hình mô phỏng, tên model và seed. Giữ nguyên nhật ký gốc trong thư mục run.

Báo cáo xếp các mục theo diễn biến sự kiện. Mỗi quyết định quan trọng có bối cảnh, ban đề xuất, các ý kiến khác nhau, phương án được chọn hoặc bị từ chối, thời điểm có hiệu lực và số liệu sau đó. Liên kết `metric_id → event_id → action_id → proposal_id → discussion_id → message_id` khi có đủ quan hệ. Với chỉ số tổng hợp, cung cấp tập event và cách tính. Không gán nguyên nhân cho một ban nếu thiếu bằng chứng.

### 10.2. Nội dung và định nghĩa KPI

| Phần | Cách đo |
|---|---|
| Mục tiêu và chuẩn bị | Mục tiêu ban đầu, tỷ lệ nhiệm vụ đến hạn đã hoàn thành đúng hạn, việc bị chặn, tình trạng Go/No-Go |
| Marketing | Số bot duy nhất tiếp cận, đăng ký, xác nhận, hủy, danh sách chờ |
| Attendance | Số khách đến, khách check-in thành công, tỷ lệ đến trong nhóm xác nhận, walk-in tách riêng |
| Program | Giờ dự kiến và giờ chạy từng phiên, số phút trễ, phiên đổi phòng, hoãn hoặc hủy |
| Logistics và trải nghiệm | Chờ trung bình, p95, độ dài hàng tối đa, lượt bỏ hàng, nhu cầu vào phiên ưu tiên và tỷ lệ được đáp ứng |
| HR | Người dự kiến/có mặt, số lần điều chuyển, tổng phút thiếu người theo vị trí |
| Finance | Hạn mức, khoản cam kết, đã trả, chi phí phát sinh theo ban, số còn khả dụng |
| Technical | Tổng thời gian gián đoạn theo thiết bị và các phiên bị ảnh hưởng, gộp khoảng trùng trước khi tính |
| Sự cố | Nguồn phát sinh, mã kịch bản, chuỗi hậu quả, thời gian phát hiện, phản ứng, phục hồi, trường hợp còn mở, quyết định và sự kiện phụ thuộc |
| Phối hợp | Số tin duy nhất, cuộc họp, đề xuất bị từ chối, quyết định đã triển khai, lượt gọi và chi phí LLM |
| Khuyến nghị | Mỗi đề xuất gắn bằng chứng và một phương án có thể chạy lại để kiểm tra |

**Thời gian chờ** = thời điểm bắt đầu phục vụ trừ lúc vào hàng. Với n lượt bắt đầu phục vụ, sắp tăng dần và lấy phần tử thứ `ceil(0.95 × n)` theo chỉ số bắt đầu từ 1. Nếu n bằng 0 thì trả `null`. Báo cáo riêng số khách chưa được phục vụ để p95 thấp không che khuất việc nhiều người bỏ hàng.

**So sánh.** Dùng `chaos.mode=fixed` cho so sánh có kiểm soát. Giữ cùng brief, tham số hành vi và tập sự cố ngoại sinh. So sánh các phương án ưu tiên quảng bá, ưu tiên trải nghiệm và cân bằng. Chạy nhiều cặp seed khi có ngân sách. Giữ cố định các mẫu ngoại sinh, cho phép số người đăng ký và hệ quả nội sinh thay đổi theo chiến lược. Báo cáo chênh lệch theo cặp và chi phí LLM. Khi cho Chaos thích ứng riêng ở từng run, công bố các kịch bản khác nhau và tránh quy toàn bộ chênh lệch cho phương án tổ chức.

Phát lại log giúp xem chính xác một lượt đã ghi. Chạy lại LLM với cùng seed của engine vẫn có thể cho quyết định khác. Một thay đổi chỉ số sau quyết định là bằng chứng theo thời gian. Muốn ước lượng tác động của riêng quyết định, chạy nhánh đối chứng từ cùng trạng thái với cùng ngoại cảnh. Kết quả chỉ phản ánh mô hình và giả định đã công bố.

<a id="11-example"></a>

## 11. Bài kiểm thử xuyên suốt có đáp án

### 11.1. Bộ dữ liệu nhỏ để kiểm tra logic

Dùng fixture độc lập `queue_12`, thay cấu hình mẫu ở mục 3.3. Lúc 08:00 có 12 khách cùng đến, một quầy hoạt động do nhân sự vắng, một quầy dự phòng, mỗi lượt đúng 60 giây, không ai bỏ hàng. Mở cảnh báo khi có hơn 10 người còn đợi sau khi phân quầy. Cả hai nhánh dùng cùng danh sách khách.

- **A. Giữ một quầy.** Khách bắt đầu phục vụ tại các phút 0 đến 11.
- **B. Bổ sung một quầy.** Director phê duyệt tại 08:00 sau thảo luận trong khi đồng hồ giả lập tạm dừng. HR có một người rảnh. Setup mất đúng 5 phút. Khách bắt đầu tại các phút 0, 1, 2, 3, 4, 5, 5, 6, 6, 7, 7, 8.

| Kết quả kiểm thử | A | B |
|---|---:|---:|
| Số quầy hoạt động lúc 08:04 | 1 | 1 |
| Số quầy hoạt động sau khi xử lý mốc 08:05 | 1 | 2 |
| Chờ trung bình | 5,5 phút | 4,5 phút |
| Chờ p95 | 11 phút | 8 phút |
| Hoàn tất lượt cuối | 08:12 | 08:09 |
| Tổng khách đã phục vụ | 12 | 12 |

Dùng đoạn Python độc lập dưới đây để kiểm tra các giá trị kỳ vọng trước khi viết test tích hợp với engine. Đoạn này chỉ mô hình hóa hàng đợi của fixture.

```python
import heapq
import math
from statistics import mean

def reference_queue(open_at):
    free = list(open_at)
    heapq.heapify(free)
    waits, finishes = [], []
    for _ in range(12):
        start = heapq.heappop(free)
        waits.append(start)  # tất cả đến ở phút 0
        finishes.append(start + 1)
        heapq.heappush(free, start + 1)
    p95 = sorted(waits)[math.ceil(0.95 * len(waits)) - 1]
    return mean(waits), p95, max(finishes), len(waits)

assert reference_queue([0]) == (5.5, 11, 12, 12)
assert reference_queue([0, 5]) == (4.5, 8, 9, 12)
```

### 11.2. Dấu vết trong nhánh B của bài kiểm thử

| Mốc | Nguồn | Kỳ vọng trên UI và trong dữ liệu |
|---|---|---|
| 08:00 | Engine | 1 khách đang phục vụ, 11 chờ, cảnh báo xuất hiện đúng một lần |
| 08:00 | Logistics → HR | Lời thoại hỏi nhân sự hiện tự động ngay trên đồ thị |
| 08:00 | HR | Công cụ trả về một người rảnh. HR trả lời cùng luồng, nêu rõ ca có thể điều |
| 08:00 | Director và QC | Hiện phê duyệt và lịch mở quầy lúc 08:05. Số quầy hoạt động vẫn bằng 1 |
| 08:05 | Engine | Giữ 2 quầy hoạt động. Sau khi nhận khách mới vào quầy, 5 người đã xong, 2 đang phục vụ và 5 còn chờ |
| 08:09 | Analytics | Đã phục vụ đủ 12. Báo cáo có liên kết mở lại cuộc thảo luận |

**Nhánh lỗi cần thử.** Đổi nhân sự dự phòng thành đang trực workshop. QC phải trả `STAFF_BUSY`, không tạo quầy mới, không trừ tiền và không có `ACTION_APPLIED` tương ứng. Nếu không có phương án khác, kết quả trùng nhánh A. Phép thử này bắt lỗi giao diện hiển thị hành động trước khi có hiệu lực.

Với dữ liệu kiểm thử độc lập, kiểm tra chính xác chuỗi lệnh và số liệu. Trong lượt chạy thật, kiểm tra danh tính người gửi, nội dung tin thực sự, quyền công cụ và hệ quả của hành động mà agent chọn. Agent có thể chọn phương án khác nên tránh kiểm thử bằng cách so khớp từng chữ.
