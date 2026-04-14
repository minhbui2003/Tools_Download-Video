# 🎬 BTN Video Downloader

**BTN Video Downloader** là công cụ tải video mạnh mẽ và dễ sử dụng, hỗ trợ tải video từ **YouTube, Facebook, TikTok, Instagram** và nhiều nền tảng khác. Đặc biệt hỗ trợ ghi lại Livestream cho đến khi kết thúc.

![App GUI](logo.png)

## ✨ Tính năng nổi bật

- **Đa nền tảng**: Tải video từ YouTube (4K/1080p), Facebook, TikTok (không logo), v.v.
- **Tải Livestream**: Chế độ treo máy tự động ghi lại livestream và lưu file khi luồng trực tiếp kết thúc.
- **Tùy chọn chất lượng**: Tự động chọn chất lượng tốt nhất hoặc tùy chỉnh từ 360p đến 4K.
- **Chuyển đổi MP3**: Hỗ trợ tách nhạc từ video với chất lượng cao.
- **Giao diện hiện đại**: Thiết kế Dark Mode sang trọng, hiển thị tiến trình tải chi tiết (%, tốc độ, thời gian còn lại).
- **Hỗ trợ tiếng Việt**: Giao diện hoàn toàn bằng tiếng Việt, dễ sử dụng cho mọi người.

---

## 🚀 Hướng dẫn sử dụng

### Cách 1: Sử dụng bộ cài đặt sẵn (.exe) - Nhanh nhất
1. Tải file **`exe.rar`** hoặc tải trực tiếp từ mục [Releases](https://github.com/minhbui2003/Tools_Download-Video/releases).
2. **Giải nén** file qua WinRAR hoặc 7-Zip.
3. Chạy file **`BTN Video Downloader.exe`** để bắt đầu sử dụng (Không cần cài đặt thêm gì).

### Cách 2: Chạy từ mã nguồn (Dành cho lập trình viên)
1. Cài đặt Python 3.10 trở lên.
2. Tải mã nguồn về máy:
   ```bash
   git clone https://github.com/minhbui2003/Tools_Download-Video.git
   cd Tools_Download-Video
   ```
3. Cài đặt các thư viện cần thiết:
   ```bash
   pip install -r requirements.txt
   ```
4. **Quan trọng**: Đảm bảo tệp `ffmpeg.exe` nằm cùng thư mục với file `.py`.
5. Chạy ứng dụng:
   ```bash
   python video_downloader.py
   ```

---

## 🛠 Yêu cầu hệ thống

- **FFmpeg**: Công cụ này cực kỳ quan trọng để ghép video và âm thanh. 
  - Với bản `.exe`, FFmpeg đã được tích hợp sẵn bên trong.
  - Với bản mã nguồn, bạn cần tải `ffmpeg.exe` và để vào thư mục gốc.
- **Kết nối mạng**: Ổn định để quá trình tải không bị gián đoạn.

---

## 📖 Hướng dẫn các bước tải video

1. **Copy link** video từ trình duyệt hoặc ứng dụng (YouTube, TikTok...).
2. Dán link vào ô **"Dán đường link video"** trong app.
3. Nhấn **"Lấy thông tin"** để xem trước tiêu đề, ảnh đại diện và các chất lượng có sẵn.
4. Chọn **Chất lượng** (1080p, 720p...) và **Định dạng** (MP4 hoặc MP3).
5. (Tùy chọn) Chọn thư mục lưu video.
6. Nhấn **"TẢI VIDEO"** và chờ đợi trong giây lát.

> [!TIP]
> **Mẹo tải Livestream**: Nếu link bạn dán là một livestream đang phát, hãy bật công tắc **"Ghi livestream"**. App sẽ tự động ghi lại và chỉ lưu file khi livestream đó dừng hẳn.

---

## 🤝 Đóng góp
Nếu bạn gặp lỗi hoặc có ý tưởng cải tiến, vui lòng mở một **Issue** hoặc tạo **Pull Request** trên GitHub.

**Phát triển bởi BTN Software**
