# Cutting cho Frappe 16

App độc lập `cutting`, dùng chung master và Factory Device từ `factory_management`. Trang operator công khai là `/cutting`; quản trị dùng List/Form **Cutting Record**, **Cutting History** và Page **Cutting Reports** trong Desk. Giao diện dùng CSS/control mặc định của Desk, kèm stylesheet nhỏ cho popup chọn mã hàng, thị trường và màu.

## Cài bằng Pilot

- Frappe `>=16.53.0,<17.0.0`, Python 3.14 và `factory_management >=0.1.90,<0.2.0` đã cài trên site. Trang Cutting cần Product Variant.product_color và Product Color. Cột **Sum Order Qty (pcs)** hiển thị sau khi Factory Management có DocType Trim và Trim Item.
- Trong Pilot, thêm repo public `https://github.com/uzumaki2204/cutting-frappe`, chọn nhánh `version-16`, tên app `cutting`, rồi cài vào site đích.
- Nếu đã có Web Page hoặc Builder Page xuất bản tại `/cutting`, lưu bản sao và tắt xuất bản trang cũ trước. Installer báo xung đột thay vì sửa nội dung trang có sẵn.
- Chạy migrate và build assets theo quy trình Pilot, sau đó khởi động lại workload. Sao lưu database và public/private files trước khi cài/nâng cấp.
- Gán `Cutting Manager` cho người quản lý hoặc `Cutting Viewer` cho người xem báo cáo Desk. Gán `Cutting Report Reader` cho User/API token cần gọi API Summary tương thích .NET. App cấp quyền Select master cho Manager và Viewer; quyền sửa master tiếp tục do app Factory Management quản lý.
- `Cutting Manager` được tạo và xử lý Data Import do chính mình sở hữu; Frappe tiếp tục kiểm tra quyền import của DocType đích.

Với Bench thông thường:

```bash
bench get-app --branch version-16 cutting https://github.com/uzumaki2204/cutting-frappe.git
bench --site <site> install-app cutting
bench --site <site> migrate
bench build --app cutting
bench restart
```

App không cần Server Scripts. Schema là DocType chuẩn được quản lý trong source; Custom Field và Property Setter của Frappe vẫn là lớp tùy chỉnh của site. Các lần migrate chỉ bổ sung quyền Select còn thiếu, không ghi đè bản ghi master, tài khoản hay phân công role.

## Tablet

Mở `/cutting` (tiếng Việt) hoặc `/cutting?lang=en`. Form **Nhập Cutting** nằm ở card trái; chỉ gồm mã hàng, thị trường, màu, ID mã hàng và số lượng, không yêu cầu nhập mùa sản xuất. Card **Bản ghi đã lưu** ở bên phải có bộ lọc mã hàng, màu, thị trường, ngày và ID mã hàng, cùng phân trang 8 dòng mặc định. Danh sách đọc tối đa 200 bản ghi gần nhất của thiết bị hiện tại. Header có logo, nút toàn màn hình, trạng thái/kiểm tra kết nối và cài đặt thiết bị. Popup chọn mã hàng, thị trường và màu hiển thị thành lưới card; các màn hình quản trị tiếp tục dùng giao diện mặc định của Frappe Desk.

Dùng nút cài đặt thiết bị trên đầu trang để nhập hoặc quét Device ID do Admin cấp, rồi bấm **Kích hoạt**. Thiết bị phải tồn tại trong **Factory Device**, đã duyệt, đang hoạt động và được gán công ty. ID không tồn tại bị từ chối và không tạo bản ghi mới. Tên máy được đọc từ **Factory Device**, không lấy từ QR hoặc tablet. Site HTTP hiện tại chỉ hỗ trợ nhập ID thủ công vì camera trình duyệt cần ngữ cảnh an toàn. Không đưa API key/secret Administrator vào tablet.

Chỉ các biến thể đang hoạt động và có đủ sản phẩm, màu, size, thị trường mới xuất hiện. Bản ghi Cutting chỉ lưu mã hàng, màu, thị trường, ID mã hàng, số lượng và thời điểm phát sinh. Mã sự kiện được tạo riêng cho từng lần nhập; gửi lại cùng mã của cùng thiết bị không tạo bản ghi thứ hai.

