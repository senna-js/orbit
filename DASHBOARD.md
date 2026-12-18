# API dashboard untuk server sendiri

Versi 0.2.0 mencakup semua 32 pola yang terlihat di Network. Angka ini meliputi 29 operasi fetch, satu WebSocket, satu rute avatar dan satu rute media. Total katalog aplikasi berisi 161 operasi HTTP dan 2 WebSocket. Rute utilitas dokumentasi seperti /api/catalog dihitung terpisah. Seluruh implementasi bekerja memakai akun dan penyimpanan sendiri.

Cocoknya jalur dan metode tidak menjamin respons sama persis dengan layanan asal. Pengamatan Network hanya mencakup metadata dari satu sesi. Format data lokal mengikuti kebutuhan antarmuka yang dapat diamati dan diuji di backend ini. Keterangan status berikut merujuk ke implementasi lokal.

## Mencoba lewat Postman

1. Jalankan perintah instalasi di README.md dan buat satu akun di server ini.
2. Impor Deck-Dashboard.postman_collection.json. Siapkan environment lokal dengan dua variabel rahasia bernama deckUsername dan deckPassword untuk akun yang baru dibuat. Jangan masukkan akun OrbitalDeck asli. Hindari sinkronisasi nilai rahasia dan hapus sesi setelah pengujian.
3. Pastikan baseUrl sesuai PUBLIC_ORIGIN tanpa garis miring akhir, misalnya http://localhost:8000 untuk instalasi lokal. Gunakan HTTPS untuk VPS. Biarkan cookie aktif.
4. Jalankan Masuk, lalu GET /api/bootstrap. Skrip setelah respons bootstrap mengisi userId dan roomId pertama. Periksa ruangan sebelum mengganti roomId. Koleksi berisi 29 operasi GET dashboard dan satu permintaan login. Tidak ada pembuatan pesan atau transaksi di koleksi.
5. Avatar memerlukan foto yang sudah diunggah dengan ekstensi sesuai variabel ext. Untuk media, isi mediaKey dari media_key pada pesan yang diizinkan. Respons 404 wajar bila belum ada berkas. Gunakan variabel cari pada pencarian ruangan.
6. Untuk integrasi penuh buka public/openapi.json. Contoh operasi tulis harus disesuaikan dengan akun dan ID lokal. Pakai filter Dashboard di halaman utama server untuk melihat 32 operasi. WebSocket dibuka terpisah sesuai README.

## Perilaku dan konfigurasi

- Avatar mendukung jpg, jpeg, png, gif dan webp sesuai format asli. Rute tanpa ekstensi tetap berfungsi. Konversi format gambar tidak disediakan.
- GET /api/media mendukung satu rentang byte. Gunakan header Range dengan nilai bytes=0-1023. Status 206 mengirim sebagian data, 416 menandakan rentang di luar ukuran berkas. Tanpa Range, server mengembalikan 200.
- POST pesan baru menghasilkan 201. Pengulangan isi dan idempotency_key yang sama menghasilkan 200 dengan ID lama. Perbedaan isi untuk kunci yang sama menghasilkan 409. POST read menandai pesan sebagai dibaca dan tidak memundurkan posisi baca.
- Pencarian memasukkan transkrip yang sudah tersimpan. Hasil dibatasi pada ruangan anggota dan mengecualikan pesan yang dihapus. Aktifkan Whisper sesuai TRANSKRIPSI.md agar audio dapat ditranskripsi tanpa penyedia eksternal.
- Statistik 14 hari mengikuti WIB. Ringkasan pesan di /api/stats/deck memakai ruangan anggota dan mengabaikan pesan yang dihapus. Angka dalam bootstrap dan peringkat memakai penghitung aktivitas tim.
- Secara bawaan Keahlian membaca SKILLS_JSON dari .env. Jika kosong, hasilnya kosong. SKILLS_GITHUB=1 mengirim kata pencarian ke API publik GitHub untuk repositori bertopik agent-skills. Jangan masukkan data privat. Hasil diurutkan menurut bintang dan disimpan di memori hingga 15 menit. Jika GitHub tidak tersedia, server memakai katalog lokal. Tidak ada kode yang diunduh atau dijalankan.
- QRIS dan Binance Pay otomatis memerlukan perantara pembayaran milik Anda. Status transaksi harus diverifikasi oleh penyedia. Untuk uji internal tersedia persetujuan manual oleh admin lain. Tidak ada saldo riil atau koneksi pembayaran siap pakai.
- Uji Docker memakai data sementara dan layanan luar tiruan. Jalankan dua perintah pengujian di README untuk memeriksa instalasi. Jangan gunakan kredensial produksi untuk pengujian.

## Operasi dashboard

| Metode | Rute | Fungsi |
|---|---|---|
| GET | `/api/wallet` | Saldo, paket koin, metode pembayaran dan riwayat |
| GET | `/api/shop` | Katalog dan informasi toko |
| GET | `/api/bootstrap` | Memuat pengguna, ruangan, statistik dan kehadiran awal |
| GET | `/api/agents` | Memuat daftar agent |
| GET | `/api/presence` | Memuat status aktif pengguna |
| GET | `/api/stats/deck` | Statistik 14 hari WIB, agent, lencana, duel dan ruangan |
| GET | `/api/results-feed` | Melihat laporan hasil terbaru |
| GET | `/api/paket/overview` | Ringkasan pekerjaan dan fitur dek |
| GET | `/api/control-center` | Ringkasan pusat kontrol |
| GET | `/api/search` | Mencari isi pesan dan transkrip di ruangan yang dapat diakses |
| GET | `/api/skills` | Pencarian katalog lokal atau repositori GitHub opsional |
| GET | `/api/health` | Memeriksa versi antarmuka dan status layanan |
| GET | `/api/avatar/{userId}.{ext}` | Membaca avatar sesuai format gambar yang diunggah |
| GET | `/api/users/{userId}/badges` | Koleksi lencana, level dan rekor duel |
| GET | `/api/connector-requests` | Melihat permintaan pemasangan konektor |
| GET | `/api/rooms` | Daftar ruangan |
| GET | `/api/rooms/{roomId}/members` | Daftar anggota ruangan |
| GET | `/api/rooms/{roomId}/messages` | Riwayat pesan, pesan terbaru atau konteks pesan tertentu |
| POST | `/api/rooms/{roomId}/messages` | Mengirim pesan atau balasan |
| GET | `/api/rooms/{roomId}/pins` | Melihat sematan dan keputusan |
| POST | `/api/rooms/{roomId}/read` | Menandai ruangan telah dibaca |
| GET | `/api/mentions` | Memuat sebutan |
| GET | `/api/rooms/{roomId}/media` | Daftar media ruangan |
| GET | `/api/media` | Memuat berkas, gambar, video atau audio |
| WSS | `/api/rooms/{roomId}/ws` | Koneksi per ruangan untuk pesan, kehadiran dan peristiwa |
| GET | `/api/leaderboard` | Peringkat berdasarkan kategori |
| GET | `/api/rooms/{roomId}/battles` | Daftar duel ruangan |
| GET | `/api/tasks` | Daftar tugas |
| GET | `/api/board` | Ringkasan papan kerja |
| GET | `/api/ideas` | Daftar ide |
| GET | `/api/schedules` | Membaca daftar jadwal |
| GET | `/api/system` | Ringkasan sistem |
