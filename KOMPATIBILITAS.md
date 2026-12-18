# Memasang pembaruan 0.3.2

Berlaku untuk Deck API Render 0.3.0 atau 0.3.1 yang belum dimodifikasi sendiri. Simpan perubahan pribadi di Git sebelum menggabungkan patch.

1. Ekstrak deck-compat.zip. Salin isinya ke akar repositori yang memuat render.yaml dengan mempertahankan susunan folder. Sertakan file baru app/public_api.py. Commit ke cabang yang dipakai Render.
2. Jika deploy otomatis nonaktif, pilih Manual Deploy → Deploy latest commit. Biarkan DATABASE_URL, DECK_STORAGE, DECK_ADMIN_PASSWORD dan HOME tetap seperti sebelumnya. Patch tidak membuat database baru atau mereset akun.
3. Periksa GET /api/health dan GET /api/auth/config. Uji GET /api/bootstrap tanpa cookie dari jendela privat. HTTP 401 dengan pesan belum_masuk adalah hasil yang diharapkan.
4. Bila klien lama bergantung pada service di health atau registration_open di auth/config, sesuaikan klien sebelum memasang karena kedua kolom itu tidak lagi dikirim. Pengaturan ALLOW_REGISTER di server tetap berlaku.

## Hasil yang diharapkan

| Jalur | HTTP | Respons contoh untuk PostgreSQL |
|---|---|---|
| /api/health | 200 | `{"ok":true,"app":"Deck API","version":"0.3.2","db":"postgresql"}` |
| /api/auth/config | 200 | `{"turnstile_site_key":"","turnstile_active":false,"password_reset":true}` |
| /api/bootstrap tanpa sesi | 401 | `{"error":"belum_masuk"}` |

Health melaporkan status proses dan jenis database yang dikonfigurasi. Koneksi database perlu diuji dengan bootstrap setelah login. Jika frontend memeriksa versi untuk memuat ulang halaman, setel DECK_UI_VERSION sesuai versi UI yang benar-benar terpasang.

## Turnstile opsional

Untuk mengaktifkan verifikasi, gunakan widget Cloudflare Turnstile milik sendiri pada hostname PUBLIC_ORIGIN. Isi TURNSTILE_SITE_KEY dan TURNSTILE_SECRET_KEY di pengaturan rahasia Render. Jangan menyimpan secret key di klien. Bila hanya satu kunci diisi, aplikasi menolak permintaan konfigurasi, login dan registrasi dengan HTTP 503. Bila keduanya kosong, Turnstile tetap nonaktif.

Aktifkan hanya setelah klien dapat menampilkan widget dan mengirim turnstile_token baru bersama setiap permintaan login atau registrasi. Postman bawaan belum menyediakan widget. Backend memeriksa token dan hostname melalui Siteverify. Layanan luar disimulasikan dalam uji otomatis.

## Membandingkan bagian setelah login

Gunakan akun uji yang Anda kendalikan di masing-masing layanan. Bandingkan status, nama kolom, tipe, struktur objek dan array, kolom opsional, pagination dan kondisi error. Coba data kosong dan satu contoh berisi data. Untuk WebSocket bandingkan jenis peristiwa, urutan dan perilaku saat tersambung ulang. Gunakan nilai sintetis dengan tipe yang sama. Jangan membagikan cookie, token, sandi, kunci API, isi pesan, ID asli, data pembayaran, atau HAR mentah.

Prioritaskan bootstrap yang berhasil, rooms, messages, dan WebSocket. Lanjutkan dengan wallet dan shop dalam mode baca. Gunakan lingkungan uji untuk tindakan yang mengubah data. Perilaku transaksi dan izin tetap memerlukan pengujian terpisah. Patch ini belum menyamakan tampilan web, respons setelah login atau aturan bisnis.
