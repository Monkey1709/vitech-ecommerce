# Admin tiếp quản đơn hàng — 26/11/2026

## Quy tắc

- Người đầu tiên xác nhận đơn `Pending` được lưu vào `Orders.AssignedStaffId` làm người phụ trách ban đầu.
- Nhân viên chỉ xử lý đơn đã gán cho mình, hoặc đơn `Pending` chưa có người phụ trách. Nếu Admin xác nhận đầu tiên, Staff không thể xử lý các bước tiếp theo.
- Admin được can thiệp ở mọi bước còn hiệu lực, kể cả khi Staff là người phụ trách. Admin không thay đổi người phụ trách ban đầu; sau thao tác Admin, Staff ban đầu vẫn có thể tiếp tục xử lý.
- Ghi chú nội bộ không nhận hoặc thay đổi người phụ trách. Với đơn cũ chưa có người phụ trách, Staff vẫn chỉ được nhận nếu đơn đang `Pending`; Admin có thể xử lý. Nếu Admin chuyển trạng thái hoặc xác nhận COD cho đơn cũ chưa có người phụ trách, Admin được ghi làm người phụ trách.
- Đơn bị hủy là trạng thái kết thúc, không còn bước xử lý tiếp theo.

## Phạm vi xem đơn và báo cáo theo người phụ trách

- Admin xem và xử lý mọi đơn hàng, báo cáo thống kê trên toàn bộ đơn hàng.
- Staff chỉ xem chi tiết, lịch sử, serial/IMEI, thanh toán và hồ sơ hoàn kho của đơn do mình phụ trách. Các thao tác xử lý đơn cũng bị giới hạn theo cùng phạm vi.
- Danh sách Staff gồm đơn của mình và đơn `Pending` chưa có người phụ trách để có thể tiếp nhận. Đơn chưa được tiếp nhận không tính vào thống kê cá nhân.
- Báo cáo đơn hàng, doanh số, đơn đã giao, đơn đã hủy, doanh thu, giá vốn và sản phẩm bán chạy của Staff chỉ tổng hợp đơn mình phụ trách. Các API thống kê cũ cũng tuân theo phạm vi này.
- Quyền được kiểm tra ở backend theo tài khoản đăng nhập; bộ lọc do client gửi không thể mở rộng phạm vi của Staff. Dữ liệu đơn cũ dùng người thực hiện lần chuyển `Pending → Confirmed` đầu tiên trong lịch sử làm căn cứ xác định người phụ trách, trước `AssignedStaffId`.

## Cách thực hiện

Quyền được kiểm tra ở cả giao diện và backend. Backend khóa dòng đơn trước khi cập nhật trạng thái, nên hai lần xác nhận đơn Pending được tuần tự hóa theo từng đơn. Admin có quyền vượt qua quyền thao tác của Staff nhưng giữ nguyên người phụ trách ban đầu. Không thêm bảng/cột hay migration; dùng `AssignedStaffId` hiện có.

Với đơn cũ mà phiên bản trước đã ghi đè `AssignedStaffId` khi Admin can thiệp, hệ thống suy ra người phụ trách từ người thực hiện lần chuyển `Pending → Confirmed` đầu tiên trong lịch sử. Khi có thao tác cập nhật tiếp theo, backend khôi phục `AssignedStaffId` theo lịch sử này; giao diện cũng dùng cùng căn cứ để hiển thị quyền thao tác trước khi gửi yêu cầu.

Các sự kiện lịch sử trạng thái vẫn lưu người thực hiện thực tế trong `OrderStatusHistories.ChangedByUserId`, kể cả khi Admin làm thay nhân viên.

## Điều chỉnh 01/12/2026 — Staff chỉ thấy đơn được phân công

Điều chỉnh này thay thế quy tắc hàng chờ đơn `Pending` chưa phân công ở trên. Staff chỉ được xem danh sách, chi tiết, lịch sử, serial/IMEI, thanh toán và hồ sơ hoàn kho của đơn có người phụ trách là chính tài khoản đó. Đơn chưa phân công chỉ hiển thị cho Admin.

Admin phân công hoặc đổi nhân viên cho đơn đang `Pending` từ trang chi tiết đơn. Chỉ tài khoản Staff đang hoạt động được nhận phân công. Khi phân công thành công, nhân viên được giao nhận thông báo; các Staff khác không nhận thông báo đơn mới. Staff không được tự nhận đơn chưa phân công. Nếu Admin xử lý bước trạng thái đầu tiên cho đơn đã được phân công, người nhận phân công vẫn là người phụ trách và tiếp tục thấy đơn đó.
