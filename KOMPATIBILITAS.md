# Pembaruan API setelah login · 0.3.3

## Memasang dari 0.3.2 di Render

1. Ekstrak `deck-after-login.zip`. Gabungkan folder app, public, dan tests di akar repositori yang memuat Dockerfile.render. Salin juga berkas Markdown. Jika ada modifikasi pribadi, tinjau perbedaannya sebelum commit.
2. Push ke cabang yang terhubung ke Render. Jika deploy otomatis mati, pilih **Manual Deploy → Deploy latest commit**. Biarkan pengaturan Neon, HOME, rahasia dan Dockerfile tetap seperti sebelumnya. Tidak ada migrasi skema atau penghapusan akun.
3. Periksa `/openapi.json` pada layanan Render. Nilai `info.version` harus `0.3.3`. Versi pada `/api/health` dan `bootstrap.stats.version` mengikuti DECK_UI_VERSION bila ditetapkan. Untuk klien yang memuat ulang otomatis, nilai ini harus cocok dengan versi UI yang benar-benar Anda pasang.
4. Masuk dengan akun uji di klien yang mengarah ke server Anda. Pastikan bootstrap berhasil. Sebelum login, HTTP 401 dengan `{"error":"belum_masuk"}` tetap normal. Halaman utama API menampilkan katalog. ZIP ini tidak menyertakan panel web atau proyek iOS.
5. Jika perlu kembali ke 0.3.2, deploy ulang commit sebelumnya. Jangan mengganti alamat database. Perubahan data selama penggunaan tetap tersimpan.

## Perubahan yang perlu diperiksa

- Bootstrap menyertakan jumlah sebutan yang belum dibaca, lencana baru dan versi UI. Lencana yang diberikan admin muncul sekali pada bootstrap berikutnya. Sebutan dari ruangan yang ditinggalkan tidak ikut dihitung.
- Peran pemilik mengacu pada admin lokal untuk `user.is_deck_owner` dan `wallet.is_owner`. Izin tetap diperiksa oleh server. Harga di riwayat pesanan token tersedia sebagai `price_coins`. Kode undangan disamarkan dan pesanan lama tanpa kode menampilkan tanda pisah.
- Ringkasan ruangan menghitung pesan yang belum dihapus. Kutipan mengikuti pesan asal saat dimuat ulang. WebSocket menyertakan nama saat mengetik, data klaim, dan jenis pin beserta riwayat hingga 100 perubahan keputusan. Klaim lama tetap dapat dibaca.
- Pusat Kontrol dan ringkasan Kerja kini memakai rute data tugas. Klien yang memeriksa status lama perlu menyesuaikan diri dengan PENDING, ASSIGNED, RUNNING, REVIEW, COMPLETED, FAILED, BLOCKED dan CANCELLED. Nilai lama seperti baru, aktif dan selesai diterjemahkan saat dibaca. Tugas baru yang sudah punya penanggung jawab tampil sebagai ASSIGNED.
- `public/openapi.json` berisi contoh sintetis untuk bootstrap, wallet, shop, rooms, messages, mentions, badges, control-center, tasks dan paket/overview. Contoh itu dihasilkan dari API lokal dengan akun sementara.

## Batas pengujian

Uji lokal mencakup PostgreSQL, SQLite, HTTP dan WebSocket. Uji WebKit memakai klien versi 2.26.191 dengan data sintetis, koneksi HTTP lokal dan WebSocket yang disimulasikan. WebSocket diuji terpisah di server lokal. Hasil tersebut belum membuktikan kesamaan seluruh respons akun aktif di layanan asli. Transaksi, QRIS, pesanan token dan transkripsi pihak ketiga tidak dijalankan secara langsung. Konfigurasi penyedia tetap diperlukan.

---

## Arsip panduan patch 0.3.2 untuk instalasi yang lebih lama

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

Prioritaskan bootstrap yang berhasil, rooms, messages, dan WebSocket. Lanjutkan dengan wallet dan shop dalam mode baca. Gunakan lingkungan uji untuk tindakan yang mengubah data. Perilaku transaksi dan izin tetap memerlukan pengujian terpisah. Patch 0.3.2 hanya mencakup penyesuaian sebelum login.