Hàng đợi được lưu trong `localStorage`, riêng cho mỗi ID thiết bị. Tạo/sửa/xóa khi mất mạng vẫn được giữ khi tab đang mở và tự gửi lại khi kết nối trở về. Chỉ sửa hoặc xóa được bản ghi có ngày phát sinh hôm nay theo múi giờ site; thao tác ngoại tuyến được đồng bộ sau khi ngày đã đổi sẽ bị loại bỏ và dữ liệu gốc mới nhất từ máy chủ được tải lại. HTTP nội bộ không hỗ trợ service worker: đóng hoặc tải lại trang khi đang mất mạng sẽ không mở lại được app. Khi truy cập lại lúc có mạng, hàng đợi đã lưu tiếp tục được đồng bộ. Nút **Xóa cache** hỏi xác nhận rồi xóa toàn bộ dữ liệu Cutting trên trình duyệt, bao gồm hàng đợi chưa đồng bộ; dữ liệu ứng dụng khác được giữ nguyên.

Trước khi chuyển từ phần mềm .NET, đồng bộ hết hàng đợi trên URL cũ. App không sao chép localStorage của origin cũ. CuttingAgent dùng các API Frappe và hai DocType báo cáo riêng; lịch sử SQL Server được nhập theo quy trình bên dưới.

## Chuyển CuttingAgent sang Frappe

Sau khi cập nhật app `cutting` và chạy migrate trong Pilot, tạo một User tích hợp riêng, gán role **Cutting Agent**, sinh API Key/Secret trong User. Nhập URL gốc của site, API Key và API Secret vào Agent Windows; Secret được mã hóa DPAPI theo tài khoản Windows hiện tại trong file cài đặt Agent. Gán đúng **Factory Device** đã duyệt cho từng Agent, gồm công ty; riêng Hanger cần cả nhà máy và chuyền. API nhận `POST /api/method/cutting.agent_api.register_device`, `check_device`, `ingest_machine_reports`, `ingest_hanger_reports`, `attendance_departments`, `attendance_windows` với header `Authorization: token <key>:<secret>`. Mỗi lời gọi trả dữ liệu trong `message` theo envelope `success/code/message/data/errors`.

Báo cáo máy cắt lưu trong **Cutting Machine Report**, bucket Hanger mới trong **Hanger Report**. Dữ liệu gốc được giữ ở `payload_json`; khóa định danh theo thiết bị và khóa nguồn nên Agent có thể gửi lại khi mất kết nối. `Cutting Record` của tablet vẫn là dữ liệu khác.

Nếu dùng tính năng chỉnh giờ Bullmer, cấu hình `cutting_chamcong` trong site config trên Frappe với `host`, `port`, `database`, `user`, `password` của cơ sở dữ liệu chấm công và tùy chọn `trust_server_certificate`. Tài khoản SQL chỉ cần quyền đọc bảng `Companies`, `Departments`, `AttendanceEvents`. API chỉ trả mã/tên phòng ban và giờ sớm/muộn theo ngày, không trả dòng chấm công cá nhân. Không lưu mật khẩu SQL trong repo.

Backfill lịch sử dùng một workbook hai sheet `CuttingMachineReports` và `HangerReports`, kèm `devices.json` để nối UUID thiết bị cũ với mã công ty/nhà máy/chuyền trên Frappe. Xuất từ máy có quyền đọc SQL cũ bằng `scripts/export_cutting_backfill.py`, đặt chuỗi kết nối ODBC trong biến môi trường `CUTTING_BACKFILL_SQL_CONNECTION`:

```bash
python scripts/export_cutting_backfill.py cutting-reports.xlsx --devices devices.json
```

Chép hai file vào host Bench, kiểm tra trước khi nhập rồi chạy nhập có thể tiếp tục sau khi gián đoạn:

```bash
bench --site <site> execute cutting.backfill.preview_workbook --kwargs '{"path":"/path/cutting-reports.xlsx","devices_path":"/path/devices.json"}'
bench --site <site> execute cutting.backfill.import_workbook_fast --kwargs '{"path":"/path/cutting-reports.xlsx","devices_path":"/path/devices.json"}'
```

Master Company, Factory và Production Line phải có mã tương ứng từ `devices.json`. Nếu UUID Factory Device đã tồn tại nhưng phạm vi khác, lệnh dừng để đối chiếu thủ công. Backfill giữ từng sự kiện Hanger cũ dưới loại **Legacy Event**; lần đồng bộ snapshot mới chỉ dọn loại **Snapshot**. Đối chiếu số dòng trên hai sheet với số bản ghi nhập (`created + skipped`) và kiểm tra mẫu dữ liệu trước khi đổi URL Agent.

