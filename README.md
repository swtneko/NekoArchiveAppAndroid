# NW Auto Live — bản Android (APK)

## Build APK trên GitHub (không cần cài gì trên máy)
1. Tạo repo mới trên github.com (để Private cũng được).
2. Upload **toàn bộ nội dung thư mục này** lên repo (nhớ cả thư mục ẩn `.github`).
   Cách dễ nhất: cài GitHub Desktop hoặc dùng `git push`; upload web đôi khi bỏ sót thư mục ẩn.
3. Vào tab **Actions** → chọn **Build APK** → **Run workflow**.
4. Lần đầu mất ~40–70 phút (biên dịch ffmpeg + tải Android SDK/NDK). Các lần sau nhanh hơn nhờ cache.
5. Xong: mở lần chạy đó → mục **Artifacts** → tải `NWAutoLive-apk` → giải nén ra `.apk` → cài lên điện thoại
   (cho phép "cài từ nguồn không rõ").
6. Nếu build lỗi: tải artifact `buildozer-log` hoặc copy 50 dòng cuối của bước lỗi gửi lại.

## Lần đầu mở app
1. Tab **Nhóm** → chọn nhóm → mục *Kênh YouTube* → **Nhập file token…** → chọn file token `.json`
   (cùng loại file bạn đang dùng trên PC). Lưu.
2. Tab **Cài đặt** → **Cho phép chạy nền (bỏ tối ưu pin)** → Cho phép. Bấm **Kiểm tra ffmpeg** (phải báo OK).
3. Tab **Điều khiển** → **Chạy tất cả** (hoặc chạy từng nhóm). Có thể khoá màn hình, dịch vụ nền vẫn chạy
   (thông báo cố định "NW Auto Live" là bắt buộc của Android).

## Khác bản PC
- Không dùng streamlink/plugin: app tự đọc link luồng TikTok. Nếu TikTok chặn → dán Cookie ở Cài đặt › TikTok.
- Thư mục plugin check/live, đường dẫn ffmpeg, "hiện CMD" không còn (không áp dụng trên điện thoại).
- Thumbnail: chọn ảnh trong form nhóm (app sao chép vào bộ nhớ riêng). Ảnh > 2 MB bị bỏ qua.
- Dịch vụ bị Android tắt thì tự bật lại và tự chạy lại các nhóm đang chạy (broadcast cũ được nối tiếp).

## Nếu app tự tắt ngay khi mở
App không còn tắt im lặng: khi khởi động lỗi, nó hiện một màn hình ghi rõ nguyên nhân
(traceback) và copy sẵn lỗi vào clipboard. Chụp màn hình đó gửi lại (hoặc dán clipboard)
để sửa đúng chỗ. Lỗi cũng được ghi thêm vào `crash.log` trong thư mục dữ liệu của app.