## Dữ liệu và import

**Cutting Record** hỗ trợ Frappe **Data Import** với XLSX/CSV. Tải template từ DocType này; các Link dùng `name` của master trên site. `Product`, `Product Color`, `Market`, `Plan Code`, `Quantity` và `Occurred At` bắt buộc. Lịch sử có thể để trống `Factory Device`; khi thiếu thiết bị có thể nhập `Company` và `Device UID` nếu có. Đặt `Source = Import`. Import chỉ yêu cầu master tồn tại, cho phép master lịch sử đã ngừng hoạt động; API tablet luôn yêu cầu biến thể đang hoạt động.

`Occurred At` và các trường Datetime dùng giờ site theo quy ước Frappe; file Excel/CSV dùng giờ site dạng `YYYY-MM-DD HH:mm:ss`. API tablet nhận và trả `occurred_at` dạng ISO UTC, tự chuyển đổi ở biên API. Bản ghi import tạo một snapshot lịch sử `Import`. Không import trực tiếp `Cutting History`. Sửa, xóa mềm và khôi phục tạo lịch sử riêng. Người có quyền Frappe `Delete` được xóa cứng Cutting Record; thao tác này cũng xóa các snapshot Cutting History liên quan để tránh liên kết mồ côi. Người có quyền `Delete` trên Cutting History có thể xóa lịch sử trực tiếp; sửa lịch sử luôn bị chặn. Xóa thông thường qua Frappe được lưu trong **Deleted Document** để khôi phục.

Trong Desk, `Cutting Manager`, `System Manager` và `Administrator` có thể sửa bản ghi khác ngày, gồm số liệu, thời điểm phát sinh, thiết bị, mã sự kiện và nguồn. `device_uid` và `event_uid` được tính lại từ định danh do quản lý chọn. Snapshot `Cutting History` giữ các cặp thiết bị/mã sự kiện cũ để tablet còn hàng đợi ngoại tuyến nhận đúng bản ghi. API tablet vẫn chỉ chấp nhận sửa bản ghi có ngày phát sinh hôm nay theo giờ site; quy tắc xóa khác ngày không đổi.

Trong List **Cutting Record**, dùng nút **Thùng rác** để lọc bản ghi đã xóa. Mở form rồi dùng **Khôi phục**. Báo cáo chi tiết theo thời điểm phát sinh tối đa 7 ngày; báo cáo tổng hợp tối đa 31 ngày và nhóm theo thứ Hai đầu tuần, thiết bị, sản phẩm, thị trường, màu, mã kế hoạch. Ngày phát sinh được tính theo múi giờ site. Tổng hợp theo ngày tạo còn hỗ trợ nhóm theo sản phẩm, màu, thị trường.

## API và ngôn ngữ

Hợp đồng API chuẩn nằm trong `docs/openapi.json`; collection Postman được sinh từ hợp đồng này và bổ sung assertion. Các method hiện có trả envelope Frappe `message`. `GET /api/method/cutting.reporting.summary` nhận `OccurredOnFrom`, `OccurredOnTo`, `CompanyCode`, `SampleCode`, `EventNo`, `DeviceName` và trả trực tiếp envelope .NET `success/code/message/data/errors`. Method này chỉ đọc `Cutting Record` cùng master trên Frappe; kết quả gồm `metadata`, `columns`, `rows`, `rawRows`. Nó yêu cầu `Cutting Report Reader`, System Manager hoặc Administrator. API report và manager dùng quyền của User đăng nhập hoặc User sở hữu API key. Tablet dùng Factory Device đã duyệt, không dùng User token.

Sau khi Pilot cập nhật Cutting và chạy migrate, mở **API Documentation** trong Desk rồi chọn service **Cutting API** để xem và gọi thử Summary trên Swagger. Patch `add_summary_api_docs` tạo service và endpoint nếu chưa có; các chỉnh sửa của người dùng trên hai bản ghi này được giữ lại.

Catalog UTF-8 Việt/Anh dùng chung frontend/backend là `cutting/i18n.json`; nhãn DocType dùng `cutting/translations/*.csv`. Repo không chứa credential hoặc địa chỉ riêng của site.

API kích hoạt/kiểm tra Cutting dùng `Factory Device` có sẵn và giữ nguyên URL/payload cũ. API không gọi nhánh đăng ký có thể tạo thiết bị và không đổi tên do Admin cấp. Liên kết size được đọc từ metadata Product Variant để hỗ trợ cả `Size` cũ và `ProductSize` mới.

Cutting lấy mã và tên màu từ các trường `color_code` và `color_name` của `Product Color`, chỉ đưa màu đang hoạt động vào danh mục. Khi nâng cấp từ Cutting 0.1.5, patch migrate chuyển liên kết màu trong Cutting Record và Cutting History theo mã màu. Nếu không tìm được Product Color trùng mã duy nhất, migrate dừng và yêu cầu tạo master tương ứng trước khi chạy lại.

## Định mức cắt

Trong Desk, mở **Cutting Reports** rồi chọn **Định mức cắt** để khai báo định mức theo Product. Mỗi Product có một định mức dương, tối đa 5 chữ số sau dấu phẩy, đơn vị m/pcs. Báo cáo Summary tính **Cutting qty (m)** bằng Quantity nhân định mức hiện tại rồi làm tròn tới số nguyên gần nhất (`.5` làm tròn lên); mã hàng chưa có định mức để trống cột này.

Trong **Cutting Reports**, bấm tiêu đề cột để sắp xếp tăng dần hoặc giảm dần. Thứ tự đã chọn được giữ khi tải lại báo cáo và khi xuất CSV.

Workspace **TRIM and Cutting** trong module Cutting gom các trang nghiệp vụ Desk thành hai nhóm. Nhóm TRIM mở danh sách đơn, trang nhập Excel và lịch sử nhập. Nhóm Cutting mở bản ghi, lịch sử, báo cáo và định mức cắt. Workspace và từng liên kết tuân theo vai trò của người dùng.

Để mở Workspace này sau khi đăng nhập, đặt **Default Workspace** của tài khoản thành `TRIM and Cutting`. Tài khoản đó sẽ vào `/desk/trim-and-cutting` khi đăng nhập hoặc mở trang gốc của site. Đường dẫn `/apps` vẫn mở màn hình chọn ứng dụng.

Trong danh sách **Cutting Standard**, dùng chức năng **Import** có sẵn của Frappe. Chọn DocType `Cutting Standard`, chế độ **Insert or Update Records**, rồi tải file `.xlsx` hoặc `.csv` có cột `Product Code` và `Cutting Standard (m/pcs)`. File cũ với cột `Định mức` cũng được nhận diện qua bước map cột của Data Import. Import tự liên kết mã hàng với Product và cập nhật định mức theo Product Code. Mã hàng chưa có Product được ghi vào **Skipped Rows** để xem hoặc tải xuống; chỉ mã hàng đã có Product được lưu. Form Cutting Standard chỉ hiện mã hàng và định mức; mã hàng phải khớp một Product.

## Kiểm tra và phát hành

```bash
node --test tests/*.test.js
postman collection lint postman/collections/Cutting-API
bench --site <test-site> run-tests --app cutting
```

Chạy integration test trên site riêng đã cài `factory_management` và `cutting`. Test tạo master/thiết bị tạm trong transaction của test framework. Không chạy bộ test này trên site đang vận hành.

Source chuẩn tại `integrations/frappe/cutting` trong repo FactoryManagement. Khi phát hành, đồng bộ đúng nội dung thư mục app vào repo riêng, tăng phiên bản trong `pyproject.toml`, `cutting/__init__.py`, manifest và OpenAPI, commit rồi push nhánh `version-16`/tag tương ứng. Bản 0.1.43 tăng tốc nhập lịch sử theo lô; bản 0.1.42 bổ sung API đồng bộ CuttingAgent và nhập lại báo cáo cũ. Bản 0.1.38 chuyển import Cutting Standard sang Data Import chuẩn của Frappe. Bản 0.1.37 làm tròn **Cutting qty (m)** đến số nguyên gần nhất. Cập nhật và migrate Factory Management 0.1.88 trở lên để cột **Sum Order Qty (pcs)** có dữ liệu. Trên tablet, trang Cutting chiếm vừa chiều cao màn hình và chỉ vùng danh sách bản ghi cuộn dọc; bảng giữ tiêu đề khi cuộn. Popup cài đặt, xác nhận xóa cache và xác nhận xóa bản ghi đều hiển thị phía trên khi trang đang ở chế độ toàn màn hình; thao tác tablet chỉ sửa hoặc xóa mềm bản ghi có ngày phát sinh hôm nay theo giờ site. Xóa cứng từ Desk tuân theo quyền `Delete` của Frappe. Cài mới tạo schema trống; người dùng tự import dữ liệu nghiệp vụ sau.
